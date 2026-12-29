from django.urls import path
from . import catalog, core, trade

app_name = "mobile_api"
urlpatterns = [
    # Session & taxonomy
    path("session/", core.session, name="session"),
    path("categories/", catalog.categories, name="categories"),
    # Users / Auth (mirrors /users/<action>/)
    path("users/<str:action>/", core.auth, name="users_auth"),
    # Items & Shops & Saved (mirrors /item/, /shops/, /saved/)
    path("item/", catalog.products, name="items"),
    path("item/<int:pk>/", catalog.detail, name="item_detail"),
    path("shops/", catalog.shops, name="shops"),
    path("shops/<int:pk>/", catalog.shop, name="personal_shop"),
    path("saved/", catalog.saved, name="saved"),
    path("saved/<int:pk>/", catalog.saved, name="save_item"),
    # Seller Business (mirrors /business/sell/, /business/manage/)
    path("business/sell/", catalog.inventory, name="post_item"),
    path("business/manage/", catalog.inventory, name="manage_items"),
    path("business/manage/<int:pk>/sale/", catalog.sell, name="local_sale"),
    # Chat & Deals (mirrors /chat/, /chat/inbox/, /chat/deal/<id>/sold/)
    path("chat/", trade.inbox, name="chat_index"),
    path("chat/inbox/", trade.inbox, name="chat_inbox"),
    path("chat/deal/<int:pk>/sold/", trade.close_deal, name="deal_mark_sold"),
    path("chat/<int:pk>/", trade.thread, name="chat_thread"),
    # Checkout & Orders (mirrors /checkout/, /orders/, /orders/seller/, /orders/<id>/cancel/)
    path("checkout/", trade.orders, name="checkout"),
    path("orders/", trade.orders, name="my_orders"),
    path("orders/seller/", trade.seller_orders, name="seller_orders"),
    path("orders/<int:pk>/cancel/", trade.change_order, {"default_action": "cancel"}, name="cancel_order"),
    path("orders/<int:pk>/", trade.change_order, name="order_detail"),
    # Backwards-compatible aliases
    path("auth/<str:action>/", core.auth),
    path("products/", catalog.products),
    path("products/<int:pk>/", catalog.detail),
    path("inventory/", catalog.inventory),
    path("inventory/<int:pk>/sale/", catalog.sell),
    path("messages/", trade.inbox),
    path("messages/<int:pk>/", trade.thread),
    path("deals/<int:pk>/sale/", trade.close_deal),
]
