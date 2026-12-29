from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.urls import reverse
from django.core.cache import cache
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.utils.translation import gettext as _
import json

from business.contacts import build_chat_inquiry_text
from customer.market import listings

from .models import Conversation, ItemDeal, Message
from .forms import MessageForm
from . import deals as deal_svc


def _item_payload(message):
    if not message.item_id:
        return None
    item = message.item
    return {
        "id": item.id,
        "title": item.title,
        "price": f"{item.price:.0f}",
        "url": reverse("customer:item_detail", args=[item.id]),
        "image": item.image.url if item.image else "",
        "status": item.status,
        "stock": item.stock_quantity,
    }


def _active_deals_for_viewer(conversation, viewer):
    qs = list(
        ItemDeal.objects.filter(conversation=conversation)
        .select_related("item", "rating")
        .order_by("-updated_at")[:8]
    )
    # Prefer pending, then sold, for header icon
    qs.sort(
        key=lambda d: (
            0 if d.status == ItemDeal.PENDING else 1 if d.status == ItemDeal.SOLD else 2,
            -d.updated_at.timestamp() if d.updated_at else 0,
        )
    )
    return [deal_svc.deal_payload(d, viewer) for d in qs]


def get_user_conversations(user):
    conversations = (
        Conversation.objects.filter(participants=user, messages__isnull=False)
        .annotate(unread=Count("messages", filter=Q(messages__is_read=False) & ~Q(messages__sender=user)))
        .prefetch_related(
            Prefetch("participants", queryset=User.objects.exclude(pk=user.pk).select_related("profile", "company_profile"), to_attr="others"),
            Prefetch("messages", queryset=Message.objects.select_related("item").order_by("-timestamp", "-pk")[:1], to_attr="latest"),
        ).order_by("-updated_at")
    )
    chats = []
    seen_users = set()

    for conv in conversations:
        other_user = next(iter(conv.others), None)
        if other_user:
            if other_user.id in seen_users:
                continue
            seen_users.add(other_user.id)

            chats.append(
                {
                    "conversation": conv,
                    "other_user": other_user,
                    "last_message": conv.latest[0],
                    "unread_count": conv.unread,
                }
            )
    return chats


@login_required
def inbox(request):
    chats = get_user_conversations(request.user)
    user_agent = request.META.get("HTTP_USER_AGENT", "").lower()
    is_mobile = any(m in user_agent for m in ["mobile", "android", "iphone", "ipad"])
    force_list = request.GET.get("list") == "1"

    if not is_mobile and not force_list and chats:
        return redirect("chat:chat_room", conversation_id=chats[0]["conversation"].id)

    return render(request, "chat/inbox.html", {"chats": chats})


