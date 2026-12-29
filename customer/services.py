from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.urls import reverse

from business.models import Item, Notification
from django.utils import timezone
from django.utils.translation import gettext as _

from .cart import clear_cart, get_cart_lines
from .models import Order, OrderItem, Payment


class CheckoutError(Exception):
    pass


def shipping_fee(fulfillment_method, subtotal):
    # The buyer and seller agree delivery separately. U-Connect charges no fee.
    return Decimal("0.00")


@transaction.atomic
def place_order(request, cleaned_data):
    lines, subtotal, _fiat = get_cart_lines(request.session)
    snapshot = [[line["item"].pk, line["quantity"], str(line["unit_price"])] for line in lines]
    if request.session.get("checkout_items", snapshot) != snapshot:
        raise CheckoutError(_("The cart changed. Check your items and try again."))
    if not lines:
        raise CheckoutError("Your cart is empty.")

    if cleaned_data.get("payment_method", Order.PAY_COD) != Order.PAY_COD:
        raise CheckoutError(_("Cash on Delivery"))
    # Always lock in the same order for carts with overlapping products.
    locked_items = {
        item.pk: item for item in Item.objects.select_for_update()
        .filter(pk__in=[line["item"].pk for line in lines]).order_by("pk")
    }
    for line in lines:
        item = locked_items.get(line["item"].pk)
        if not item or item.status != "active" or item.price <= 0:
            raise CheckoutError(_("Item unavailable"))
        if item.seller_id == request.user.id:
            raise CheckoutError(_("You cannot order your own product."))
        if item.price != line["unit_price"]:
            raise CheckoutError(_("The cart changed. Check your items and try again."))
        if item.stock_quantity < line["quantity"]:
            raise CheckoutError(
                f"Not enough stock for {item.title}. Only {item.stock_quantity} left."
            )
        if line["quantity"] < item.minimum_order_quantity:
            raise CheckoutError(
                f"{item.title} requires a minimum quantity of {item.minimum_order_quantity}."
            )

    shipping = shipping_fee(cleaned_data["fulfillment_method"], subtotal)
    total = subtotal + shipping
    payment_method = Order.PAY_COD

    order = Order.objects.create(
        order_number=Order.generate_order_number(),
        buyer=request.user,
        status=Order.STATUS_PENDING,
        payment_method=payment_method,
        payment_status=Order.PAY_PENDING,
        fulfillment_method=cleaned_data["fulfillment_method"],
        full_name=cleaned_data["full_name"],
        phone=cleaned_data["phone"],
        email=cleaned_data.get("email") or request.user.email or "",
        campus_location=cleaned_data.get("campus_location") or "",
        address_line=cleaned_data.get("address_line") or "",
        notes=cleaned_data.get("notes") or "",
        subtotal_tan=subtotal,
        shipping_fee_tan=shipping,
        total_tan=total,
        fiat_currency_code="TZS",
    )

    Payment.objects.create(
        order=order,
        method=payment_method,
        amount_tan=total,
        status=Payment.STATUS_PENDING,
    )

    sellers_notified = set()
    for line in lines:
        item = locked_items[line["item"].pk]
        qty = line["quantity"]
        updated = Item.objects.filter(pk=item.pk, stock_quantity__gte=qty).update(
            stock_quantity=F("stock_quantity") - qty
        )
        if not updated:
            raise CheckoutError(f"Stock changed for {item.title}. Please try again.")

        item.refresh_from_db(fields=["stock_quantity"])
        if item.stock_quantity <= 0:
            Item.objects.filter(pk=item.pk).update(status="reserved")

        OrderItem.objects.create(
            order=order,
            item=item,
            seller_id=item.seller_id,
            company_id=item.company_id,
            title=item.title,
            sku=item.sku or "",
            unit_price_tan=item.price,
            quantity=qty,
            line_total_tan=(Decimal(item.price) * Decimal(qty)).quantize(
                Decimal("0.01")
            ),
        )

        if item.seller_id not in sellers_notified:
            sellers_notified.add(item.seller_id)
            Notification.objects.create(
                recipient_id=item.seller_id,
                message=f"New order {order.order_number} from {request.user.username}",
                link=reverse("customer:seller_order_detail", args=[order.pk]),
            )

    Notification.objects.create(
        recipient=request.user,
        message=f"Order {order.order_number} placed successfully",
        link=reverse("customer:order_detail", args=[order.pk]),
    )

    clear_cart(request.session)
    return order


