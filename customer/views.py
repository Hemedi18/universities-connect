from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F, OuterRef, Prefetch, Q, Subquery
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from business.forms import CommentForm
from business.models import Category, Item, ProductAttributeValue
from business.models import Notification

from . import cart as cart_utils
from .forms import CheckoutForm, PaymentReferenceForm
from .models import Order, OrderItem
from .market import listings, location_query, search_query
from .saved import saved_ids, set_saved
from .services import CheckoutError, cancel_order, place_order, handover_steps, update_sale


def _category_ids_for_param(category_id):
    """Resolve category GET param to id list including children."""
    if not category_id:
        return None, None, None
    if str(category_id).isdecimal() and len(category_id) <= 18:
        category = get_object_or_404(Category, id=category_id)
    else:
        category = get_object_or_404(Category, slug=category_id)
    children_ids = list(category.children.values_list("id", flat=True))
    return category, category.slug, [category.id] + children_ids


def search_suggest(request):
    """Live search suggestions for the storefront search boxes."""
    q = (request.GET.get("q") or "").strip()
    if len(q) < 1:
        return JsonResponse({"query": q, "items": [], "categories": []})

    items_qs = listings().filter(search_query(q))
    area = request.GET.get("area", "").strip()[:100]
    if area:
        items_qs = items_qs.filter(location_query(area))

    category_id = request.GET.get("category")
    if category_id:
        _cat, _slug, cat_ids = _category_ids_for_param(category_id)
        if cat_ids:
            items_qs = items_qs.filter(category_obj_id__in=cat_ids)

    items_qs = items_qs.select_related("category_obj", "company").order_by(
        "-created_at"
    )[:8]
    items = []
    for item in items_qs:
        items.append(
            {
                "id": item.id,
                "title": item.title,
                "price": f"{item.price:.0f}",
                "url": reverse("customer:item_detail", args=[item.id]),
                "image": item.image.url if item.image else "",
                "meta": (
                    item.category_obj.name
                    if item.category_obj_id
                    else (item.company.name if item.company_id else "")
                ),
            }
        )

    categories = [
        {
            "id": cat.id,
            "name": cat.name,
            "url": f"{reverse('customer:home')}?category={cat.slug}&view=shop",
        }
        for cat in Category.objects.filter(name__icontains=q).order_by("name")[:4]
    ]

    return JsonResponse({"query": q, "items": items, "categories": categories})


def home(request):
    from datetime import timedelta

    from django.db.models import Case, IntegerField, Value, When
    from django.db.models.functions import Coalesce
    from django.utils import timezone

    from recommend.models import ItemFeature
    from recommend.services import get_recommendations

    if request.GET.get("reset"):
        request.session.pop("last_search", None)
        return redirect("customer:home")
    if request.GET.get("browse"):
        return redirect("customer:home")

    query = (request.GET.get("q") or "").strip()
    category, slug, category_ids = _category_ids_for_param(request.GET.get("category"))
    filter_status = request.GET.get("filter", "")
    default_sort = "newest" if query or category or filter_status else "recommended"
    sort_by = request.GET.get("sort") or default_sort
    items = listings()
    area = request.GET.get("area", "").strip()[:100]
    if area:
        items = items.filter(location_query(area))
    if query:
        request.session["last_search"] = query
        items = items.filter(search_query(query))
        if not request.GET.get("page"):
            from recommend.events import log_event_from_request
            from recommend.models import InteractionEvent

            log_event_from_request(
                request, InteractionEvent.SEARCH, metadata={"query": query[:200]}
            )
    if category_ids:
        items = items.filter(category_obj_id__in=category_ids)
    if filter_status == "new":
        items = items.filter(created_at__gte=timezone.now() - timedelta(days=7))
    elif filter_status == "discount":
        items = items.filter(compare_at_price__gt=F("price"))
    elif filter_status == "bestseller" and not request.GET.get("sort"):
        sort_by = "popular"

    if sort_by in ("popular", "bestseller"):
        purchases = ItemFeature.objects.filter(item_id=OuterRef("pk")).values("purchase_count")[:1]
        items = items.annotate(
            purchases=Coalesce(Subquery(purchases), Value(0))
        ).order_by("-purchases", "-views", "-pk")
    elif sort_by == "recommended":
        # Put ranked picks first without limiting the rest of the catalogue.
        recs, _ = get_recommendations(request, count=50)
        rank = Case(
            *[When(pk=rec["item_id"], then=pos) for pos, rec in enumerate(recs)],
            default=len(recs),
            output_field=IntegerField(),
        )
        items = items.order_by(rank, "-created_at", "-pk")
    elif sort_by == "brand_asc":
        brand = ProductAttributeValue.objects.filter(
            product=OuterRef("pk"),
            attribute__name__in=["Brand", "Make", "Provider", "Publisher", "Company"],
        ).values("value")[:1]
        items = items.annotate(brand_name=Subquery(brand)).order_by("brand_name", "-pk")
    else:
        order = {"price_asc": "price", "price_desc": "-price", "oldest": "created_at"}
        items = items.order_by(order.get(sort_by, "-created_at"), "-pk")

    page = Paginator(items, 20).get_page(request.GET.get("page"))
    context = {
        "items": page,
        "saved_ids": saved_ids(request),
        "query": query,
        "area": area,
        "current_category": slug,
        "current_category_name": category.name if category else "",
        "sort_by": sort_by,
        "filter_status": filter_status,
    }
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        html = render_to_string("business/partials/items_list.html", context, request=request)
        return JsonResponse({"html": html, "has_next": page.has_next()})

    context["categories"] = Category.objects.filter(parent=None).filter(
        Q(items__in=listings()) | Q(children__items__in=listings())
    ).distinct().order_by("name")
    return render(request, "business/home.html", context)


