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

    def test_cash_per_seller_and_invoice_privacy(self):
        order, url = self.place_order(second_seller=True)
        invoice = reverse("customer:order_invoice", args=[order.pk])
        receipt = self.client.get(invoice)
        self.assertContains(receipt, "Physics")
        self.assertNotContains(receipt, "Art")
        self.assertContains(receipt, url)
        self.assertEqual(receipt.context["seller_total"], 5000)
        self.client.post(url, {"action": "cash_received"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PAY_PENDING)
        self.assertFalse(order.can_cancel())
        self.client.force_login(self.buyer)
        self.client.post(reverse("customer:cancel_order", args=[order.pk]))
        self.assertContains(self.client.get(invoice), "Art")
        self.client.force_login(User.objects.get(username="other"))
        self.client.post(url, {"action": "cash_received"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PAY_PAID)
        self.assertEqual(order.status, Order.STATUS_COMPLETED)
        self.assertEqual(order.payment.status, "confirmed")

    def test_seller_can_cancel_before_handover_once(self):
        order, url = self.place_order()
        for action in ("cancel", "cancel", "cash_received"):
            self.client.post(url, {"action": action})
        order.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 2)
        self.assertEqual(order.status, Order.STATUS_CANCELLED)
        self.assertEqual(order.payment_status, Order.PAY_PENDING)

    def test_company_locations(self):
        from company.models import Region, District
        region = Region.objects.create(name="Test Region")
        district = District.objects.create(region=region, name="Test District")
        other = District.objects.create(region=Region.objects.create(name="Other Region"), name="Elsewhere")
        endpoint = reverse("company:ajax_load_districts")
        self.assertEqual(self.client.get(endpoint, {"region": "wrong"}).json(), [])
        self.assertEqual(self.client.get(endpoint, {"region": region.pk}).json(),
                         [{"id": district.pk, "name": district.name}])
        data = {"name": "Local shop", "region": region.pk, "district": other.pk,
                "whatsapp_number": "255712345678"}
        url = reverse("company:register")
        self.assertIn("district", self.client.post(url, data).context["form"].errors)
        self.assertRedirects(self.client.post(url, {**data, "district": district.pk}),
                             reverse("company:dashboard"))
        self.assertEqual(Company.objects.get(user=self.seller).district, district)

    def test_shop_directory_and_personal_store(self):
        self.item.general_location = "Mbweni"
        self.item.save()
        for n in range(4):
            Item.objects.create(title=f"Book {n}", price=8000, seller=self.seller, general_location="Mbweni")
        self.client.logout()
        url = reverse("customer:personal_shop", args=[self.seller.pk])
        shops = self.client.get("/shops/?area=Mbweni")
        self.assertContains(shops, url)
        self.assertEqual(len(shops.context["page"][0].preview), 3)
        self.assertNotContains(self.client.get("/shops/?area=Mwanza"), url)
        self.assertContains(self.client.get(url), "Physics")
        self.assertEqual(self.client.get(reverse("customer:personal_shop", args=[self.buyer.pk])).status_code, 404)
        self.assertContains(self.client.get("/?area=Mbweni"), "Physics")
        self.assertNotContains(self.client.get("/?area=Mwanza"), "Physics")
        Item.objects.update(stock_quantity=0)
        self.assertNotContains(self.client.get("/shops/"), url)
        self.assertNotContains(self.client.get("/"), "Physics")

    def test_company_shop_and_reviews(self):
        company = Company.objects.create(user=self.seller, name="Campus books", whatsapp_number="0655 123 456")
        self.client.force_login(self.buyer)
        url = reverse("company:profile", args=[company.pk])
        response = self.client.get(url, {"q": "Physics", "category": self.category.pk})
        self.assertContains(response, 'data-action="save"')
        self.assertContains(response, 'https://wa.me/255655123456')
        product = self.client.get(reverse("customer:item_detail", args=[self.item.pk]))
        self.assertContains(product, "tel:+255655123456")
        self.assertNotContains(product, "0712345678")
        self.assertContains(self.client.get("/shops/?q=Campus"), "Campus books")
        self.assertNotContains(self.client.get(url, {"q": "unmatched"}), "Physics")
        self.assertContains(self.client.get(url, {"category": "bad"}), "Physics")
        follow = reverse("company:toggle_follow", args=[company.pk])
        self.assertEqual(self.client.get(follow).status_code, 405)
        self.assertRedirects(self.client.post(follow), url)
        self.assertTrue(company.followers.filter(pk=self.buyer.pk).exists())
        review_url = reverse("company:add_review", args=[company.pk])
        self.client.post(review_url, {"rating": "8", "comment": "invalid"})
        self.assertFalse(company.reviews.exists())
        self.assertRedirects(self.client.post(review_url, {"rating": "4", "comment": "Good book"}), url)
        review = company.reviews.get()
        self.assertContains(self.client.get(url), "Good book")
        self.assertContains(self.client.get(reverse("company:edit_review", args=[review.pk])), "Good book")
        delete = reverse("company:delete_review", args=[review.pk])
        self.assertEqual(self.client.get(delete).status_code, 405)
        self.assertRedirects(self.client.post(delete), url)
        self.assertFalse(company.reviews.exists())
        self.assertContains(self.client.get(reverse("company:report", args=[company.pk])), "Campus books")

    def test_inquiry_draft_and_order_do_not_charge_stock_twice(self):
        from chat.models import ItemDeal, Message
        self.client.force_login(self.buyer)
        start = reverse("chat:start_chat", args=[self.seller.pk])
        room = self.client.get(start, {"item": self.item.pk}, follow=True)
        self.assertContains(room, "Habari!")
        self.assertFalse(Message.objects.exists())
        self.assertFalse(ItemDeal.objects.exists())
        response = self.client.post(room.request["PATH_INFO"], {"content": "Ipo?", "item": self.item.pk},
                                    HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(Message.objects.get().item_id, self.item.pk)
        deal = ItemDeal.objects.get()
        order, url = self.place_order()
        sale = reverse("chat:deal_mark_sold", args=[deal.pk])
        self.assertEqual(self.client.post(sale, data={"quantity": 1}, content_type="application/json").status_code, 400)
        self.client.post(url, {"action": "cash_received"})
        self.client.post(url, {"action": "cash_received"})
        self.client.post(sale, data={"quantity": 1}, content_type="application/json")
        self.item.refresh_from_db()
        order.refresh_from_db()
        deal.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 1)
        self.assertEqual(deal.status, ItemDeal.SOLD)
        self.assertEqual(order.payment_status, Order.PAY_PAID)
        self.assertEqual(order.status, Order.STATUS_COMPLETED)

    def test_own_item_and_stale_cart_cannot_be_ordered(self):
        add = reverse("customer:add_to_cart", args=[self.item.pk])
        self.assertEqual(self.client.get(add).status_code, 405)
        self.client.post(add)
        self.assertFalse(self.client.session.get("cart"))
        self.client.force_login(self.buyer)
        self.client.post(add)
        self.client.get("/checkout/")
        fields = {"full_name": "Test Buyer", "phone": "0712345678", "campus_location": "Library",
                  "payment_method": Order.PAY_COD, "fulfillment_method": Order.FULFILLMENT_PICKUP}
        self.client.post("/checkout/", {**fields, "payment_method": Order.PAY_BANK})
        self.assertFalse(Order.objects.exists())
        Item.objects.filter(pk=self.item.pk).update(price=5600)
        self.assertRedirects(self.client.post("/checkout/", fields), "/cart/")
        self.assertFalse(Order.objects.exists())

    def test_external_sale_cannot_repeat_or_change_another_shop(self):
        url = reverse("business:local_sale", args=[self.item.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.post(url, {"quantity": 1, "available": 2}).status_code, 404)
        self.client.force_login(self.seller)
        for _ in range(2):
            self.client.post(url, {"quantity": 1, "available": 2})
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 1)
        self.client.post(url, {"quantity": 1, "available": 1})
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "sold")
        self.assertNotContains(self.client.get("/"), self.item.title)

    def test_last_item_is_reserved_until_received(self):
        Item.objects.filter(pk=self.item.pk).update(stock_quantity=1)
        order, url = self.place_order()
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "reserved")
        self.assertIsNone(self.item.buyer)
        self.client.post(reverse("business:delete_item", args=[self.item.pk]))
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())
        self.client.post(url, {"action": "cash_received"})
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "sold")
        self.assertEqual(self.item.buyer, self.buyer)

    def test_localized_shops_and_invalid_photo(self):
        url = reverse("business:post_item") + f"?category={self.category.pk}"
        upload = SimpleUploadedFile("cover.png", b"invalid", "image/png")
        response = self.client.post(url, {**self.data, "media_files": upload})
        self.assertContains(response, "Choose a valid product photo.")
        self.assertFalse(Item.objects.filter(title="Calculus").exists())
        self.client.cookies["django_language"] = "sw"
        self.assertContains(self.client.get("/shops/"), "Maduka")
        self.assertContains(self.client.get("/"), "Maduka")
