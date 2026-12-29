from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.utils.translation import gettext as _
from django.http import JsonResponse

from .models import Company, Review, Report, District
from .forms import CompanyForm, ReviewForm, ReportForm
from business.models import Item
from customer.shops import storefront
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
    company = get_object_or_404(
        Company.objects.select_related("user", "district", "region"), pk=company_id, user__is_active=True
    )
    return storefront(request, company.user, company)


@login_required
@require_POST
def toggle_follow_company(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    if request.user == company.user:
        return redirect("company:profile", company_id=company_id)
    if company.followers.filter(pk=request.user.pk).exists():
        company.followers.remove(request.user)
    else:
        company.followers.add(request.user)
    return redirect("company:profile", company_id=company_id)


@login_required
@require_POST
def add_review(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    if request.user != company.user:
        form = ReviewForm(request.POST)
        if not form.is_valid():
            return render(request, "company/edit_review.html", {"form": form, "company": company})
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
@require_POST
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
            messages.success(request, _("Report sent."))
            return redirect("company:profile", company_id=company_id)
    else:
        form = ReportForm()
    return render(request, "company/report.html", {"form": form, "company": company})


def load_districts(request):
    region_id = request.GET.get("region", "")
    if not region_id.isdecimal() or len(region_id) > 18:
        return JsonResponse([], safe=False)
    districts = District.objects.filter(region_id=region_id).order_by("name")
    return JsonResponse(list(districts.values("id", "name")), safe=False)