def saved_items(request):
    ids = saved_ids(request)
    items = Item.objects.filter(id__in=ids).select_related("category_obj", "seller", "company").order_by("-created_at")
    return render(request, "customer/saved.html", {"items": items, "saved_ids": ids})


@require_POST
def save_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    saved = request.POST.get("saved") == "1"
    if saved and item.status != "active":
        return JsonResponse({"error": _("Item unavailable")}, status=400)
    set_saved(request, item, saved)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"saved": saved})
    return redirect("customer:saved")


def about(request):
    return render(request, "business/about.html")


def contact(request):
    return render(request, "business/contact.html")


def documentation(request):
    return render(request, "business/documentation.html")


def item_detail(request, item_id):
    item = get_object_or_404(
        Item.objects.select_related(
            "company", "category_obj", "seller", "seller__profile"
        ).prefetch_related("attribute_values__attribute", "media"),
        pk=item_id, seller__is_active=True,
    )

    viewed_items = request.session.get("viewed_items", [])
    if item_id not in viewed_items and request.user != item.seller:
        item.views = F("views") + 1
        item.save(update_fields=["views"])
        item.refresh_from_db()
        viewed_items.append(item_id)
        request.session["viewed_items"] = viewed_items
        try:
            from recommend.events import log_event_from_request
            from recommend.models import InteractionEvent

            log_event_from_request(request, InteractionEvent.VIEW, item_id=item.id)
        except Exception:
            pass

    gallery = item.gallery_media()
    gallery_images = [m for m in gallery if getattr(m, "media_type", "") == "image"]
    gallery_video = next(
        (m for m in gallery if getattr(m, "media_type", "") == "video"), None
    )
    if not gallery_video and item.video:
        gallery_video = type(
            "LegacyVideo",
            (),
            {"file": item.video, "media_type": "video"},
        )()

    related_items = []
    try:
        from recommend.models import ItemSimilarity
        from recommend.services import get_recommendations, recommendations_as_items

        sim_ids = list(
            ItemSimilarity.objects.filter(item_id=item.id)
            .order_by("-score")
            .values_list("similar_item_id", flat=True)[:6]
        )
        if sim_ids:
            from django.db.models import Case, IntegerField, When

            preserved = Case(
                *[When(pk=pk, then=pos) for pos, pk in enumerate(sim_ids)],
                output_field=IntegerField(),
            )
            related_items = list(
                listings().filter(pk__in=sim_ids)
                .exclude(id=item.id)
                .order_by(preserved)[:6]
            )
        if len(related_items) < 6:
            more, _ = get_recommendations(
                request, count=6, seed_item_id=item.id, exclude_ids={item.id}
            )
            for extra in recommendations_as_items(more):
                if (extra.stock_quantity >= max(1, extra.minimum_order_quantity)
                        and extra.price > 0 and extra.seller.is_active
                        and extra.id not in {r.id for r in related_items}):
                    related_items.append(extra)
                if len(related_items) >= 6:
                    break
    except Exception:
        related_items = []

    if len(related_items) < 6:
        filler = list(
            listings().filter(category_obj=item.category_obj)
            .exclude(id__in=[item.id] + [r.id for r in related_items])
            .order_by("-views")[: 6 - len(related_items)]
        )
        related_items.extend(filler)

    comments = item.comments.select_related("user").order_by("-created_at")
    if request.method == "POST" and request.user.is_authenticated:
        comment_form = CommentForm(request.POST)
        if comment_form.is_valid():
            comment = comment_form.save(commit=False)
            comment.item = item
            comment.user = request.user
            comment.save()
            return redirect("customer:item_detail", item_id=item.id)
    else:
        comment_form = CommentForm()

    avg_rating = None
    review_count = 0
    rating_bars = []

    from chat.models import DealRating
    from company.models import Review

    company_reviews = Review.objects.none()
    if item.company_id:
        company_reviews = Review.objects.filter(company_id=item.company_id)

    deal_ratings = DealRating.objects.filter(item_id=item.id)
    # Prefer combined average of company reviews + deal ratings for this item
    scores = []
    for r in company_reviews.values_list("rating", flat=True):
        scores.append(int(r))
    for r in deal_ratings.values_list("rating", flat=True):
        scores.append(int(r))
    review_count = len(scores)
    if review_count:
        avg = sum(scores) / review_count
        avg_rating = f"{avg:.1f}"
        dist = {i: 0 for i in range(1, 6)}
        for s in scores:
            dist[max(1, min(5, int(s)))] += 1
        rating_bars = [
            {
                "stars": s,
                "count": dist[s],
                "pct": int(round(100 * dist[s] / review_count)) if review_count else 0,
            }
            for s in range(5, 0, -1)
        ]

    from business.contacts import contact_bundle

    contact = contact_bundle(request, item)

    discount_pct = 0
    if item.compare_at_price and item.compare_at_price > item.price:
        try:
            discount_pct = int(round((float(item.compare_at_price) - float(item.price)) / float(item.compare_at_price) * 100))
        except (ZeroDivisionError, ValueError, TypeError):
            discount_pct = 0

    return render(
        request,
        "business/item_detail.html",
        {
            "item": item,
            "saved_ids": saved_ids(request),
            "discount_pct": discount_pct,
            "gallery_images": gallery_images,
            "gallery_video": gallery_video,
            "related_items": related_items,
            "comments": comments,
            "comment_form": comment_form,
            "minimum": max(1, item.minimum_order_quantity),
            "price_label": f"Tsh {item.price:,.0f}",
            "compare_label": (
                f"Tsh {item.compare_at_price:,.0f}"
                if item.compare_at_price and item.compare_at_price > item.price
                else None
            ),
            "item_attrs": item.attribute_values.all(),
            "avg_rating": avg_rating,
            "review_count": review_count,
            "rating_bars": rating_bars,
            **contact,
        },
    )


