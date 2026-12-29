import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.staticfiles.finders import find
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from business.models import Category, Item
from chat.models import Message, ItemDeal
from company.models import Company
from customer.models import Order
from users.models import EmailOTP, Profile


class AppTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("duka")
        Profile.objects.create(user=cls.owner, phone_number="0712345678")
        cls.buyer = User.objects.create_user("juma", password="strong1!")
        cls.category = Category.objects.create(name="Simu")
        cls.item = Item.objects.create(seller=cls.owner, title="Simu mpya", price=125000,
                                       category_obj=cls.category, general_location="Mbweni", stock_quantity=2)
        cls.url = "/api/v1/"

    def test_products_stores_and_discovery(self):
        Company.objects.create(name="Simu House", user=self.owner, whatsapp_number="0655123456")
        Item.objects.create(seller=self.owner, title="Sold", price=2, stock_quantity=0)
        rows = self.client.get(self.url + "item/?area=mbweni&q=simu").json()["results"]
        self.assertEqual([r["title"] for r in rows], [self.item.title])
        self.assertEqual(rows[0]["shop"], "Simu House")
        self.assertNotIn("phone", rows[0])
        self.assertEqual(self.client.get(self.url + f"item/{self.item.pk}/").json()["phone"], "255655123456")
        self.assertEqual(self.client.get(self.url + "shops/").json()["results"][0]["count"], 1)
        self.assertEqual(self.client.get(self.url + f"shops/{self.owner.pk}/").json()["shop"]["name"], "Simu House")
        self.assertEqual(self.client.get(self.url + "item/?page=no").status_code, 400)
        self.assertEqual(self.client.get(self.url + "business/manage/").status_code, 401)

    def test_session_csrf_saved_merge_and_logout(self):
        app = Client(enforce_csrf_checks=True)
        csrf = app.get(self.url + "session/").json()["csrf"]
        self.assertEqual(app.post(self.url + f"saved/{self.item.pk}/", {"save": 1}).status_code, 403)
        app.post(self.url + f"saved/{self.item.pk}/", {"save": 1}, HTTP_X_CSRFTOKEN=csrf)
        result = app.post(self.url + "users/login/", {"username": "juma", "password": "strong1!"},
                          HTTP_X_CSRFTOKEN=csrf, content_type="application/json").json()
        self.assertEqual(result["saved"], [self.item.pk])
        self.assertTrue(Profile.objects.get(user=self.buyer).watchlist.filter(pk=self.item.pk).exists())
        self.assertEqual(app.post(self.url + "users/logout/", HTTP_X_CSRFTOKEN=result["csrf"]).json()["user"], None)

    @patch("mobile_api.core.send_otp_email", return_value=True)
    def test_register_with_real_otp_check(self, send):
        data = {"username": "student9", "email": "test9@example.com", "password": "Study_Example-81", "phone": "0712345678"}
        response = self.client.post(self.url + "users/register/", data)
        self.assertTrue(response.json()["verify"])
        otp = EmailOTP.objects.get()
        self.assertEqual(Client().post(self.url + "users/verify-otp/", {"code": otp.otp_code}).status_code, 404)
        self.assertEqual(self.client.post(self.url + "users/verify-otp/", {"code": "bad"}).status_code, 400)
        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 1)
        self.assertEqual(self.client.post(self.url + "users/verify-otp/", {"code": otp.otp_code}).json()["user"]["username"], "student9")

    def test_messages_require_intent_and_ownership(self):
        self.client.force_login(self.buyer)
        route = self.url + f"chat/{self.owner.pk}/"
        self.assertEqual(self.client.get(route).json()["results"], [])
        self.assertFalse(Message.objects.exists())
        self.assertEqual(self.client.post(route, {"body": "Bado ipo?", "item": self.item.pk}).status_code, 200)
        deal = ItemDeal.objects.get()
        sold = self.url + f"chat/deal/{deal.pk}/sold/"
        self.assertEqual(self.client.post(sold, {"quantity": 1}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url + "chat/inbox/").json()["results"][0]["unread"], 1)
        thread = self.client.get(self.url + f"chat/{self.buyer.pk}/").json()
        self.assertEqual(thread["pending"][0]["id"], deal.pk)
        self.assertEqual(self.client.post(sold, {"quantity": 1}).status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 1)

    def test_cash_order_with_price_checks_and_separate_cart(self):
        self.client.force_login(self.buyer)
        self.client.post(f"/cart/add/{self.item.pk}/")
        fields = {"item": self.item.pk, "price": "125000", "quantity": 2,
                  "place": "Mbweni", "phone": "0712345678", "name": "Juma"}
        route = self.url + "orders/"
        checkout = self.url + "checkout/"
        self.assertEqual(self.client.post(checkout, {**fields, "price": 1}).status_code, 409)
        self.assertEqual(self.client.post(checkout, {**fields, "payment_method": "mobile_money"}).status_code, 400)
        created = self.client.post(checkout, fields).json()
        self.assertEqual(created["total"], 250000)
        self.assertEqual(self.client.session["cart"], {str(self.item.pk): 1})
        url = route + str(created["id"]) + "/"
        self.assertEqual(self.client.post(url, {"action": "cash_received"}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(route + "seller/").json()["results"][0]["total"], 250000)
        self.assertEqual(self.client.post(route + "seller/").status_code, 405)
        self.client.post(url, {"action": "cash_received"})
        self.assertEqual(Order.objects.get().payment_status, Order.PAY_PAID)

    def test_publish_edit_and_record_sale(self):
        self.client.force_login(self.owner)
        data = {"category": self.category.pk, "title": "Tablet", "price": "320000",
                "stock_quantity": 3, "general_location": "Zanzibar", "condition": "used", "description": "Nzuri"}
        sell_url = self.url + "business/sell/"
        url = self.url + "business/manage/"
        with tempfile.TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            self.assertEqual(self.client.post(sell_url, data).status_code, 400)
            with open(find("images/uconnect_192.png"), "rb") as f:
                photo = SimpleUploadedFile("item.png", f.read(), "image/png")
            created = self.client.post(sell_url, {**data, "media_files": photo}).json()
            self.assertIn("image", created)
            updated = self.client.post(url, {**data, "id": created["id"], "previous": 3, "price": 300000})
            self.assertEqual(updated.json()["price"], 300000)
            sale = url + str(created["id"]) + "/sale/"
            self.assertEqual(self.client.post(sale, {"previous": 3, "quantity": 1}).json()["stock"], 2)
            self.assertEqual(self.client.post(sale, {"previous": 3, "quantity": 1}).status_code, 409)
            self.client.force_login(self.buyer)
            self.assertEqual(self.client.post(sale, {"previous": 2, "quantity": 1}).status_code, 404)

    def test_local_labels_search_and_shop_location(self):
        shop = Company.objects.create(user=self.owner, name="Simu House", address="Mwanakwerekwe")
        category = Category.objects.create(name="Footwear")
        Item.objects.create(seller=self.owner, company=shop, category_obj=category,
                            title="Sneakers", price=65000, stock_quantity=1)
        data = self.client.get(self.url + "item/", {"q": "Viatu"}).json()["results"]
        self.assertEqual([r["title"] for r in data], ["Sneakers"])
        self.assertEqual(data[0]["area"], "Mwanakwerekwe")
        self.assertIn({"id": category.pk, "name": "Viatu", "parent_id": None},
                      self.client.get(self.url + "categories/").json()["results"])

    def test_delivery_and_decline_restore_once(self):
        self.client.force_login(self.buyer)
        fields = {"item": self.item.pk, "quantity": 2, "name": "Juma", "phone": "0712345678",
                  "place": "Mbweni", "price": 125000}
        endpoint = self.url + "orders/"
        self.assertEqual(self.client.post(endpoint, {**fields, "method": "invalid"}).status_code, 400)
        order = self.client.post(endpoint, {**fields, "method": "delivery"}).json()
        self.assertTrue(order["delivery"])
        change = endpoint + str(order["id"]) + "/"
        self.assertEqual(self.client.post(change, {"action": "decline"}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertTrue(self.client.get(endpoint + "seller/").json()["results"][0]["cancellable"])
        self.assertEqual(self.client.post(change, {"action": "decline"}).status_code, 200)
        self.assertEqual(self.client.post(change, {"action": "decline"}).status_code, 400)
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 2)
        self.assertEqual(self.item.status, "active")

    def test_buyer_cancel_endpoint_and_saved_body_route(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.post(self.url + "saved/", {"item": self.item.pk, "save": 1}).status_code, 200)
        order = self.client.post(self.url + "checkout/", {
            "item": self.item.pk, "quantity": 1, "name": "Juma", "phone": "0712345678",
            "place": "Mbweni", "price": 125000,
        }).json()
        self.assertEqual(self.client.post(self.url + f"orders/{order['id']}/cancel/").status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.stock_quantity, 2)

    def test_legacy_route_aliases(self):
        self.assertEqual(self.client.get(self.url + "products/").json()["results"][0]["id"], self.item.pk)
        self.assertEqual(self.client.get(self.url + f"products/{self.item.pk}/").json()["id"], self.item.pk)
        login_resp = self.client.post(self.url + "auth/login/", {"username": "juma", "password": "strong1!"},
                                      content_type="application/json")
        self.assertEqual(login_resp.status_code, 200)
        self.assertEqual(self.client.get(self.url + "inventory/").status_code, 200)
        self.assertEqual(self.client.get(self.url + "messages/").status_code, 200)
