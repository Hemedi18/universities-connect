"""Public catalogue shared by search, personal sellers and company shops."""
from django.db.models import F, Q

from business.models import Item


def listings():
    return Item.objects.filter(
        status="active", seller__is_active=True, price__gt=0,
        stock_quantity__gt=0, stock_quantity__gte=F("minimum_order_quantity"),
    ).select_related("seller", "company", "category_obj")


def location_query(area):
    return (
        Q(general_location__icontains=area) | Q(specific_location__icontains=area)
        | Q(campus_location__icontains=area) | Q(company__region__name__icontains=area)
        | Q(company__district__name__icontains=area) | Q(company__address__icontains=area)
    )


def search_query(term):
    return (
        Q(title__icontains=term) | Q(description__icontains=term)
        | Q(company__name__icontains=term) | Q(category_obj__name__icontains=term)
        | Q(seller__username__icontains=term) | Q(seller__first_name__icontains=term)
        | Q(seller__last_name__icontains=term) | location_query(term)
    )