def whatsapp_share(request, item_id):
    """Legacy URL — open WhatsApp chat directly (no intermediate page)."""
    from business.contacts import contact_bundle
    from business.models import Item

    item = get_object_or_404(
        Item.objects.select_related("company", "seller", "seller__profile"),
        pk=item_id,
        status="active",
    )
    contact = contact_bundle(request, item)
    if contact.get("whatsapp_url"):
        return redirect(contact["whatsapp_url"])
    messages.warning(request, "Seller hana namba ya WhatsApp.")
    return redirect("customer:item_detail", item_id=item.id)


@require_POST
def add_to_cart(request, item_id):
    try:
        qty = max(1, int(request.POST.get("quantity", 1)))
    except (TypeError, ValueError):
        qty = 1

    if request.user.is_authenticated and Item.objects.filter(pk=item_id, seller=request.user).exists():
        ok, err = False, _("You cannot order your own product.")
    else:
        ok, err = cart_utils.add_item(request.session, item_id, qty)

    is_ajax = (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
        or request.POST.get("ajax") == "1"
        or request.GET.get("ajax") == "1"
    )

    if not ok:
        if is_ajax:
            return JsonResponse({"success": False, "error": err or "Could not add item to cart."}, status=400)
        messages.error(request, err or "Could not add item to cart.")
        return redirect("customer:item_detail", item_id=item_id)

    try:
        from recommend.events import log_event_from_request
        from recommend.models import InteractionEvent

        log_event_from_request(
            request,
            InteractionEvent.ADD_TO_CART,
            item_id=item_id,
            metadata={"quantity": qty},
        )
    except Exception:
        pass

    count = cart_utils.cart_item_count(request.session)
    total_qty = sum(cart_utils.get_cart(request.session).values())

    try:
        item_title = Item.objects.filter(pk=item_id).values_list("title", flat=True).first()
    except Exception:
        item_title = None

    if is_ajax:
        return JsonResponse({
            "success": True,
            "message": f"'{item_title or 'Item'}' added to cart!",
            "cart_count": count,
            "total_qty": total_qty,
            "item_id": item_id,
        })

    if request.method == "POST" and request.POST.get("buy_now"):
        messages.success(request, "Ready for checkout.")
        return redirect("customer:checkout")

    messages.success(request, "Added to cart.")
    return redirect("customer:view_cart")


