from decimal import Decimal

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from business.models import Category, Item
from chat.models import Conversation, Message
from users.models import Profile

from .models import Order


class CustomerJourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user("student", password="test-password")
        cls.seller = User.objects.create_user("seller")
        cls.category = Category.objects.create(name="Books")
        cls.item = Item.objects.create(
            seller=cls.seller, title="Study guide", price=12000, stock_quantity=5,
            minimum_order_quantity=2, category_obj=cls.category, status="active",
        )
        cls.save_url = reverse("customer:save_item", args=[cls.item.pk])
        cls.add_url = reverse("customer:add_to_cart", args=[cls.item.pk])

    def test_guest_saves_are_separate_from_cart_and_merge_on_login(self):
        ajax = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
        response = self.client.post(self.save_url, {"saved": "1"}, **ajax)
        self.assertEqual(response.json(), {"saved": True})
        self.assertContains(self.client.get("/saved/"), 'aria-pressed="true"')
        self.assertNotContains(self.client.get("/cart/"), "Study guide")
        self.assertNotContains(Client().get("/saved/"), "Study guide")
        self.client.post(self.add_url)
        self.assertEqual(self.client.get("/").context["cart_item_count"], 1)
        response = self.client.post(
            reverse("users:login"),
            {"username": "student", "password": "test-password", "next": "/checkout/"},
        )
        self.assertRedirects(response, "/checkout/")
        self.assertTrue(Profile.objects.get(user=self.buyer).watchlist.filter(pk=self.item.pk).exists())
        self.assertNotIn("saved_ids", self.client.session)
        self.client.post(self.save_url, {"saved": "0"}, **ajax)
        self.assertNotContains(self.client.get("/saved/"), "Study guide")
        self.assertContains(self.client.get("/cart/"), "Study guide")

    def test_saves_are_private_and_sold_items_can_be_removed(self):
        self.client.force_login(self.buyer)
        self.client.post(self.save_url, {"saved": "1"})
        self.client.post(self.save_url, {"saved": "1"})
        self.assertContains(self.client.get("/saved/"), 'class="product"', count=1)
        other = Client()
        other.force_login(self.seller)
        self.assertNotContains(other.get("/saved/"), "Study guide")
        self.item.status = "sold"
        self.item.save(update_fields=["status"])
        saved = self.client.get("/saved/")
        self.assertContains(saved, "Unavailable")
        self.assertNotContains(saved, self.add_url)
        self.client.post(self.save_url, {"saved": "0"})
        self.assertNotContains(self.client.get("/saved/"), "Study guide")

    def test_filtered_search_and_real_sale_prices(self):
        discounted = Item.objects.create(
            seller=self.seller, title="Study notes", category_obj=self.category,
            price=3000, compare_at_price=4500, status="active",
        )
        self.item.compare_at_price = self.item.price
        self.item.save(update_fields=["compare_at_price"])
        params = {"category": "books", "q": "Study", "filter": "discount"}
        response = self.client.get("/", params)
        self.assertContains(response, "Study notes")
        self.assertNotContains(response, "Study guide")
        self.assertContains(response, "Tsh 4,500")
        self.assertEqual(list(response.context["items"]), [discounted])
        response = self.client.get("/", {"q": "unlisted"})
        self.assertContains(response, "No products found")
        self.assertNotContains(response, 'class="product"')

    def test_quantity_limits_and_cart_badge(self):
        self.client.post(self.add_url)
        self.assertEqual(self.client.session["cart"][str(self.item.pk)], 2)
        update_url = reverse("customer:update_cart", args=[self.item.pk])
        self.client.post(update_url, {"quantity": 1})
        self.assertEqual(self.client.session["cart"][str(self.item.pk)], 2)
        self.client.post(update_url, {"quantity": 5})
        response = self.client.post(self.add_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        response = self.client.get("/cart/")
        self.assertContains(response, "Tsh 60,000")
        self.assertEqual(response.context["cart_item_count"], 1)

    def test_delivery_checkout_order_tracking_and_cancellation(self):
        self.client.force_login(self.buyer)
        self.client.post(self.add_url, {"quantity": 3})
        response = self.client.get("/checkout/")
        self.assertContains(response, 'data-pickup="Tsh 36,000"')
        self.assertContains(response, 'data-delivery="Tsh 36,000"')
        fields = {
            "full_name": "Test Buyer", "phone": "0712345678",
            "fulfillment_method": Order.FULFILLMENT_DELIVERY,
            "campus_location": "Unused pickup point", "payment_method": Order.PAY_COD,
        }
        response = self.client.post("/checkout/", fields)
        self.assertFormError(response.context["form"], "address_line", "Enter a delivery address.")
        response = self.client.post("/checkout/", {**fields, "address_line": "Campus gate"}, follow=True)
        self.assertContains(response, "Track order")
        order = Order.objects.get()
        self.assertEqual(order.total_tan, Decimal("36000"))
        self.assertEqual(order.campus_location, "")
        self.assertEqual(self.client.session["cart"], {})
        detail = reverse("customer:order_detail", args=[order.pk])
        self.assertContains(self.client.get(detail), "Campus gate")
        self.assertContains(self.client.get(detail), "Shipped")
        self.assertContains(self.client.get("/orders/"), order.order_number)
        self.assertContains(self.client.get("/users/"), order.order_number)
        self.client.post(reverse("customer:cancel_order", args=[order.pk]))
        response = self.client.get(detail)
        self.assertContains(response, "Cancelled")
        self.assertNotContains(response, 'class="tracker"')
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 5)

    def test_pickup_and_buyer_pages(self):
        self.client.force_login(self.buyer)
        response = self.client.post(self.add_url, {"buy_now": 1})
        self.assertRedirects(response, "/checkout/")
        self.client.post("/checkout/", {
            "full_name": "Test Buyer", "phone": "0712345678",
            "fulfillment_method": Order.FULFILLMENT_PICKUP, "campus_location": "Library",
            "payment_method": Order.PAY_COD,
        })
        order = Order.objects.get()
        self.assertEqual(order.total_tan, Decimal("24000"))
        self.assertContains(self.client.get(reverse("customer:order_detail", args=[order.pk])), "Ready")
        conversation = Conversation.objects.create()
        conversation.participants.add(self.seller, self.buyer)
        Message.objects.create(conversation=conversation, sender=self.seller, content="Hello")
        for page in ("users:home", "users:edit_profile", "chat:inbox", "business:user_notifications"):
            response = self.client.get(reverse(page), HTTP_USER_AGENT="Android")
            self.assertContains(response, 'href="/saved/"')
            self.assertEqual(response.context["unread_messages_count"], 1)

    def test_localized_mobile_navigation(self):
        for lang, labels in [("sw", ["Nyumbani", "Hifadhi", "Kapu", "Ujumbe", "Akaunti"]),
                             ("ar", ["الرئيسية", "المحفوظات", "الرسائل", 'dir="rtl"'])]:
            self.client.cookies["django_language"] = lang
            response = self.client.get("/")
            for label in labels:
                self.assertContains(response, label)
