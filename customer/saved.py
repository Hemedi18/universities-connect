"""Guest saves live in the session until the shopper signs in."""
from business.models import Item
from users.models import Profile


def saved_ids(request):
    if request.user.is_authenticated:
        return set(Item.objects.filter(watched_by__user=request.user).values_list("id", flat=True))
    return set(request.session.get("saved_ids", []))


def set_saved(request, item, saved):
    if request.user.is_authenticated:
        profile, _ = Profile.objects.get_or_create(user=request.user)
        if saved:
            profile.watchlist.add(item)
        else:
            profile.watchlist.remove(item)
    else:
        ids = saved_ids(request)
        if saved:
            ids.add(item.id)
        else:
            ids.discard(item.id)
        request.session["saved_ids"] = list(ids)


def merge_guest_saves(request, user):
    ids = request.session.pop("saved_ids", [])
    if ids:
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.watchlist.add(*Item.objects.filter(pk__in=ids))
