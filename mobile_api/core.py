"""JSON responses and Django session authentication for the native client."""
import json
from functools import wraps

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.cache import patch_cache_control
from django.views.decorators.debug import sensitive_post_parameters

from business.contacts import normalize_tz_phone
from customer.saved import merge_guest_saves, saved_ids
from customer.services import CheckoutError
from users.forms import CustomUserCreationForm
from users.models import EmailOTP, Profile
from users.utils_otp import send_otp_email


class Problem(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def endpoint(*methods, private=False):
    """Accept standard Django forms, multipart images or flat JSON objects."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            try:
                if request.method not in methods:
                    raise Problem("Njia hii hairuhusiwi.", 405)
                if private and not request.user.is_authenticated:
                    raise Problem("Ingia kwanza.", 401)
                if request.method == "POST" and request.content_type == "application/json":
                    try:
                        data = json.loads(request.body)
                    except (ValueError, UnicodeDecodeError):
                        raise Problem("Taarifa hazijasomeka.")
                    if not isinstance(data, dict) or any(isinstance(v, (list, dict)) for v in data.values()):
                        raise Problem("Taarifa hazijasomeka.")
                    request.data = {k: str(v) if v is not None else "" for k, v in data.items()}
                else:
                    request.data = request.POST
                response = JsonResponse(view(request, *args, **kwargs))
            except Problem as error:
                response = JsonResponse({"error": str(error)}, status=error.status)
            except Http404:
                response = JsonResponse({"error": "Haipatikani."}, status=404)
            except (ValidationError, CheckoutError) as error:
                message = error.messages[0] if isinstance(error, ValidationError) else str(error)
                response = JsonResponse({"error": message}, status=400)
            if response.status_code == 405:
                response["Allow"] = ", ".join(methods)
            patch_cache_control(response, private=True, no_store=True)
            return response
        return wrapped
    return decorator


def integer(raw, minimum=1):
    text = str(raw)
    if not text.isdecimal() or len(text) > 18 or int(text) < minimum:
        raise Problem("Weka namba sahihi.")
    return int(text)


def validate(form):
    if not form.is_valid():
        field = next(iter(form.errors))
        label = form.fields[field].label or field if field in form.fields else ""
        raise Problem(f"{label} {form.errors[field][0]}".strip())
    return form.cleaned_data


def page(request, query, render, size=24):
    number = integer(request.GET.get("page", "1"))
    if number > 100000:
        raise Problem("Ukurasa haupatikani.")
    start = (number - 1) * size
    records = list(query[start:start + size + 1])
    return {"results": [render(x) for x in records[:size]],
            "next": number + 1 if len(records) > size else None}


def name(user):
    return user.get_full_name() or user.username


def account(request):
    user = request.user
    me = None
    if user.is_authenticated:
        company = getattr(user, "company_profile", None)
        me = {"id": user.pk, "name": name(user), "username": user.username,
              "phone": getattr(getattr(user, "profile", None), "phone_number", ""),
              "shop": company.name if company else name(user),
              "business_phone": (company.whatsapp_number or "") if company else ""}
    return {"user": me, "csrf": get_token(request), "saved": sorted(saved_ids(request))}


@endpoint("GET")
def session(request):
    return account(request)


def send_code(request, user):
    if not cache.add(f"mobile-otp-{user.pk}", True, timeout=60):
        raise Problem("Subiri dakika moja kabla ya kuomba namba nyingine.", 429)
    request.session["mobile_verify"] = user.pk
    otp = EmailOTP.create_otp(user.email, user=user)
    if not send_otp_email(user.email, otp.otp_code, username=user.username):
        raise Problem("Barua haijatumwa. Jaribu tena baada ya dakika moja.", 503)
    return {"verify": True, "csrf": get_token(request)}


@sensitive_post_parameters()
@endpoint("POST")
def auth(request, action):
    if action == "logout":
        logout(request)
        return account(request)
    if request.user.is_authenticated:
        raise Problem("Tayari umeingia.")
    data = request.data
    if action == "register":
        if not normalize_tz_phone(data.get("phone")):
            raise Problem("Weka namba sahihi ya simu.")
        form = CustomUserCreationForm({
            "username": data.get("username", ""), "email": data.get("email", ""),
            "phone_number": data["phone"], "password1": data.get("password", ""),
            "password2": data.get("password", ""),
        })
        validate(form)
        return send_code(request, form.save())
    if action == "login":
        identity = data.get("username", "").strip()
        user = User.objects.filter(username__iexact=identity).first()
        if not user and identity:
            user = User.objects.filter(email__iexact=identity).first()
        password = data.get("password", "")
        if user and not user.is_active and user.check_password(password):
            # Never reactivate a suspended account through registration.
            if not getattr(getattr(user, "profile", None), "is_email_verified", True):
                return send_code(request, user)
        user = authenticate(request, username=user.username if user else identity, password=password)
        if not user:
            raise Problem("Jina au nenosiri si sahihi.", 401)
    elif action in ("verify", "verify-otp", "resend", "resend-otp"):
        user = get_object_or_404(User, pk=request.session.get("mobile_verify"), is_active=False,
                                 profile__is_email_verified=False)
        if action in ("resend", "resend-otp"):
            return send_code(request, user)
        with transaction.atomic():
            otp = EmailOTP.objects.select_for_update().filter(
                user=user, email=user.email, purpose="registration", is_used=False
            ).first()
            if not otp:
                raise Problem("Omba namba nyingine ya uthibitisho.")
            ok, error = otp.verify(data.get("code", "").strip())
            if ok:
                user.is_active = True
                user.save(update_fields=["is_active"])
                Profile.objects.filter(user=user).update(is_email_verified=True)
        if not ok:
            raise Problem(error)
    else:
        raise Http404
    request.session.pop("mobile_verify", None)
    login(request, user)
    merge_guest_saves(request, user)
    return account(request)