@require_POST
def update_cart(request, item_id):
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 1
    if str(item_id) not in cart_utils.get_cart(request.session):
        return redirect("customer:view_cart")
    ok, err = cart_utils.update_item(request.session, item_id, quantity)
    if not ok:
        messages.error(request, err or "Could not update cart.")
    return redirect("customer:view_cart")


@require_POST
def remove_from_cart(request, item_id):
    cart_utils.remove_item(request.session, item_id)
    messages.info(request, _("Item removed from cart."))
    return redirect("customer:view_cart")


@require_POST
def clear_cart(request):
    cart_utils.clear_cart(request.session)
    messages.info(request, _("Cart cleared."))
    return redirect("customer:view_cart")


def view_cart(request):
    from business.contacts import contact_bundle

    lines, subtotal, fiat_total = cart_utils.get_cart_lines(request.session)
    for line in lines:
        line["contact"] = contact_bundle(request, line["item"])
    return render(
        request,
        "business/cart.html",
        {
            "cart_lines": lines,
            "cart_total_tan": subtotal,
            "cart_total_fiat": fiat_total,
            "cart_count": len(lines),
        },
    )


@login_required
def checkout(request):
    cart_before = cart_utils.get_cart(request.session)
    lines, subtotal, fiat_total = cart_utils.get_cart_lines(request.session)
    snapshot = [[line["item"].pk, line["quantity"], str(line["unit_price"])] for line in lines]
    if request.method == "POST" and cart_before != cart_utils.get_cart(request.session):
        messages.warning(request, _("The cart changed. Check your items and try again."))
        return redirect("customer:view_cart")
    if not lines:
        messages.warning(request, "Your cart is empty.")
        return redirect("customer:view_cart")

    if request.method == "POST":
        form = CheckoutForm(request.POST, user=request.user)
        if form.is_valid():
            try:
                order = place_order(request, form.cleaned_data)
            except CheckoutError as exc:
                messages.error(request, str(exc))
                return redirect("customer:view_cart")
            request.session.pop("checkout_items", None)
            return redirect("customer:order_success", order_id=order.pk)
    else:
        request.session["checkout_items"] = snapshot
        form = CheckoutForm(user=request.user)

    from .services import shipping_fee

    preview_shipping = shipping_fee(Order.FULFILLMENT_PICKUP, subtotal)
    delivery_fee = shipping_fee(Order.FULFILLMENT_DELIVERY, subtotal)
    return render(
        request,
        "customer/checkout.html",
        {
            "form": form,
            "cart_lines": lines,
            "subtotal_tan": subtotal,
            "pickup_fee": preview_shipping,
            "delivery_fee": delivery_fee,
            "pickup_total": subtotal + preview_shipping,
            "delivery_total": subtotal + delivery_fee,
            "cart_total_fiat": fiat_total,
        },
    )


@login_required
def order_success(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items"), pk=order_id, buyer=request.user
    )
    return render(request, "customer/order_success.html", {"order": order})


@login_required
def my_orders(request):
    orders = (
        Order.objects.filter(buyer=request.user)
        .prefetch_related("items")
        .order_by("-created_at")
    )
    return render(request, "customer/order_list.html", {"orders": orders})


def _order_steps(order):
    if order.status == Order.STATUS_CANCELLED:
        return []
    pickup = order.fulfillment_method == Order.FULFILLMENT_PICKUP
    steps = [
        (Order.STATUS_PENDING, _("Placed")),
        (Order.STATUS_CONFIRMED, _("Confirmed")),
        (Order.STATUS_READY if pickup else Order.STATUS_SHIPPED, _("Ready") if pickup else _("Shipped")),
        (Order.STATUS_COMPLETED, _("Completed")),
    ]
    current = {status: index for index, (status, _) in enumerate(steps)}
    position = current.get(order.status, 1)  # Processing follows confirmation.
    return [(label, index <= position) for index, (_, label) in enumerate(steps)]


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items__seller", "items__company", "payment"),
        pk=order_id,
        buyer=request.user,
    )
    ref_form = PaymentReferenceForm(
        initial={"payment_reference": order.payment_reference}
    )
    return render(
        request,
        "customer/order_detail.html",
        {"order": order, "ref_form": ref_form, "steps": _order_steps(order)},
    )


