from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Avg
from django.utils import timezone
from django.core.paginator import Paginator
from django.http import JsonResponse

from .models import Company, Review, Report, District
from .forms import CompanyForm, ReviewForm, ReportForm
from business.models import Item, Category
from business.dashboard import seller_overview

# Create your views here.


@login_required
def register_company(request):
    if hasattr(request.user, "company_profile"):
        return redirect("company:dashboard")

    if request.method == "POST":
        form = CompanyForm(request.POST, request.FILES)
        if form.is_valid():
            company = form.save(commit=False)
            company.user = request.user
            company.save()
            return redirect("company:dashboard")
    else:
        form = CompanyForm()

    return render(request, "company/register.html", {"form": form})


@login_required
def company_dashboard(request):
    company = getattr(request.user, "company_profile", None)
    if not company:
        return redirect("company:register")
    return seller_overview(request, company=company)


@login_required
def edit_company_profile(request):
    if not hasattr(request.user, "company_profile"):
        return redirect("company:register")

    company = request.user.company_profile

    if request.method == "POST":
        form = CompanyForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            company = form.save()
            phone = (company.whatsapp_number or "").strip()
            if phone:
                Item.objects.filter(company=company).update(contact_phone=phone)
            messages.success(request, "Company profile updated. Contact synced to listings.")
            return redirect("company:dashboard")
    else:
        form = CompanyForm(instance=company)

    return render(request, "company/edit_profile.html", {"form": form})


def view_company_profile(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    items_qs = Item.objects.filter(company=company, status="active").order_by(
        "-created_at"
    )

    query = request.GET.get("q")
    if query:
        items_qs = items_qs.filter(
            Q(title__icontains=query) | Q(description__icontains=query)
        )

    # Category Filter
    cat_filter = request.GET.get("category")
    if cat_filter:
        items_qs = items_qs.filter(category_obj__id=cat_filter)

    # Separate Pinned Items (Featured) from Main Grid
    pinned_items = items_qs.filter(is_pinned=True)
    items = items_qs.exclude(is_pinned=True)

    # Get categories for filter chips (only categories that have items)
    company_categories = Category.objects.filter(
        items__company=company, items__status="active"
    ).distinct()

    paginator = Paginator(items, 12)  # Show 12 items per page
    page_number = request.GET.get("page")
    items = paginator.get_page(page_number)

    is_following = False
    if request.user.is_authenticated:
        is_following = request.user in company.followers.all()

    # Review Sorting
    review_sort = request.GET.get("review_sort", "newest")
    reviews = company.reviews.all()

    if review_sort == "oldest":
        reviews = reviews.order_by("created_at")
    elif review_sort == "highest":
        reviews = reviews.order_by("-rating")
    elif review_sort == "lowest":
        reviews = reviews.order_by("rating")
    else:  # newest
        reviews = reviews.order_by("-created_at")

    avg_rating = reviews.aggregate(Avg("rating"))["rating__avg"]
    review_form = ReviewForm()
    report_form = ReportForm()

    # Business Hours Logic
    is_open = False
    now = timezone.localtime().time()
    if company.opening_time and company.closing_time:
        if company.opening_time <= now <= company.closing_time:
            is_open = True

    return render(
        request,
        "company/profile.html",
        {
            "company": company,
            "items": items,
            "pinned_items": pinned_items,
            "is_following": is_following,
            "reviews": reviews,
            "avg_rating": avg_rating,
            "review_form": review_form,
            "report_form": report_form,
            "review_sort": review_sort,
            "company_categories": company_categories,
            "current_category": cat_filter,
            "is_open": is_open,
        },
    )


@login_required
def toggle_follow_company(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    if request.user in company.followers.all():
        company.followers.remove(request.user)
    else:
        company.followers.add(request.user)
    return redirect("company:profile", company_id=company_id)


@login_required
def add_review(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    if request.method == "POST":
        form = ReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.company = company
            review.user = request.user
            review.save()
    return redirect("company:profile", company_id=company_id)


@login_required
def edit_review(request, review_id):
    review = get_object_or_404(Review, pk=review_id)
    if review.user != request.user:
        return redirect("company:profile", company_id=review.company.id)

    if request.method == "POST":
        form = ReviewForm(request.POST, instance=review)
        if form.is_valid():
            form.save()
            return redirect("company:profile", company_id=review.company.id)
    else:
        form = ReviewForm(instance=review)

    return render(
        request, "company/edit_review.html", {"form": form, "company": review.company}
    )


@login_required
def delete_review(request, review_id):
    review = get_object_or_404(Review, pk=review_id)
    company_id = review.company.id
    if review.user == request.user:
        review.delete()
    return redirect("company:profile", company_id=company_id)


@login_required
def report_company(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    if request.method == "POST":
        form = ReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.company = company
            report.user = request.user
            report.save()
            return redirect("company:profile", company_id=company_id)
    else:
        form = ReportForm()
    return render(request, "company/report.html", {"form": form, "company": company})


def load_districts(request):
    region_id = request.GET.get("region")
    districts = District.objects.filter(region_id=region_id).order_by("name")
    return JsonResponse(list(districts.values("id", "name")), safe=False)
