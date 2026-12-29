from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.views.decorators.http import require_POST
from .forms import ItemForm, MAX_ITEM_MEDIA, save_item_media_files, validate_uploaded_media
from .models import Item, ItemMedia, Category, Notification, SellerMeetupLocation
from .dashboard import seller_overview
from .analytics import get_user_analytics
from django.http import JsonResponse
from django.utils.translation import gettext as _

# Create your views here.


def home_redirect(request):
    return redirect("customer:home")


def item_detail_redirect(request, item_id):
    return redirect("customer:item_detail", item_id=item_id)


def about_redirect(request):
    return redirect("customer:about")


def contact_redirect(request):
    return redirect("customer:contact")


def documentation_redirect(request):
    return redirect("customer:documentation")


def view_cart_redirect(request):
    return redirect("customer:view_cart")


def add_to_cart_redirect(request, item_id):
    return redirect("customer:add_to_cart", item_id=item_id)


def remove_from_cart_redirect(request, item_id):
    return redirect("customer:remove_from_cart", item_id=item_id)


def view_company_profile_redirect(request, company_id):
    return redirect("company:profile", company_id=company_id)


def save_item_media_urls(item, urls, start_order=0):
    """Download and create ItemMedia rows from external image or video URLs."""
    import os
    import urllib.request
    from urllib.parse import urlparse
    from django.core.files.base import ContentFile
    from .forms import resize_uploaded_image

    added = 0
    order = start_order
    headers = {"User-Agent": "Mozilla/5.0 (compatible; U-ConnectBot/1.0; +https://uconnect.edusphere.co.tz)"}

    for url in urls:
        url = (url or "").strip()
        if not url or not (url.startswith("http://") or url.startswith("https://")):
            continue
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                content_type = (resp.headers.get_content_type() or "").lower()
                content = resp.read(25 * 1024 * 1024 + 10)
                if len(content) > 25 * 1024 * 1024:
                    continue

                parsed = urlparse(url)
                ext = os.path.splitext(parsed.path)[1].lower()
                if not ext:
                    if "video" in content_type:
                        ext = ".mp4"
                    elif "png" in content_type:
                        ext = ".png"
                    elif "webp" in content_type:
                        ext = ".webp"
                    else:
                        ext = ".jpg"

                filename = f"url_media_{item.id}_{order}{ext}"
                cfile = ContentFile(content, name=filename)

                if "video" in content_type or ext in (".mp4", ".webm", ".mov", ".m4v"):
                    mtype = ItemMedia.MEDIA_VIDEO
                else:
                    mtype = ItemMedia.MEDIA_IMAGE
                    try:
                        resize_uploaded_image(cfile)
                    except Exception:
                        pass

                ItemMedia.objects.create(
                    item=item,
                    file=cfile,
                    media_type=mtype,
                    sort_order=order,
                )
                order += 1
                added += 1
        except Exception:
            continue

    if added:
        item.sync_legacy_media_fields()
    return added


def _save_media(request, item, existing):
    """Keep legacy cover photos when moving an older listing to the gallery."""
    remove = set(request.POST.getlist("remove_media_ids"))
    uploads = request.FILES.getlist("media_files")
    urls = [url.strip() for url in request.POST.getlist("media_urls") if url.strip()]
    retained = []
    for index, media in enumerate(existing):
        key = str(media.id) if media.id else f"legacy-{index}"
        if key in remove:
            if media.id:
                media.delete()
        else:
            retained.append(media)

    if len(retained) + len(uploads) + len(urls) > MAX_ITEM_MEDIA:
        raise ValidationError(_("You can add up to six files."))
    for upload in uploads:
        validate_uploaded_media(upload)
    for position, media in enumerate(retained):
        if not media.id:
            ItemMedia.objects.create(
                item=item, file=media.file.name, media_type=media.media_type, sort_order=position
            )
        elif media.sort_order != position:
            media.sort_order = position
            media.save(update_fields=["sort_order"])

    if uploads:
        save_item_media_files(item, uploads, start_order=len(retained))
    if urls:
        added = save_item_media_urls(item, urls, start_order=len(retained) + len(uploads))
        if added != len(urls):
            raise ValidationError(_("Could not import the media link. Check the URL and try again."))
    if not uploads and not urls:
        item.sync_legacy_media_fields()
    if not item.image:
        raise ValidationError(_("Add at least one product photo."))


def _remember_meetup(form, user):
    item = form.instance
    default = form.cleaned_data["set_as_default_location"]
    if not (default or form.cleaned_data["remember_location"]):
        return
    if not (item.general_location or item.specific_location):
        return
    location, _created = SellerMeetupLocation.objects.get_or_create(
        user=user, general_location=item.general_location.strip(),
        specific_location=item.specific_location.strip(),
    )
    location.latitude = item.location_latitude
    location.longitude = item.location_longitude
    if default:
        location.is_default = True
    location.save()