@login_required
@require_POST
def submit_payment_reference(request, order_id):
    order = get_object_or_404(Order, pk=order_id, buyer=request.user)
    form = PaymentReferenceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a valid payment reference.")
        return redirect("customer:order_detail", order_id=order.pk)
    if order.payment_method not in (Order.PAY_MOMO, Order.PAY_BANK):
        messages.error(request, "This payment method does not need a reference.")
        return redirect("customer:order_detail", order_id=order.pk)
    if order.payment_status == Order.PAY_PAID:
        messages.info(request, "This order is already paid.")
        return redirect("customer:order_detail", order_id=order.pk)

    order.payment_reference = form.cleaned_data["payment_reference"]
    order.payment_status = Order.PAY_AWAITING
    order.save(update_fields=["payment_reference", "payment_status", "updated_at"])
    if hasattr(order, "payment"):
        order.payment.reference = order.payment_reference
        order.payment.save(update_fields=["reference"])

    seller_ids = set(order.items.values_list("seller_id", flat=True))
    for sid in seller_ids:
        Notification.objects.create(
            recipient_id=sid,
            message=f"Payment reference submitted for {order.order_number}",
            link=reverse("customer:seller_order_detail", args=[order.pk]),
        )
    messages.success(request, "Payment reference submitted. Awaiting seller confirmation.")
    return redirect("customer:order_detail", order_id=order.pk)


@login_required
@require_POST
def cancel_my_order(request, order_id):
    order = get_object_or_404(Order, pk=order_id, buyer=request.user)
    try:
        cancel_order(order, request.user)
        messages.success(request, f"Order {order.order_number} cancelled.")
    except CheckoutError as exc:
        messages.error(request, str(exc))
    return redirect("customer:order_detail", order_id=order.pk)


@login_required
def order_invoice(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items"), pk=order_id
    )
    all_lines = list(order.items.all())
    seller_view = order.buyer_id != request.user.id and not request.user.is_staff
    lines = [line for line in all_lines if line.seller_id == request.user.id] if seller_view else all_lines
    if seller_view and not lines:
        return redirect("customer:home")
    return render(request, "customer/invoice.html", {
        "order": order, "lines": lines, "seller_view": seller_view,
        "shared": len(lines) != len(all_lines),
        "seller_total": sum(line.line_total_tan for line in lines),
    })


@login_required
def seller_orders(request):
    lines = OrderItem.objects.filter(seller=request.user)
    orders = Order.objects.filter(items__seller=request.user).distinct().prefetch_related(
        Prefetch("items", queryset=lines)
    ).order_by("-created_at", "-pk")
    term = request.GET.get("term", "").strip()
    status = request.GET.get("status", "")
    if term:
        orders = orders.filter(Q(order_number__icontains=term) | Q(full_name__icontains=term))
    if status == "open":
        orders = orders.exclude(status__in=(Order.STATUS_COMPLETED, Order.STATUS_CANCELLED))
    elif status in (Order.STATUS_COMPLETED, Order.STATUS_CANCELLED):
        orders = orders.filter(status=status)
    return render(request, "customer/seller_orders.html", {
        "orders": Paginator(orders, 20).get_page(request.GET.get("page")),
        "term": term,
        "status": status,
    })


@login_required
def seller_order_detail(request, order_id):
    from business.contacts import build_tel_url, normalize_tz_phone

    order = get_object_or_404(Order.objects.prefetch_related("items"), pk=order_id)
    my_items = [line for line in order.items.all() if line.seller_id == request.user.pk]
    if not my_items:
        return redirect("customer:seller_orders")
    if request.method == "POST":
        try:
            update_sale(order.pk, request.user, request.POST.get("action"), request.POST.get("status"))
        except CheckoutError as exc:
            messages.error(request, str(exc))
        return redirect("customer:seller_order_detail", order_id=order.pk)

    steps = handover_steps(order)
    pending = [line for line in my_items if line.fulfillment_status not in
               (Order.STATUS_COMPLETED, Order.STATUS_CANCELLED)]
    current = min((steps.index(line.fulfillment_status) if line.fulfillment_status in steps else 1
                   for line in pending), default=3)
    single = len(my_items) == len(order.items.all())
    return render(request, "customer/seller_order_detail.html", {
        "order": order, "my_items": my_items, "single_seller": single,
        "seller_total": sum(line.line_total_tan for line in my_items),
        "can_update": bool(pending) and order.status not in (Order.STATUS_CANCELLED, Order.STATUS_COMPLETED),
        "next_status": steps[current + 1] if current < 2 else None,
        "phone": normalize_tz_phone(order.phone), "tel_url": build_tel_url(order.phone),
    })
