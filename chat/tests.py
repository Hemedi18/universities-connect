import json
import re

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from business.models import Category, Item

from .models import Conversation, DealRating, ItemDeal, Message


class ChatInterfaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user(
            username="buyer_user",
            first_name="Amina",
            last_name="Juma",
            password="test-password",
        )
        cls.seller = User.objects.create_user(
            username="seller_user",
            first_name="Musa",
            last_name="Hassan",
            password="test-password",
        )
        cls.category = Category.objects.create(name="Electronics", slug="electronics")
        cls.item = Item.objects.create(
            seller=cls.seller,
            title="Campus Laptop",
            description="Clean laptop for students.",
            price=450000,
            stock_quantity=4,
            category_obj=cls.category,
            status="active",
        )

    def _create_conversation(self, with_messages=True):
        conv = Conversation.objects.create()
        conv.participants.add(self.buyer, self.seller)
        if with_messages:
            Message.objects.create(
                conversation=conv,
                sender=self.buyer,
                content="Habari, hii laptop ipo?",
                item=self.item,
            )
            Message.objects.create(
                conversation=conv,
                sender=self.seller,
                content="Ndio ipo, karibu.",
            )
        return conv

    def test_inbox_routing_desktop_list_empty_and_mobile(self):
        self.client.force_login(self.buyer)

        # No conversations: renders empty state cleanly
        empty_res = self.client.get(reverse("chat:inbox"))
        self.assertEqual(empty_res.status_code, 200)
        self.assertContains(empty_res, "No messages yet")
        self.assertContains(empty_res, "chat/chat.css")

        conv = self._create_conversation()

        # Desktop with existing chats redirects straight to latest room
        desktop_res = self.client.get(reverse("chat:inbox"), follow=False)
        self.assertRedirects(
            desktop_res,
            reverse("chat:chat_room", args=[conv.id]),
            fetch_redirect_response=False,
        )

        # Explicit ?list=1 shows the conversation list even on desktop
        list_res = self.client.get(reverse("chat:inbox") + "?list=1")
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, "Musa Hassan")
        self.assertNotContains(list_res, "Tech Support")

        # Mobile renders inbox list with bottom nav link & unread badge context
        mobile_res = self.client.get(
            reverse("chat:inbox"),
            HTTP_USER_AGENT="Mozilla/5.0 Android",
        )
        self.assertEqual(mobile_res.status_code, 200)
        self.assertContains(mobile_res, 'href="/saved/"')
        self.assertEqual(mobile_res.context["unread_messages_count"], 1)
        self.assertContains(mobile_res, "Musa Hassan")

    def test_chat_room_renders_clean_ui_without_fake_threads_or_default_avatar(self):
        conv = self._create_conversation()
        self.client.force_login(self.buyer)

        res = self.client.get(reverse("chat:chat_room", args=[conv.id]))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        # Uses new customer/base.html + chat assets
        self.assertIn("customer/shop.css", html)
        self.assertIn("chat/chat.css", html)
        self.assertIn("chat/chat.js", html)
        self.assertNotIn("chat-cyber-theme.css", html)

        # Renders real messages and linked product card
        self.assertIn("Habari, hii laptop ipo?", html)
        self.assertIn("Ndio ipo, karibu.", html)
        self.assertIn("Campus Laptop", html)
        self.assertIn("Tsh 450000", html)

        # No legacy fake contacts
        for fake_name in (
            "Tech Support",
            "Shop Assistant",
            "Delivery Team",
            "Account Support",
        ):
            self.assertNotIn(fake_name, html)

        # No broken default_profile.jpg image tags
        self.assertNotIn("default_profile.jpg", html)

        # Sidebar filter uses chat-filter (never collides with shop.js .search)
        self.assertIn('class="chat-filter"', html)
        self.assertIn('id="chatFilter"', html)

        # Back link preserves list view
        self.assertIn(reverse("chat:inbox") + "?list=1", html)

    def test_ajax_send_message_and_empty_validation(self):
        conv = self._create_conversation(with_messages=False)
        self.client.force_login(self.buyer)
        url = reverse("chat:chat_room", args=[conv.id])
        ajax = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

        # Empty / whitespace message rejected with 400 JSON
        bad_res = self.client.post(url, {"content": "   "}, **ajax)
        self.assertEqual(bad_res.status_code, 400)
        bad_data = bad_res.json()
        self.assertEqual(bad_data["status"], "error")
        self.assertIn("errors", bad_data)
        self.assertEqual(Message.objects.filter(conversation=conv).count(), 0)

        # Valid message succeeds with 24-hour HH:MM timestamp
        ok_res = self.client.post(url, {"content": "Nitaipitia kesho."}, **ajax)
        self.assertEqual(ok_res.status_code, 200)
        ok_data = ok_res.json()
        self.assertEqual(ok_data["status"], "success")
        self.assertEqual(ok_data["message"]["content"], "Nitaipitia kesho.")
        self.assertRegex(ok_data["message"]["timestamp"], r"^\d{2}:\d{2}$")
        self.assertEqual(ok_data["message"]["sender_id"], self.buyer.id)

    def test_get_messages_marks_incoming_read_and_returns_partner_info(self):
        conv = self._create_conversation(with_messages=False)
        sent_msg = Message.objects.create(
            conversation=conv,
            sender=self.buyer,
            content="Je, bei inapungua?",
        )
        incoming_msg = Message.objects.create(
            conversation=conv,
            sender=self.seller,
            content="Tunaweza kuelewana.",
            is_read=False,
        )

        self.client.force_login(self.buyer)
        res = self.client.get(
            reverse("chat:get_messages", args=[conv.id]) + f"?last_id={sent_msg.id}"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertEqual(len(data["messages"]), 1)
        self.assertEqual(data["messages"][0]["id"], incoming_msg.id)
        self.assertRegex(data["messages"][0]["timestamp"], r"^\d{2}:\d{2}$")
        self.assertEqual(data["partner"]["name"], self.seller.username)
        self.assertNotIn("avatar", data["partner"])
        self.assertTrue(any(s["id"] == sent_msg.id for s in data["statuses"]))

        incoming_msg.refresh_from_db()
        self.assertTrue(incoming_msg.is_read)

    def test_deal_mark_sold_not_sold_and_rating_flow(self):
        conv = self._create_conversation()
        deal = ItemDeal.objects.create(
            conversation=conv,
            item=self.item,
            buyer=self.buyer,
            seller=self.seller,
            status=ItemDeal.PENDING,
        )

        # Seller marks deal sold (decrements stock)
        self.client.force_login(self.seller)
        sold_res = self.client.post(
            reverse("chat:deal_mark_sold", args=[deal.id]),
            data=json.dumps({"quantity": 2}),
            content_type="application/json",
        )
        self.assertEqual(sold_res.status_code, 200)
        self.assertTrue(sold_res.json()["ok"])
        deal.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(deal.status, ItemDeal.SOLD)
        self.assertEqual(deal.quantity, 2)
        self.assertEqual(self.item.stock_quantity, 2)

        # Buyer submits rating
        self.client.force_login(self.buyer)
        rate_res = self.client.post(
            reverse("chat:deal_submit_rating", args=[deal.id]),
            data=json.dumps({"rating": 5, "comment": "Huduma nzuri sana!"}),
            content_type="application/json",
        )
        self.assertEqual(rate_res.status_code, 200)
        self.assertTrue(rate_res.json()["ok"])
        rating = DealRating.objects.get(deal=deal)
        self.assertEqual(rating.rating, 5)
        self.assertEqual(rating.comment, "Huduma nzuri sana!")

        # Second deal marked not sold
        other_item = Item.objects.create(
            seller=self.seller,
            title="Desk Lamp",
            description="LED lamp.",
            price=25000,
            stock_quantity=3,
            category_obj=self.category,
            status="active",
        )
        deal2 = ItemDeal.objects.create(
            conversation=conv,
            item=other_item,
            buyer=self.buyer,
            seller=self.seller,
            status=ItemDeal.PENDING,
        )
        self.client.force_login(self.seller)
        not_sold_res = self.client.post(
            reverse("chat:deal_mark_not_sold", args=[deal2.id]),
            data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(not_sold_res.status_code, 200)
        deal2.refresh_from_db()
        self.assertEqual(deal2.status, ItemDeal.NOT_SOLD)
        other_item.refresh_from_db()
        self.assertEqual(other_item.stock_quantity, 3)