def _listing_form(request, category=None, item=None):
    profile = getattr(request.user, "profile", None)
    phone = (getattr(profile, "phone_number", None) or "").strip()
    email = (request.user.email or "").strip()
    locations = list(SellerMeetupLocation.objects.filter(user=request.user))
    default = next((loc for loc in locations if loc.is_default), None)
    existing = item.gallery_media() if item else []
    initial = {}
    if item is None:
        initial = {"contact_phone": phone, "contact_email": email, "contact_method": "phone"}
        if default:
            initial.update(
                general_location=default.general_location,
                specific_location=default.specific_location,
                location_latitude=default.latitude,
                location_longitude=default.longitude,
                remember_location=True,
                set_as_default_location=True,
            )

    form = ItemForm(
        request.POST if request.method == "POST" else None, request.FILES,
        category=category, instance=item, initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        if item is None:
            form.instance.seller = request.user
            form.instance.company = getattr(request.user, "company_profile", None)
            form.instance.contact_phone = form.instance.contact_phone or phone
        try:
            with transaction.atomic():
                product = form.save()
                _save_media(request, product, existing)
                _remember_meetup(form, request.user)
        except ValidationError as exc:
            form.add_error(None, exc)
            if item:
                item.refresh_from_db()
                existing = item.gallery_media()
        else:
            if item:
                messages.success(request, _("Item updated."))
                return redirect("business:manage_items")
            messages.success(request, _("Item posted successfully."))
            if product.company_id:
                return redirect("company:dashboard")
            return redirect("business:personal_dashboard")

    return render(request, "business/post_item.html", {
        "form": form, "category": category, "item": item,
        "existing_media": existing, "max_media": MAX_ITEM_MEDIA,
        "registered_phone": phone, "registered_email": email,
        "saved_locations": locations, "default_location": default,
    })


@login_required
def post_item(request):
    if not getattr(getattr(request.user, "profile", None), "phone_number", "").strip():
        messages.warning(request, _("Add your phone number before selling."))
        return redirect("users:edit_profile")
    category_id = request.GET.get("category")
    category = get_object_or_404(Category, id=category_id) if category_id else None
    categories = Category.objects.filter(parent=category).order_by("name")
    if not category or categories.exists():
        return render(request, "business/select_category.html", {
            "categories": categories, "parent_category": category,
        })
    return _listing_form(request, category=category)


@login_required
def manage_items(request):
    items = Item.objects.filter(seller=request.user).order_by("-created_at", "-pk")
    term = request.GET.get("term", "").strip()
    status = request.GET.get("status", "")
    if term:
        items = items.filter(Q(title__icontains=term) | Q(sku__icontains=term))
    if status == "low":
        items = items.filter(stock_quantity__lt=3, status="active")
    elif status in ("active", "sold"):
        items = items.filter(status=status)
    return render(request, "business/manage_items.html", {
        "items": Paginator(items, 16).get_page(request.GET.get("page")),
        "term": term,
        "status": status,
    })


@login_required
def edit_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    if item.seller != request.user:
        return redirect("customer:home")

    return _listing_form(request, item=item)


@login_required
@require_POST
def set_default_location(request, location_id):
    loc = get_object_or_404(SellerMeetupLocation, id=location_id, user=request.user)
    SellerMeetupLocation.objects.filter(user=request.user).exclude(id=loc.id).update(is_default=False)
    loc.is_default = True
    loc.save(update_fields=["is_default"])
    return JsonResponse({
        "success": True,
        "message": "Location set as default.",
        "location": {
            "id": loc.id,
            "general_location": loc.general_location,
            "specific_location": loc.specific_location,
            "latitude": loc.latitude,
            "longitude": loc.longitude,
            "is_default": True,
        },
    })


@login_required
@require_POST
def delete_saved_location(request, location_id):
    loc = get_object_or_404(SellerMeetupLocation, id=location_id, user=request.user)
    loc.delete()
    return JsonResponse({"success": True, "message": "Saved location removed."})


@login_required
@require_POST
def delete_item_media(request, media_id):
    media = get_object_or_404(ItemMedia, pk=media_id)
    item = media.item
    if item.seller_id != request.user.id:
        return redirect("customer:home")
    media.delete()
    for i, row in enumerate(item.media.order_by("sort_order", "id")):
        if row.sort_order != i:
            row.sort_order = i
            row.save(update_fields=["sort_order"])
    item.sync_legacy_media_fields()
    messages.info(request, "Media removed.")
    return redirect("business:edit_item", item_id=item.id)


@login_required
@require_POST
def delete_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    if item.seller == request.user:
        item.delete()
    return redirect("business:manage_items")


@login_required
def personal_dashboard(request):
    return seller_overview(request)


@login_required
def seller_reports(request):
    # Reading file sizes and detailed category metrics is expensive on large stores.
    return render(request, "business/reports.html", get_user_analytics(request.user))


@login_required
@require_POST
def upgrade_storage_plan(request):
    """
    Handle upgrade storage tier request.
    Prepared cleanly for billing/payment gateway integration (M-Pesa, Tigo Pesa, TanCoin).
    """
    plan = request.POST.get("plan_code") or request.POST.get("plan") or "pro"
    PLAN_QUOTAS = {
        "free": 100,
        "pro": 1000,
        "business": 5000,
    }
    if plan not in PLAN_QUOTAS:
        messages.error(request, "Invalid storage plan selected.")
        return redirect("business:personal_dashboard")

    profile = getattr(request.user, "profile", None)
    if profile:
        profile.storage_plan = plan
        profile.storage_quota_mb = PLAN_QUOTAS[plan]
        profile.save(update_fields=["storage_plan", "storage_quota_mb"])
        messages.success(
            request,
            f"Storage plan updated to {profile.get_storage_plan_display()} ({profile.storage_quota_mb} MB)!",
        )
    else:
        messages.error(request, "User profile not found.")
    return redirect("business:personal_dashboard")


@login_required
def notifications_view(request):
    notifications = request.user.notifications.all()
    return render(
        request, "business/notifications.html", {"notifications": notifications}
    )


@login_required
def mark_notification_read(request, notification_id):
    notification = get_object_or_404(
        Notification, id=notification_id, recipient=request.user
    )
    notification.is_read = True
    notification.save()
    if notification.link:
        return redirect(notification.link)
    return redirect("business:user_notifications")


@login_required
def mark_all_notifications_read(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect("business:user_notifications")


@login_required
@require_POST
def toggle_pin_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id, company__user=request.user)
    item.is_pinned = not item.is_pinned
    item.save(update_fields=["is_pinned"])
    return redirect("business:manage_items")
