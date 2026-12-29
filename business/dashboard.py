from django import forms
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

from customer.models import Order
from .models import Comment, Item


class ListingDates(forms.Form):
    start_date = forms.DateField(required=False, widget=forms.DateInput(
        format="%Y-%m-%d", attrs={"type": "date"}
    ))
    end_date = forms.DateField(required=False, widget=forms.DateInput(
        format="%Y-%m-%d", attrs={"type": "date"}
    ))

    def clean(self):
        values = super().clean()
        start, end = values.get("start_date"), values.get("end_date")
        if start and end and end < start:
            raise forms.ValidationError(_("End date must follow start date."))
        return values


def seller_overview(request, company=None):
    """Both seller types see the same controls. Dates filter the listing metrics."""
    products = Item.objects.filter(seller=request.user)
    context = {"company": company}
    if company:
        products = products.filter(company=company)
        dates = ListingDates(request.GET)
        if dates.is_valid():
            if dates.cleaned_data["start_date"]:
                products = products.filter(created_at__date__gte=dates.cleaned_data["start_date"])
            if dates.cleaned_data["end_date"]:
                products = products.filter(created_at__date__lte=dates.cleaned_data["end_date"])
        context.update(
            dates=dates,
            rating=company.reviews.aggregate(Avg("rating"))["rating__avg"],
            reviews=company.reviews.select_related("user")[:5],
            review_count=company.reviews.count(),
        )

    orders = Order.objects.filter(items__seller=request.user).exclude(
        status__in=[Order.STATUS_COMPLETED, Order.STATUS_CANCELLED]
    ).distinct()
    context.update(
        totals=products.aggregate(
            count=Count("pk"), views=Sum("views", default=0),
            active=Count("pk", filter=Q(status="active")),
            sold=Count("pk", filter=Q(status="sold")),
        ),
        low_stock=products.filter(status="active", stock_quantity__lt=3).order_by("stock_quantity")[:4],
        top=products.order_by("-views", "-created_at")[:5],
        categories=products.values("category_obj__name").annotate(
            views=Sum("views")
        ).order_by("-views"),
        comments=Comment.objects.filter(item__in=products).select_related("item", "user").order_by("-created_at")[:20],
        open_count=orders.count(),
        open_orders=orders.order_by("-created_at")[:4],
    )
    return render(request, "business/dashboard.html", context)
