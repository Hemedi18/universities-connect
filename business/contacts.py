from urllib.parse import quote

from django.urls import reverse


def normalize_tz_phone(raw):
    """Return digits suitable for tel:/WhatsApp (prefer 255…)."""
    if not raw:
        return ""
    if any(ch not in "+0123456789 ()-." for ch in str(raw)):
        return ""
    digits = "".join(ch for ch in str(raw) if ch in "0123456789")
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 9:
        digits = "255" + digits
    return digits if 10 <= len(digits) <= 15 and not digits.startswith("0") else ""


def absolute_public_uri(request, location):
    """Build absolute URL; force https for tunnels / proxied hosts."""
    if location.startswith("http://") or location.startswith("https://"):
        uri = location
    else:
        uri = request.build_absolute_uri(location)
    host = ""
    try:
        host = request.get_host().lower()
    except Exception:
        pass
    forwarded = (request.META.get("HTTP_X_FORWARDED_PROTO") or "").lower()
    if (
        request.is_secure()
        or forwarded == "https"
        or "ngrok" in host
        or "loca.lt" in host
    ):
        if uri.startswith("http://"):
            uri = "https://" + uri[len("http://") :]
    return uri


def seller_contact_phone(item):
    """Use the public business number for companies, even after profile edits."""
    if item.company_id:
        return (item.company.whatsapp_number or item.contact_phone or "").strip()
    profile = getattr(item.seller, "profile", None)
    return (item.contact_phone or getattr(profile, "phone_number", "") or "").strip()


def build_item_inquiry_text(item, absolute_url, image_url=""):
    return f"{build_chat_inquiry_text(item)}\n{absolute_url}"


def build_chat_inquiry_text(item):
    return (
        f"Habari! {item.title} ya Tsh {item.price:,.0f} bado ipo? "
        "Tunaweza kukutana wapi ili niione na kulipa nikishapokea?"
    )


def build_whatsapp_url(phone, text):
    """Open a draft addressed to the seller, including the public product link."""
    digits = normalize_tz_phone(phone)
    encoded = quote(text)
    if digits:
        return f"https://wa.me/{digits}?text={encoded}"
    return ""


def build_tel_url(phone):
    digits = normalize_tz_phone(phone)
    if not digits:
        return ""
    return f"tel:+{digits}"


def item_chat_url(item):
    return reverse("chat:start_chat", args=[item.seller_id]) + f"?item={item.id}"


def contact_bundle(request, item):
    """Contact URLs + display for COD flow."""
    phone = seller_contact_phone(item)
    absolute = absolute_public_uri(
        request, reverse("customer:item_detail", args=[item.id])
    )
    image_url = ""
    if getattr(item, "image", None):
        try:
            image_url = absolute_public_uri(request, item.image.url)
        except Exception:
            image_url = ""
    text = build_item_inquiry_text(item, absolute, image_url)
    return {
        "contact_phone": phone,
        "tel_url": build_tel_url(phone),
        "whatsapp_url": build_whatsapp_url(phone, text),
        "chat_url": item_chat_url(item),
        "inquiry_text": text,
        "item_image_url": image_url,
    }
