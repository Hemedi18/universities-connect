import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from company.models import Company
from customer.models import Order
from users.models import Profile
from .models import Category, Item, SellerMeetupLocation


class SellerJourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("owner")
        Profile.objects.create(user=cls.seller, phone_number="0712345678")
        cls.buyer = User.objects.create_user("shopper")
        cls.category = Category.objects.create(name="Books")
        cls.item = Item.objects.create(
            seller=cls.seller, title="Physics", category_obj=cls.category, price=5000,
            stock_quantity=2, image="item_images/book.jpg", contact_method="phone",
        )
        cls.data = {
            "title": "Calculus", "description": "First edition", "price": "6000",
            "stock_quantity": "4", "condition": "used", "contact_method": "phone",
            "general_location": "Zanzibar", "specific_location": "Main gate",
            "set_as_default_location": "on",
        }

    def setUp(self):
        self.client.force_login(self.seller)

    def test_seller_overview_products_and_filters(self):
        Item.objects.create(seller=self.buyer, title="Private listing", price=200)
        for page in ("business:personal_dashboard", "business:seller_reports",
                     "business:manage_items", "business:post_item", "customer:seller_orders",
                     "company:register"):
            response = self.client.get(reverse(page))
            self.assertEqual(response.status_code, 200, page)
            self.assertContains(response, 'class="primary seller-nav"')
            self.assertNotContains(response, "Private listing")
        response = self.client.get("/business/manage/", {"term": "Phys", "status": "low"})
        self.assertContains(response, "Physics")
        self.assertNotContains(self.client.get("/business/manage/?status=sold"), "Physics")
        self.assertEqual(self.client.get(reverse("business:delete_item", args=[self.item.pk])).status_code, 405)
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())

    def test_company_dashboard_alias_dates_and_pin(self):
        company = Company.objects.create(user=self.seller, name="Bookshop")
        for route in ("company:dashboard", "business:company_dashboard", "company:edit_profile"):
            self.assertContains(self.client.get(reverse(route)), company.name)
        response = self.client.get("/company/dashboard/?start_date=bad")
        self.assertIn("start_date", response.context["dates"].errors)
        self.client.post(reverse("business:toggle_pin_item", args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_pinned)
        self.assertContains(self.client.get(reverse("company:profile", args=[company.pk])), self.item.title)

    def test_editing_legacy_listing_preserves_photo_and_saved_location(self):
        url = reverse("business:edit_item", args=[self.item.pk])
        self.assertContains(self.client.get(url), "item_images/book.jpg")
        self.assertRedirects(self.client.post(url, self.data), reverse("business:manage_items"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.image.name, "item_images/book.jpg")
        self.assertEqual(self.item.title, "Calculus")
        self.assertTrue(SellerMeetupLocation.objects.get(user=self.seller).is_default)
        response = self.client.post(url, {**self.data, "title": "Rejected", "remove_media_ids": self.item.media.get().pk})
        self.assertContains(response, "Add at least one product photo.")
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Calculus")
        self.assertEqual(self.item.media.count(), 1)

    def test_publish_and_edit_with_media(self):
        url = reverse("business:post_item") + f"?category={self.category.pk}"
        self.assertContains(self.client.post(url, self.data), "Add at least one product photo.")
        self.assertFalse(Item.objects.filter(title="Calculus").exists())
        with tempfile.TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            from django.contrib.staticfiles.finders import find
            with open(find("images/uconnect_192.png"), "rb") as source:
                upload = SimpleUploadedFile("cover.png", source.read(), "image/png")
            self.assertRedirects(self.client.post(url, {**self.data, "media_files": upload}),
                                 reverse("business:personal_dashboard"))
            product = Item.objects.get(title="Calculus")
            self.assertEqual(product.media.count(), 1)
            self.assertEqual(product.category_obj, self.category)
            self.assertEqual(product.contact_phone, "0712345678")

    def place_order(self, second_seller=False):
        self.client.force_login(self.buyer)
        self.client.post(reverse("customer:add_to_cart", args=[self.item.pk]))
        if second_seller:
            other = User.objects.create_user("other")
            item = Item.objects.create(seller=other, title="Art", price=500)
            self.client.post(reverse("customer:add_to_cart", args=[item.pk]))
        self.client.post("/checkout/", {
            "full_name": "Test Buyer", "phone": "0712345678", "campus_location": "Library",
            "payment_method": Order.PAY_COD, "fulfillment_method": Order.FULFILLMENT_PICKUP,
        })
        self.client.force_login(self.seller)
        order = Order.objects.get()
        return order, reverse("customer:seller_order_detail", args=[order.pk])

    def test_seller_status_updates_reach_buyer(self):
        order, url = self.place_order()
        self.assertContains(self.client.get("/orders/seller/?status=open&term=Test"), order.order_number)
        self.assertContains(self.client.get(url), "Library")
        self.client.post(url, {"action": "update_status", "status": Order.STATUS_READY})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.STATUS_READY)
        self.assertEqual(order.items.get().fulfillment_status, Order.STATUS_READY)
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(reverse("customer:order_detail", args=[order.pk])), "Ready for Pickup")

    def test_seller_with_shared_order_only_manages_their_items(self):
        order, url = self.place_order(second_seller=True)
        response = self.client.get(url)
        self.assertContains(response, "Physics")
        self.assertNotContains(response, "Art")
        self.assertNotContains(response, 'value="mark_paid"')
        self.client.post(url, {"action": "update_status", "status": Order.STATUS_COMPLETED})
        self.client.post(url, {"action": "mark_paid"})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.STATUS_PENDING)
        self.assertEqual(order.payment_status, Order.PAY_PENDING)