@login_required
def chat_room(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    if request.user not in conversation.participants.all():
        return redirect("chat:inbox")

    unread_messages = conversation.messages.filter(is_read=False).exclude(
        sender=request.user
    )
    unread_messages.update(is_read=True)

    other_user = conversation.participants.exclude(id=request.user.id).first()
    if not other_user:

        class DeletedUser:
            username = "Deleted User"
            first_name = "Deleted User"
            id = None
            profile = None

            def get_full_name(self):
                return self.username

            def __str__(self):
                return self.username

        other_user = DeletedUser()

    cache.set(f"user_online_{request.user.id}", True, 15)
    partner_online = (
        bool(cache.get(f"user_online_{other_user.id}"))
        if getattr(other_user, "id", None)
        else False
    )

    # An inquiry remains a private draft until the buyer actually sends it.
    source = request.POST if request.method == "POST" else request.GET
    item_id = source.get("item", "")
    draft_item = None
    if item_id.isdecimal() and len(item_id) <= 18 and other_user.id:
        draft_item = listings().filter(pk=item_id, seller_id=other_user.id).first()
    if request.method == "POST":
        form = MessageForm(request.POST, request.FILES)
        if item_id and not draft_item:
            form.add_error(None, _("Item unavailable"))
        if form.is_valid():
            message = form.save(commit=False)
            message.conversation = conversation
            message.sender = request.user
            message.item = draft_item
            with transaction.atomic():
                message.save()
                conversation.save()
                if draft_item:
                    deal_svc.ensure_item_deal(
                        conversation=conversation, item=draft_item,
                        buyer=request.user, seller=other_user,
                    )

            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse(
                    {
                        "status": "success",
                        "message": {
                            "id": message.id,
                            "content": message.content,
                            "image_url": message.image.url if message.image else None,
                            "timestamp": message.timestamp.strftime("%H:%M"),
                            "sender_id": request.user.id,
                            "item": _item_payload(message),
                        },
                    }
                )
            return redirect("chat:chat_room", conversation_id=conversation.id)
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse(
                {"status": "error", "errors": form.errors},
                status=400,
            )
    else:
        form = MessageForm(initial={"content": build_chat_inquiry_text(draft_item)} if draft_item else {})

    deal_list = _active_deals_for_viewer(conversation, request.user)
    rating_deal = next((d for d in deal_list if d.get("rating_requested")), None)
    all_chats = get_user_conversations(request.user)

    return render(
        request,
        "chat/chat_room.html",
        {
            "conversation": conversation,
            "draft_item": draft_item,
            "chat_messages": conversation.messages.select_related("item").all(),
            "form": form,
            "other_user": other_user,
            "partner_online": partner_online,
            "deals": deal_list,
            "rating_deal": rating_deal,
            "chats": all_chats,
        },
    )


@login_required
def start_chat(request, user_id):
    target_user = get_object_or_404(User, id=user_id, is_active=True)
    item_id = request.GET.get("item", "")
    if item_id and (not item_id.isdecimal() or len(item_id) > 18
                    or not listings().filter(pk=item_id, seller=target_user).exists()):
        return redirect("customer:home")
    if target_user.id == request.user.id:
        return redirect("chat:inbox")

    conversation = (
        Conversation.objects.filter(participants=request.user)
        .filter(participants=target_user)
        .first()
    )
    if not conversation:
        conversation = Conversation.objects.create()
        conversation.participants.add(request.user, target_user)

    url = reverse("chat:chat_room", args=[conversation.id])
    return redirect(f"{url}?item={int(item_id)}" if item_id else url)


@login_required
def get_messages(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    if request.user not in conversation.participants.all():
        return JsonResponse({"error": "Unauthorized"}, status=403)

    cache.set(f"user_online_{request.user.id}", True, 10)

    last_id = request.GET.get("last_id") or request.GET.get("after")
    messages = conversation.messages.select_related("item").all()

    if last_id:
        messages = messages.filter(id__gt=last_id)

    unread = messages.exclude(sender=request.user).filter(is_read=False)
    unread.update(is_read=True)

    other_user = conversation.participants.exclude(id=request.user.id).first()
    other_online = cache.get(f"user_online_{other_user.id}") if other_user else False

    data = []
    for msg in messages:
        status = "sent"
        if msg.is_read:
            status = "read"
        elif other_online:
            status = "delivered"

        data.append(
            {
                "id": msg.id,
                "sender_id": msg.sender_id,
                "content": msg.content,
                "image_url": msg.image.url if msg.image else None,
                "timestamp": msg.timestamp.strftime("%H:%M"),
                "is_sent": msg.sender_id == request.user.id,
                "status": status,
                "item": _item_payload(msg),
            }
        )

    status_updates = []
    recent_sent = conversation.messages.filter(sender=request.user).order_by("-id")[:30]
    for msg in recent_sent:
        s = "sent"
        if msg.is_read:
            s = "read"
        elif other_online:
            s = "delivered"
        status_updates.append({"id": msg.id, "status": s})

    partner_info = {}
    if other_user:
        partner_info["name"] = other_user.username
        partner_info["is_online"] = other_online
        try:
            pic = getattr(other_user, "profile", None) and other_user.profile.profile_picture
            if pic and "default_profile.jpg" not in pic.name:
                partner_info["avatar"] = pic.url
        except Exception:
            pass

    deals = _active_deals_for_viewer(conversation, request.user)
    rating_deal = next((d for d in deals if d.get("rating_requested")), None)

    return JsonResponse(
        {
            "messages": data,
            "statuses": status_updates,
            "partner": partner_info,
            "deals": deals,
            "rating_deal": rating_deal,
        }
    )


@login_required
@require_POST
def deal_mark_sold(request, deal_id):
    deal = get_object_or_404(
        ItemDeal.objects.select_related("item", "buyer", "seller"), pk=deal_id
    )
    if request.user.id != deal.seller_id:
        return JsonResponse({"error": "Seller only"}, status=403)
    try:
        body = json.loads(request.body.decode() or "{}")
    except json.JSONDecodeError:
        body = {}
    qty = body.get("quantity", request.POST.get("quantity", 1))
    try:
        deal = deal_svc.mark_deal_sold(deal, qty)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"ok": True, "deal": deal_svc.deal_payload(deal, request.user)})


