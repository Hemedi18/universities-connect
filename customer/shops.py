"""Store discovery and a shared public page for an individual or a company."""
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from business.contacts import build_tel_url, normalize_tz_phone, seller_contact_phone
from business.models import Category
from company.forms import ReviewForm
from .market import listings, location_query, search_query
from .saved import saved_ids


def shops(request):
    term = request.GET.get("q", "").strip()[:100]
    area = request.GET.get("area", "").strip()[:100]
    products = listings()
    if area:
        products = products.filter(location_query(area))
    if term:
        products = products.filter(search_query(term))
    sellers = User.objects.filter(item__in=products).select_related(
        "company_profile", "company_profile__district", "company_profile__region", "profile"
    ).annotate(product_count=Count("item"), latest=Max("item__created_at")).order_by("-latest", "-pk")
    # Limit each preview at the database, including stores with large inventories.
    sellers = sellers.prefetch_related(Prefetch(
        "item_set", queryset=products.order_by("-is_pinned", "-created_at", "-pk")[:3],
        to_attr="preview",
    ))
    return render(request, "customer/shops.html", {
        "page": Paginator(sellers, 12).get_page(request.GET.get("page")),
        "term": term, "area": area,
    })


def personal_shop(request, seller_id):
    seller = get_object_or_404(User.objects.select_related("company_profile", "profile"),
                               pk=seller_id, is_active=True)
    company = getattr(seller, "company_profile", None)
    if company:
        return redirect("company:profile", company_id=company.pk)
    return storefront(request, seller)


def storefront(request, seller, company=None):
    products = listings().filter(seller=seller, company=company)
    first = products.order_by("-is_pinned", "-created_at", "-pk").first()
    if not company and not first and seller != request.user and not seller.item_set.exists():
        raise Http404
    phone = company.whatsapp_number if company else (seller_contact_phone(first) if first else "")
    digits = normalize_tz_phone(phone)
    context = {
        "company": company, "seller": seller, "first": first,
        "chat_url": reverse("chat:start_chat", args=[seller.pk]),
        "tel_url": build_tel_url(phone), "contact_phone": phone,
        "whatsapp_url": f"https://wa.me/{digits}" if digits else "",
        "saved_ids": saved_ids(request),
        "company_categories": Category.objects.filter(items__in=products).distinct().order_by("name"),
    }
    term = request.GET.get("q", "").strip()[:100]
    category = request.GET.get("category", "")
    if term:
        products = products.filter(search_query(term))
    if category.isdecimal() and len(category) <= 18:
        products = products.filter(category_obj_id=category)
    else:
        category = ""
    products = products.order_by("-is_pinned", "-created_at", "-pk")
    context.update(items=Paginator(products, 12).get_page(request.GET.get("page")),
                   shop_category=category, term=term)
    if company:
        reviews = company.reviews.select_related("user")
        sort = request.GET.get("review_sort", "newest")
        ordering = {"oldest": "created_at", "highest": "-rating", "lowest": "rating"}
        now = timezone.localtime().time()
        start, end = company.opening_time, company.closing_time
        if start and end:
            context["is_open"] = start <= now < end if start <= end else now >= start or now < end
        context.update(
            is_following=request.user.is_authenticated and company.followers.filter(pk=request.user.pk).exists(),
            reviews=Paginator(reviews.order_by(ordering.get(sort, "-created_at"), "-pk"), 10).get_page(request.GET.get("reviews")),
            review_sort=sort, avg_rating=reviews.aggregate(value=Avg("rating"))["value"],
            review_form=ReviewForm(),
        )
    return render(request, "company/profile.html", context)
