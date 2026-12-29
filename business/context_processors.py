from .models import Notification
from customer.cart import cart_item_count
from chat.models import Message


def notifications(request):
    ctx = {"cart_item_count": cart_item_count(request.session)}
    if request.user.is_authenticated:
        ctx["unread_notifications_count"] = Notification.objects.filter(
            recipient=request.user, is_read=False
        ).count()
        ctx["unread_messages_count"] = Message.objects.filter(
            conversation__participants=request.user, is_read=False
        ).exclude(sender=request.user).count()
    else:
        ctx["unread_notifications_count"] = 0
    return ctx