@login_required
@require_POST
def deal_mark_not_sold(request, deal_id):
    deal = get_object_or_404(ItemDeal, pk=deal_id)
    if request.user.id != deal.seller_id:
        return JsonResponse({"error": "Seller only"}, status=403)
    deal = deal_svc.mark_deal_not_sold(deal)
    return JsonResponse({"ok": True, "deal": deal_svc.deal_payload(deal, request.user)})


@login_required
@require_POST
def deal_update_stock(request, deal_id):
    deal = get_object_or_404(ItemDeal.objects.select_related("item"), pk=deal_id)
    if request.user.id != deal.seller_id:
        return JsonResponse({"error": "Seller only"}, status=403)
    try:
        body = json.loads(request.body.decode() or "{}")
    except json.JSONDecodeError:
        body = {}
    stock = body.get("stock_quantity")
    if stock is None:
        stock = request.POST.get("stock_quantity")
    try:
        item = deal_svc.update_item_stock_after_sale(deal, stock)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    deal.refresh_from_db()
    payload = deal_svc.deal_payload(deal, request.user)
    payload["stock_quantity"] = item.stock_quantity
    return JsonResponse({"ok": True, "deal": payload})


@login_required
@require_POST
def deal_submit_rating(request, deal_id):
    deal = get_object_or_404(
        ItemDeal.objects.select_related("item", "buyer", "seller"), pk=deal_id
    )
    try:
        body = json.loads(request.body.decode() or "{}")
    except json.JSONDecodeError:
        body = {}
    rating = body.get("rating") or request.POST.get("rating")
    comment = body.get("comment") or request.POST.get("comment") or ""
    try:
        deal_svc.submit_deal_rating(deal, request.user, rating, comment)
    except (PermissionError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    deal.refresh_from_db()
    return JsonResponse({"ok": True, "deal": deal_svc.deal_payload(deal, request.user)})


@login_required
def update_typing_status(request, conversation_id):
    if request.method == "POST":
        key = f"typing_conversation_{conversation_id}_user_{request.user.id}"
        cache.set(key, True, 3)
        return JsonResponse({"status": "success"})
    return JsonResponse({"status": "error"}, status=400)


@login_required
def check_typing_status(request, conversation_id):
    other_user_id = request.GET.get("other_user_id")

    if other_user_id:
        key = f"typing_conversation_{conversation_id}_user_{other_user_id}"
        is_typing = cache.get(key)
        return JsonResponse({"is_typing": bool(is_typing)})

    return JsonResponse({"is_typing": False})


def get_total_unread(request):
    if not request.user.is_authenticated:
        return JsonResponse({"count": 0})
    count = (
        Message.objects.filter(
            conversation__participants=request.user, is_read=False
        )
        .exclude(sender=request.user)
        .count()
    )
    return JsonResponse({"count": count})
