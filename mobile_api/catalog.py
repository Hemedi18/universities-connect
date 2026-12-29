from urllib.parse import quote

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from business.contacts import normalize_tz_phone, seller_contact_phone
from business.forms import ItemForm
from business.models import Category, Item
from business.views import _save_media
from customer.market import listings, location_query, search_query
from customer.saved import saved_ids, set_saved
from .core import endpoint, integer, name, page, Problem, validate


# Keep the site's category IDs and original names for custom entries.
CATEGORY_LABELS = {
    "Books": "Vitabu", "Cars": "Magari", "Clothing": "Nguo",
    "Construction Materials": "Vifaa vya ujenzi", "Digital Services": "Huduma za kidijitali",
    "Drinks & Spirits": "Vinywaji", "Electronics": "Elektroniki", "Entertainment": "Burudani",
    "Fashion": "Mitindo", "Food": "Chakula", "Food & Beverages": "Vyakula na vinywaji",
    "Footwear": "Viatu", "Furniture": "Samani", "Health & Beauty": "Afya na urembo",
    "Heavy Machinery": "Mitambo", "Home & Kitchen": "Nyumbani na jikoni", "Industrial": "Viwandani",
    "Laptops": "Kompyuta mpakato", "Large Appliances": "Vifaa vikubwa", "Media & Books": "Vyombo vya habari na vitabu",
    "Motorcycles": "Pikipiki", "Others": "Nyingine", "Packaged Foods": "Vyakula vilivyofungashwa",
    "Pharmaceuticals": "Dawa", "Power Tools": "Zana za umeme", "Property Agencies": "Mawakala wa nyumba",
    "Real Estate": "Nyumba na viwanja", "Services": "Huduma", "Skincare": "Utunzaji wa ngozi",
    "Smartphones": "Simu", "Transportation": "Usafiri", "Watches & Jewelry": "Saa na vito",
    "Wearables/Audio": "Vifaa vya kuvalia na sauti",
}


def image(request, field):
    return request.build_absolute_uri(field.url) if field else None


def company_area(company):
    return str(company.district or company.region or company.address or "") if company else ""


def product(request, item, detail=False):
    shop = item.company
    area = item.get_general_location() or company_area(shop)
    available = item.status == "active" and item.price > 0 and item.stock_quantity >= max(1, item.minimum_order_quantity)
    data = {
        "id": item.pk, "title": item.title, "price": int(item.price),
        "before": int(item.compare_at_price) if item.compare_at_price and item.compare_at_price > item.price else None,
        "stock": item.stock_quantity, "minimum": max(1, item.minimum_order_quantity),
        "status": item.status, "available": available, "condition": item.condition,
        "area": area, "meeting": item.specific_location,
        "seller": item.seller_id, "shop": shop.name if shop else name(item.seller),
        "verified": bool(shop and shop.is_verified),
        "category": item.category_obj_id, "image": image(request, item.image),
        "pinned": item.is_pinned,
    }
    if detail:
        data.update(
            photos=[image(request, row.file) for row in item.gallery_media() if row.media_type == "image"],
            description=item.description, phone=normalize_tz_phone(seller_contact_phone(item)),
            map=item.get_google_maps_url() or (f"https://www.google.com/maps/search/?api=1&query={quote(area)}" if area else ""),
            url=request.build_absolute_uri(reverse("customer:item_detail", args=[item.pk])),
            specs=[{"name": v.attribute.name, "value": v.value} for v in item.attribute_values.all()],
        )
    return data


def filtered(request):
    query = listings().select_related("company__district", "company__region")
    term = request.GET.get("q", "").strip()[:100]
    area = request.GET.get("area", "").strip()[:100]
    if term:
        matching = [key for key, label in CATEGORY_LABELS.items() if term.casefold() in label.casefold()]
        query = query.filter(search_query(term) | Q(category_obj__name__in=matching)
                             | Q(category_obj__parent__name__in=matching))
    if area:
        query = query.filter(location_query(area))
    if request.GET.get("category"):
        root = integer(request.GET["category"])
        query = query.filter(category_obj_id__in=[root, *Category.objects.filter(parent_id=root).values_list("pk", flat=True)])
    return query


@endpoint("GET")
def products(request):
    sort = {"low": "price", "high": "-price", "popular": "-views"}.get(request.GET.get("sort"), "-created_at")
    return page(request, filtered(request).order_by(sort, "-pk"), lambda x: product(request, x))


@endpoint("GET")
def categories(request):
    result = list(Category.objects.order_by("name").values("id", "name", "parent_id"))
    for category in result:
        category["name"] = CATEGORY_LABELS.get(category["name"], category["name"])
    return {"results": result}


def detail_query():
    return Item.objects.filter(seller__is_active=True).select_related(
        "company__district", "company__region", "seller", "seller__profile"
    ).prefetch_related("media", "attribute_values__attribute")


@endpoint("GET")
def detail(request, pk):
    item = get_object_or_404(detail_query(), pk=pk)
    if item.status not in ("sold", "active", "reserved") and item.seller_id != request.user.pk:
        raise Http404
    return product(request, item, detail=True)