@transaction.atomic
def cancel_order(order, by_user):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if by_user.pk != order.buyer_id and (not order.items.filter(seller=by_user).exists()
                                         or order.items.exclude(seller=by_user).exists()):
        raise CheckoutError(_("This order can no longer be cancelled."))
    if not order.can_cancel():
        raise CheckoutError(_("This order can no longer be cancelled."))

    if not order.stock_restored:
        for line in order.items.select_related("item"):
            if line.item_id:
                Item.objects.filter(pk=line.item_id).update(
                    stock_quantity=F("stock_quantity") + line.quantity,
                    status="active",
                )
            line.fulfillment_status = OrderItem.FULFILLMENT_CANCELLED
            line.save(update_fields=["fulfillment_status"])
        order.stock_restored = True

    order.status = Order.STATUS_CANCELLED
    order.cancelled_at = timezone.now()
    order.save(update_fields=["status", "cancelled_at", "stock_restored", "updated_at"])

    if by_user.pk != order.buyer_id:
        Notification.objects.create(
            recipient=order.buyer, message=f"Order {order.order_number} was cancelled",
            link=reverse("customer:order_detail", args=[order.pk]),
        )
    for sid in set(order.items.values_list("seller_id", flat=True)) - {by_user.pk}:
        Notification.objects.create(
            recipient_id=sid,
            message=f"Order {order.order_number} was cancelled",
            link=reverse("customer:seller_order_detail", args=[order.pk]),
        )
    return order


def handover_steps(order):
    ready = Order.STATUS_READY if order.fulfillment_method == Order.FULFILLMENT_PICKUP else Order.STATUS_SHIPPED
    return [Order.STATUS_PENDING, Order.STATUS_CONFIRMED, ready, Order.STATUS_COMPLETED]


def record_cash_handover(order, lines, seller):
    """Close this seller's reserved lines without deducting stock a second time."""
    from chat.models import ItemDeal

    for line in lines:
        if line.fulfillment_status in (Order.STATUS_COMPLETED, Order.STATUS_CANCELLED):
            continue
        line.fulfillment_status = Order.STATUS_COMPLETED
        line.save(update_fields=["fulfillment_status"])
        if not line.item_id:
            continue
        Item.objects.filter(pk=line.item_id).update(buyer=order.buyer)
        if not OrderItem.objects.filter(item_id=line.item_id).exclude(
            fulfillment_status__in=[Order.STATUS_COMPLETED, Order.STATUS_CANCELLED]
        ).exists():
            Item.objects.filter(pk=line.item_id, status="reserved", stock_quantity=0).update(status="sold")
        ItemDeal.objects.filter(
            seller=seller, buyer=order.buyer, item_id=line.item_id, status=ItemDeal.PENDING,
        ).update(status=ItemDeal.SOLD, quantity=line.quantity, closed_at=timezone.now(),
                 updated_at=timezone.now(), rating_requested=True)


@transaction.atomic
def update_sale(order_id, seller, action, status=None):
    """Serialize cash receipts, buyer cancellations and shared order updates."""
    order = Order.objects.select_for_update().get(pk=order_id)
    lines = list(order.items.filter(seller=seller).exclude(fulfillment_status=Order.STATUS_CANCELLED))
    if not lines or order.status in (Order.STATUS_CANCELLED, Order.STATUS_COMPLETED):
        return
    if all(line.fulfillment_status == Order.STATUS_COMPLETED for line in lines):
        return
    shared = order.items.exclude(seller=seller).exists()
    if action == "cancel" and not shared:
        cancel_order(order, seller)
        return
    steps = handover_steps(order)
    if action == "cash_received" and order.payment_method in (Order.PAY_COD, Order.PAY_MEETUP):
        record_cash_handover(order, lines, seller)
    elif action == "update_status" and status in steps[1:-1]:
        if all(line.fulfillment_status in steps and steps.index(line.fulfillment_status) >= steps.index(status)
               for line in lines):
            return
        # Allow sellers to skip confirmation when an order is already ready.
        rank = steps.index(status)
        for line in lines:
            if line.fulfillment_status in steps and steps.index(line.fulfillment_status) >= rank:
                continue
            line.fulfillment_status = status
            line.save(update_fields=["fulfillment_status"])
    else:
        return

    statuses = set(order.items.exclude(fulfillment_status=Order.STATUS_CANCELLED)
                    .values_list("fulfillment_status", flat=True))
    if statuses == {Order.STATUS_COMPLETED}:
        order.status = Order.STATUS_COMPLETED
        order.mark_paid(user=seller)
    else:
        # Buyers see shipment/completion only once all sellers reach that stage.
        order.status = next((key for key in steps if key in statuses), Order.STATUS_CONFIRMED)
        order.save(update_fields=["status", "updated_at"])
    Notification.objects.create(
        recipient=order.buyer, message=f"{seller.get_full_name() or seller.username} · {order.order_number} · "
        f"{_('Cash received') if action == 'cash_received' else _(dict(Order.STATUS_CHOICES)[status])}",
        link=reverse("customer:order_detail", args=[order.pk]),
    )
