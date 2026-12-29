from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone

from business.contacts import normalize_tz_phone
from chat.deals import ensure_item_deal, mark_deal_sold
from chat.forms import MessageForm
from chat.models import Conversation, ItemDeal, Message
from chat.views import get_user_conversations
from customer.forms import CheckoutForm
from customer.market import listings
from customer.models import Order, OrderItem
from customer.services import cancel_order, place_order, update_sale
from .core import endpoint, integer, name, page, Problem, validate
from .catalog import image


def display(user):
    shop = getattr(user, "company_profile", None)
    return shop.name if shop else name(user)


@endpoint("GET", private=True)
def inbox(request):
    result = []
    for chat in get_user_conversations(request.user):
        last = chat["last_message"]
        partner = chat["other_user"]
        result.append({"id": partner.pk, "name": display(partner), "unread": chat["unread_count"],
                       "message": last.content or "Picha", "time": timezone.localtime(last.timestamp).isoformat()})
    return {"results": result}


def message(request, row):
    return {"id": row.pk, "mine": row.sender_id == request.user.pk, "body": row.content,
            "image": image(request, row.image), "item": row.item_id,
            "title": row.item.title if row.item_id else None,
            "time": timezone.localtime(row.timestamp).isoformat()}


@endpoint("GET", "POST", private=True)
def thread(request, pk):
    partner = get_object_or_404(User, pk=pk, is_active=True)
    if partner == request.user:
        raise Problem("Huwezi kujitumia ujumbe.")
    room = Conversation.objects.filter(participants=request.user).filter(participants=partner).first()
    if request.method == "POST":
        body = request.data.get("body", "").strip()
        if not body or len(body) > 3000:
            raise Problem("Andika ujumbe wa herufi 1 hadi 3000.")
        item = None
        if request.data.get("item"):
            item = get_object_or_404(listings(), pk=integer(request.data["item"]), seller=partner)
        form = MessageForm({"content": body})
        validate(form)
        with transaction.atomic():
            if room is None:
                room = Conversation.objects.create()
                room.participants.add(request.user, partner)
            row = form.save(commit=False)
            row.conversation, row.sender, row.item = room, request.user, item
            row.save()
            room.save()
            if item:
                ensure_item_deal(conversation=room, item=item, seller=partner, buyer=request.user)
        return message(request, row)
    if not room:
        return {"results": [], "pending": [], "more": False}
    rows = room.messages.select_related("item").order_by("-pk")
    if request.GET.get("before"):
        rows = rows.filter(pk__lt=integer(request.GET["before"]))
    if request.GET.get("after"):
        rows = rows.filter(pk__gt=integer(request.GET["after"], 0)).order_by("pk")
    rows = list(rows[:41])
    visible = sorted(rows[:40], key=lambda row: row.pk)
    if visible:
        room.messages.filter(pk__in=[r.pk for r in visible], sender=partner, is_read=False).update(is_read=True)
    deals = ItemDeal.objects.filter(conversation=room, status=ItemDeal.PENDING,
                                    seller=request.user, item__status="active").select_related("item")
    return {"results": [message(request, row) for row in visible], "more": len(rows) > 40,
            "pending": [{"id": d.pk, "title": d.item.title, "stock": d.item.stock_quantity,
                         "minimum": max(1, d.item.minimum_order_quantity)} for d in deals[:10]
                        if d.item.stock_quantity >= max(1, d.item.minimum_order_quantity)]}


@endpoint("POST", private=True)
def close_deal(request, pk):
    deal = get_object_or_404(ItemDeal, pk=pk, seller=request.user)
    try:
        mark_deal_sold(deal, integer(request.data.get("quantity")))
    except ValueError as error:
        raise Problem(str(error), 409)
    return {"ok": True}