@endpoint("GET", "POST")
def saved(request, pk=None):
    if request.method == "POST":
        item_id = pk if pk is not None else integer(request.data.get("item"))
        item = get_object_or_404(Item, pk=item_id)
        save = request.data.get("save") in ("1", "True", "true")
        if save and not listings().filter(pk=item.pk).exists():
            raise Problem("Bidhaa haipatikani.")
        set_saved(request, item, save)
        return {"saved": sorted(saved_ids(request))}
    items = detail_query().filter(pk__in=saved_ids(request), status__in=("active", "sold", "reserved")).order_by("-pk")
    return page(request, items, lambda x: product(request, x))


def shop_data(request, user, first):
    shop = getattr(user, "company_profile", None)
    return {
        "id": user.pk, "name": shop.name if shop else name(user),
        "verified": bool(shop and shop.is_verified),
        "area": company_area(shop) or (first.get_general_location() if first else ""),
        "logo": image(request, shop.logo) if shop else None,
        "description": shop.description if shop else "",
    }


@endpoint("GET")
def shops(request):
    items = filtered(request)
    sellers = User.objects.filter(item__in=items).select_related(
        "company_profile__district", "company_profile__region"
    ).annotate(count=Count("item"), latest=Max("item__created_at")).order_by("-latest", "-pk")
    sellers = sellers.prefetch_related(Prefetch(
        "item_set", queryset=items.order_by("-is_pinned", "-pk")[:3], to_attr="window"
    ))

    def summary(user):
        return {**shop_data(request, user, user.window[0] if user.window else None),
                "count": user.count, "photos": [image(request, x.image) for x in user.window if x.image]}
    return page(request, sellers, summary, 16)


@endpoint("GET")
def shop(request, pk):
    seller = get_object_or_404(User.objects.select_related("company_profile", "profile"), pk=pk, is_active=True)
    first = listings().filter(seller=seller).order_by("-is_pinned", "-pk").first()
    company = getattr(seller, "company_profile", None)
    if not first and not company and request.user.pk != pk and not seller.item_set.exists():
        raise Http404
    phone = seller_contact_phone(first) if first else (company.whatsapp_number if company else "")
    result = page(request, filtered(request).filter(seller=seller).order_by("-is_pinned", "-pk"),
                  lambda x: product(request, x))
    result["shop"] = {**shop_data(request, seller, first), "phone": normalize_tz_phone(phone)}
    return result


@endpoint("GET", "POST", private=True)
def inventory(request):
    if request.method == "GET":
        items = Item.objects.filter(seller=request.user).select_related("seller", "company__district", "company__region").order_by("-pk")
        return page(request, items, lambda x: product(request, x))

    data = request.data
    company = getattr(request.user, "company_profile", None)
    phone = (company.whatsapp_number if company else None) or data.get(
        "phone", getattr(getattr(request.user, "profile", None), "phone_number", "")
    )
    if not normalize_tz_phone(phone):
        raise Problem("Weka namba sahihi ya mawasiliano.")
    with transaction.atomic():
        item = None
        if data.get("id"):
            item = get_object_or_404(Item.objects.select_for_update(), seller=request.user, pk=integer(data["id"]))
            if item.stock_quantity != integer(data.get("previous"), 0):
                raise Problem("Idadi imebadilika. Fungua bidhaa tena.", 409)
        category = get_object_or_404(Category, pk=integer(data.get("category")))
        fields = {k: data.get(k, "") for k in (
            "title", "description", "price", "stock_quantity", "condition", "general_location", "specific_location"
        )}
        fields.update(category_obj=category.pk, contact_method="phone", contact_phone=phone, contact_email=request.user.email)
        if item:
            if item.minimum_order_quantity > integer(fields["stock_quantity"]):
                raise Problem(f"Idadi ya chini ni {item.minimum_order_quantity}.")
            for key in ("sku", "compare_at_price", "shipping_weight", "shipping_dimensions"):
                fields[key] = getattr(item, key)
            if item.general_location == fields["general_location"] and item.specific_location == fields["specific_location"]:
                fields.update(location_latitude=item.location_latitude, location_longitude=item.location_longitude)
        form = ItemForm(fields, instance=item, category=category)
        form.fields["general_location"].required = True
        validate(form)
        form.instance.seller = request.user
        form.instance.company = company
        form.instance.status = "active"
        existing = item.gallery_media() if item else []
        listing = form.save()
        _save_media(request, listing, existing)
    return product(request, listing)


@endpoint("POST", private=True)
@transaction.atomic
def sell(request, pk):
    item = get_object_or_404(Item.objects.select_for_update(), seller=request.user, pk=pk)
    qty = integer(request.data.get("quantity"))
    if item.status != "active" or item.stock_quantity != integer(request.data.get("previous")) or not max(1, item.minimum_order_quantity) <= qty <= item.stock_quantity:
        raise Problem("Kagua idadi ya bidhaa zilizobaki.", 409)
    item.stock_quantity -= qty
    if not item.stock_quantity:
        item.status = "sold"
    item.save(update_fields=["stock_quantity", "status"])
    return product(request, item)