def order_info(order, seller):
    lines = list(order.items.all())
    done = all(row.fulfillment_status == Order.STATUS_COMPLETED for row in lines)
    return {
        "id": order.pk, "number": order.order_number,
        "status": Order.STATUS_COMPLETED if seller and done else order.status,
        "paid": done if seller else order.payment_status == Order.PAY_PAID,
        "delivery": order.fulfillment_method == Order.FULFILLMENT_DELIVERY,
        "place": order.address_line or order.campus_location,
        "total": int(sum(line.line_total_tan for line in lines) if seller else order.total_tan),
        "cancellable": order.can_cancel() and (not seller or order.single_seller),
        "time": timezone.localtime(order.created_at).isoformat(),
        "buyer": order.buyer_id, "name": order.full_name, "phone": normalize_tz_phone(order.phone),
        "items": [{"title": row.title, "seller": row.seller_id, "shop": display(row.seller),
                   "qty": row.quantity, "status": row.fulfillment_status} for row in lines],
    }


@endpoint("GET", "POST", private=True)
def orders(request):
    if request.method == "POST":
        fields = request.data
        pk, quantity = integer(fields.get("item")), integer(fields.get("quantity"))
        product = get_object_or_404(listings(), pk=pk)
        try:
            expected = Decimal(fields.get("price", ""))
        except InvalidOperation:
            raise Problem("Bei haijasomeka.")
        if not expected.is_finite() or expected != product.price or not max(1, product.minimum_order_quantity) <= quantity <= product.stock_quantity:
            raise Problem("Bei au idadi imebadilika. Fungua bidhaa tena.", 409)
        if fields.get("payment_method", Order.PAY_COD) != Order.PAY_COD:
            raise Problem("Lipa unapopokea bidhaa.")
        if fields.get("method", "pickup") not in ("delivery", "pickup"):
            raise Problem("Chagua kuchukua au kuletewa bidhaa.")
        delivery = fields.get("method") == "delivery"
        checkout = CheckoutForm({
            "payment_method": Order.PAY_COD,
            "fulfillment_method": Order.FULFILLMENT_DELIVERY if delivery else Order.FULFILLMENT_PICKUP,
            "address_line" if delivery else "campus_location": fields.get("place", ""),
            "full_name": fields.get("name", ""), "phone": fields.get("phone", ""),
        }, user=request.user)
        data = validate(checkout)
        # One-product mobile checkout must never consume or change the shopper's web cart.
        cart = SessionStore()
        cart["cart"] = {str(pk): quantity}
        cart["checkout_items"] = [[pk, quantity, str(product.price)]]
        order = place_order(SimpleNamespace(user=request.user, session=cart), data)
        return order_info(order, False)
    return _list_orders(request, request.GET.get("role") == "seller")


def _list_orders(request, seller):
    query = Order.objects.filter(payment_method=Order.PAY_COD)
    lines = OrderItem.objects.select_related("seller__company_profile")
    if seller:
        others = OrderItem.objects.filter(order_id=OuterRef("pk")).exclude(seller=request.user)
        query = query.filter(items__seller=request.user).annotate(single_seller=~Exists(others)).distinct()
        lines = lines.filter(seller=request.user)
    else:
        query = query.filter(buyer=request.user)
    query = query.prefetch_related(Prefetch("items", queryset=lines)).order_by("-pk")
    return page(request, query, lambda order: order_info(order, seller))


@endpoint("GET", private=True)
def seller_orders(request):
    return _list_orders(request, True)


@endpoint("POST", private=True)
def change_order(request, pk, default_action=None):
    action = request.data.get("action") or default_action
    if action in ("cancel", "decline"):
        orders = Order.objects.filter(payment_method=Order.PAY_COD)
        if action == "decline":
            orders = orders.filter(items__seller=request.user).distinct()
        else:
            orders = orders.filter(buyer=request.user)
        cancel_order(get_object_or_404(orders, pk=pk), request.user)
    else:
        order = get_object_or_404(Order.objects.distinct(), pk=pk, items__seller=request.user,
                                  payment_method=Order.PAY_COD)
        if action == "cash_received":
            update_sale(pk, request.user, action)
        elif action in ("confirmed", "ready"):
            status = Order.STATUS_SHIPPED if order.fulfillment_method == Order.FULFILLMENT_DELIVERY else Order.STATUS_READY
            update_sale(pk, request.user, "update_status", Order.STATUS_CONFIRMED if action == "confirmed" else status)
        else:
            raise Problem("Chaguo halipo.")
    return {"ok": True}
