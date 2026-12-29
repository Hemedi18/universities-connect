from django import forms
from django.utils.translation import gettext_lazy as _
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from .models import Item, ItemMedia, ProductAttributeValue, Comment

MAX_VIDEO_SECONDS = 30
MAX_VIDEO_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_IMAGE_SIDE = 1600
MAX_ITEM_MEDIA = 6
ALLOWED_VIDEO_TYPES = {
    "video/mp4",
    "video/webm",
    "video/quicktime",
    "video/x-m4v",
}
ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
}


def resize_uploaded_image(image_field, max_side=MAX_IMAGE_SIDE):
    """Downscale very large / tall uploads so product cards stay consistent."""
    from io import BytesIO
    from PIL import Image, ImageOps

    try:
        image_field.seek(0)
        with Image.open(image_field) as source:
            if source.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
                raise ValidationError(_("Choose a valid product photo."))
            if max(source.size) <= max_side:
                source.verify()
                image_field.seek(0)
                return image_field
            source.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            img = ImageOps.exif_transpose(source).convert("RGB")
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=85, optimize=True)
            return ContentFile(buf.getvalue(), name=image_field.name.rsplit(".", 1)[0] + ".jpg")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValidationError(_("Choose a valid product photo.")) from exc


def detect_media_type(uploaded):
    name = (getattr(uploaded, "name", "") or "").lower()
    content_type = (getattr(uploaded, "content_type", "") or "").lower()
    if content_type.startswith("video/") or name.endswith(
        (".mp4", ".webm", ".mov", ".m4v")
    ):
        return ItemMedia.MEDIA_VIDEO
    if content_type.startswith("image/") or name.endswith(
        (".jpg", ".jpeg", ".png", ".webp", ".gif")
    ):
        return ItemMedia.MEDIA_IMAGE
    return None


def validate_uploaded_media(uploaded):
    """Return media_type or raise ValidationError."""
    mtype = detect_media_type(uploaded)
    if not mtype:
        raise ValidationError(
            f"Unsupported file: {getattr(uploaded, 'name', 'file')}. Use images or MP4/WebM/MOV."
        )
    size = getattr(uploaded, "size", 0) or 0
    if mtype == ItemMedia.MEDIA_VIDEO:
        if size > MAX_VIDEO_BYTES:
            raise ValidationError("Video must be 25 MB or smaller.")
        content_type = getattr(uploaded, "content_type", "") or ""
        name = (getattr(uploaded, "name", "") or "").lower()
        if content_type and content_type not in ALLOWED_VIDEO_TYPES:
            if not name.endswith((".mp4", ".webm", ".mov", ".m4v")):
                raise ValidationError("Use MP4, WebM, or MOV video only.")
    else:
        if size > MAX_IMAGE_BYTES:
            raise ValidationError("Each image must be 8 MB or smaller.")
        content_type = getattr(uploaded, "content_type", "") or ""
        if content_type and content_type not in ALLOWED_IMAGE_TYPES:
            name = (getattr(uploaded, "name", "") or "").lower()
            if not name.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                raise ValidationError("Use JPG, PNG, WebP, or GIF images.")
    return mtype


def save_item_media_files(item, files, start_order=0):
    """Create ItemMedia rows from uploaded files; return count added."""
    added = 0
    order = start_order
    for uploaded in files:
        if not uploaded:
            continue
        mtype = validate_uploaded_media(uploaded)
        if mtype == ItemMedia.MEDIA_IMAGE:
            uploaded = resize_uploaded_image(uploaded)
        ItemMedia.objects.create(
            item=item,
            file=uploaded,
            media_type=mtype,
            sort_order=order,
        )
        order += 1
        added += 1
    if added:
        item.sync_legacy_media_fields()
    return added


def get_attribute_metadata(attr_name):
    """Return dict with unit, icon, placeholder, and guidance for product attributes."""
    name_l = (attr_name or "").lower()
    meta = {
        "unit": "",
        "icon": "bi-sliders",
        "placeholder": f"Enter {attr_name}...",
        "help": "",
    }

    if "battery" in name_l:
        meta["unit"] = "mAh"
        meta["icon"] = "bi-battery-charging"
        meta["placeholder"] = "e.g. 5000"
        meta["help"] = "Capacity in milliampere-hours (mAh)"
    elif "ram" in name_l:
        meta["unit"] = "GB"
        meta["icon"] = "bi-memory"
        meta["placeholder"] = "e.g. 8"
        meta["help"] = "Random Access Memory in Gigabytes"
    elif "storage" in name_l or "ssd" in name_l or "hdd" in name_l:
        meta["unit"] = "GB/TB"
        meta["icon"] = "bi-hdd"
        meta["placeholder"] = "e.g. 128 GB or 512 GB SSD"
        meta["help"] = "Internal memory or storage drive"
    elif "screen" in name_l or "display" in name_l:
        meta["unit"] = 'Inches (")'
        meta["icon"] = "bi-aspect-ratio"
        meta["placeholder"] = 'e.g. 6.1" or 15.6"'
        meta["help"] = "Diagonal screen dimension in inches"
    elif "back camera" in name_l or "rear camera" in name_l or "main camera" in name_l:
        meta["unit"] = "MP"
        meta["icon"] = "bi-camera"
        meta["placeholder"] = "e.g. 48"
        meta["help"] = "Megapixels for rear / main lenses"
    elif "front camera" in name_l or "selfie" in name_l:
        meta["unit"] = "MP"
        meta["icon"] = "bi-camera-video"
        meta["placeholder"] = "e.g. 16"
        meta["help"] = "Megapixels for front / selfie camera"
    elif "camera" in name_l:
        meta["unit"] = "MP"
        meta["icon"] = "bi-camera"
        meta["placeholder"] = "e.g. 48 MP Rear, 16 MP Front"
        meta["help"] = "Camera resolution in Megapixels"
    elif "mileage" in name_l:
        meta["unit"] = "km"
        meta["icon"] = "bi-speedometer"
        meta["placeholder"] = "e.g. 45000"
        meta["help"] = "Distance driven in kilometers"
    elif "engine" in name_l or "cc" in name_l:
        meta["unit"] = "cc"
        meta["icon"] = "bi-gear-wide-connected"
        meta["placeholder"] = "e.g. 1500"
        meta["help"] = "Displacement in cubic centimeters (cc)"
    elif "weight" in name_l:
        meta["unit"] = "kg"
        meta["icon"] = "bi-box-seam"
        meta["placeholder"] = "e.g. 1.5"
        meta["help"] = "Weight in kilograms"
    elif "volume" in name_l:
        meta["unit"] = "ml / L"
        meta["icon"] = "bi-droplet"
        meta["placeholder"] = "e.g. 500 ml or 1 Liter"
    elif "alcohol" in name_l:
        meta["unit"] = "% ABV"
        meta["icon"] = "bi-percent"
        meta["placeholder"] = "e.g. 5%"
    elif "voltage" in name_l:
        meta["unit"] = "V"
        meta["icon"] = "bi-lightning-charge"
        meta["placeholder"] = "e.g. 220V"
    elif "company" in name_l or "brand" in name_l or "make" in name_l:
        meta["unit"] = ""
        meta["icon"] = "bi-building"
        meta["placeholder"] = "Select or enter brand..."
    elif "model" in name_l:
        meta["unit"] = ""
        meta["icon"] = "bi-phone"
        meta["placeholder"] = "e.g. Galaxy S22 Ultra, iPhone 13, ThinkPad T14"
    elif "os" in name_l or "operating system" in name_l:
        meta["unit"] = ""
        meta["icon"] = "bi-cpu"
        meta["placeholder"] = "Select OS..."
    elif "year" in name_l:
        meta["unit"] = "Year"
        meta["icon"] = "bi-calendar-event"
        meta["placeholder"] = "e.g. 2023"
    elif "size" in name_l:
        meta["unit"] = ""
        meta["icon"] = "bi-rulers"
        meta["placeholder"] = "Select size..."

    return meta


class ItemForm(forms.ModelForm):
    remember_location = forms.BooleanField(
        required=False,
        initial=False,
        label="Remember this location for my future listings",
    )
    set_as_default_location = forms.BooleanField(
        required=False,
        initial=False,
        label="Set as my default location (auto-filled every time)",
    )

    class Meta:
        model = Item
        fields = [
            "title",
            "sku",
            "category_obj",
            "condition",
            "price",
            "compare_at_price",
            "stock_quantity",
            "description",
            "general_location",
            "specific_location",
            "location_latitude",
            "location_longitude",
            "campus_location",
            "shipping_weight",
            "shipping_dimensions",
            "contact_method",
            "contact_email",
            "contact_phone",
        ]
        widgets = {
            "title": forms.TextInput(attrs={
                "class": "form-control form-control-lg",
                "placeholder": "iPhone 13 Pro 128GB",
                "id": "id_product_title",
            }),
            "sku": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": _("Generated automatically"),
            }),
            "condition": forms.Select(attrs={"class": "form-select", "id": "id_product_condition"}),
            "price": forms.NumberInput(attrs={
                "step": "1",
                "class": "form-control form-control-lg fw-bold",
                "placeholder": "0",
                "id": "id_product_price",
            }),
            "compare_at_price": forms.NumberInput(attrs={
                "step": "1",
                "class": "form-control",
                "placeholder": "0",
                "id": "id_product_compare_price",
            }),
            "stock_quantity": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "description": forms.Textarea(attrs={
                "rows": 3,
                "class": "form-control",
                "placeholder": _("Describe the item and its condition"),
                "id": "id_product_description",
            }),
            "general_location": forms.TextInput(attrs={
                "placeholder": "e.g. Chukwani, Zanzibar or Mwenge, Dar es Salaam",
                "class": "form-control",
                "id": "id_general_location",
            }),
            "specific_location": forms.TextInput(attrs={
                "placeholder": "e.g. SUMAIT University, Block B Entrance",
                "class": "form-control",
                "id": "id_specific_location",
            }),
            "location_latitude": forms.HiddenInput(attrs={"id": "id_location_latitude"}),
            "location_longitude": forms.HiddenInput(attrs={"id": "id_location_longitude"}),
            "campus_location": forms.HiddenInput(attrs={"id": "id_product_location"}),
            "shipping_weight": forms.NumberInput(attrs={"step": "0.01", "class": "form-control", "placeholder": "Weight in kg"}),
            "shipping_dimensions": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. 15 x 8 x 2 cm"}),
            "contact_method": forms.Select(attrs={"class": "form-select"}),
            "contact_email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. 0712345678"}),
        }

    def __init__(self, *args, **kwargs):
        self.category = kwargs.pop("category", None)
        super().__init__(*args, **kwargs)

        # Detect category in edit mode if not explicitly passed
        if not self.category and self.instance and self.instance.pk and self.instance.category_obj:
            self.category = self.instance.category_obj

        self.fields["sku"].required = False
        self.fields["price"].label = "Selling Price (TZS)"
        self.fields["compare_at_price"].label = "Compare-at Price (TZS)"
        self.fields["price"].help_text = "Actual amount the buyer will pay in Tanzanian Shillings."
        self.fields["compare_at_price"].help_text = "Higher reference price to show a discount badge to buyers."

        if self.category:
            self.fields["category_obj"].initial = self.category
            self.fields["category_obj"].widget = forms.HiddenInput()
            self.fields["category_obj"].required = False

            # Existing attribute values lookup for edit mode
            existing_attr_values = {}
            if self.instance and self.instance.pk:
                existing_attr_values = {
                    pav.attribute_id: pav.value
                    for pav in self.instance.attribute_values.all()
                }

            for attr in self.category.attributes.all():
                field_name = f"attr_{attr.id}"
                meta = get_attribute_metadata(attr.name)
                attr_lower = attr.name.lower()

                # Build rich suggestions / dropdown list
                raw_options = []
                if attr.options:
                    raw_options = [opt.strip() for opt in attr.options.split(",") if opt.strip()]

                # Expand storage to include HDD and lower capacities (<128GB)
                if "storage" in attr_lower or "ssd" in attr_lower or "hdd" in attr_lower:
                    storage_defaults = [
                        "16 GB", "32 GB", "64 GB", "128 GB SSD", "256 GB SSD", 
                        "512 GB SSD", "1 TB SSD", "2 TB SSD", "160 GB HDD", 
                        "250 GB HDD", "320 GB HDD", "500 GB HDD", "1 TB HDD", 
                        "2 TB HDD", "128 GB SSD + 500 GB HDD", "256 GB SSD + 1 TB HDD",
                        "64 GB eMMC"
                    ]
                    seen = set()
                    merged_options = []
                    for opt in raw_options + storage_defaults:
                        if opt.lower() not in seen:
                            seen.add(opt.lower())
                            merged_options.append(opt)
                    options_list = merged_options
                elif "os" in attr_lower or "operating system" in attr_lower:
                    options_list = ["Android", "iOS", "Windows", "macOS", "Linux", "ChromeOS", "Other"]
                elif "camera" in attr_lower:
                    camera_defaults = ["8 MP", "12 MP", "13 MP", "16 MP", "48 MP", "50 MP", "64 MP", "108 MP", "200 MP"]
                    seen = set()
                    merged = []
                    for opt in raw_options + camera_defaults:
                        if opt.lower() not in seen:
                            seen.add(opt.lower())
                            merged.append(opt)
                    options_list = merged
                else:
                    options_list = raw_options

                datalist_id = f"datalist_{field_name}"
                widget_attrs = {
                    "class": "form-control",
                    "placeholder": meta["placeholder"],
                    "autocomplete": "off",
                }
                if options_list:
                    widget_attrs["list"] = datalist_id

                if "date" in attr_lower or "year" in attr_lower:
                    widget = forms.DateInput(attrs={**widget_attrs, "type": "date"})
                elif "color" in attr_lower or "colour" in attr_lower:
                    widget = forms.TextInput(attrs={
                        **widget_attrs,
                        "type": "color",
                        "style": "height: 42px; padding: 4px;",
                    })
                else:
                    widget = forms.TextInput(attrs=widget_attrs)

                # Never limit users to rigid choices: use CharField so custom specs & extensions are accepted
                field = forms.CharField(label=attr.name, required=False, widget=widget)
                field.options_list = options_list
                field.datalist_id = datalist_id

                # Attach rich metadata for template rendering
                field.unit = meta["unit"]
                field.icon = meta["icon"]
                field.placeholder = meta["placeholder"]
                if meta["help"]:
                    field.help_text = meta["help"]

                # Populate initial value in edit mode
                if attr.id in existing_attr_values:
                    field.initial = existing_attr_values[attr.id]

                self.fields[field_name] = field

    def clean_contact_phone(self):
        from .contacts import normalize_tz_phone
        phone = self.cleaned_data.get("contact_phone", "")
        if phone and not normalize_tz_phone(phone):
            raise forms.ValidationError(_("Enter a valid phone number."))
        return phone

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0 or price != price.to_integral_value():
            raise ValidationError(_("Enter a positive price."))
        return price

    def clean_stock_quantity(self):
        stock = self.cleaned_data["stock_quantity"]
        if stock < 1:
            raise ValidationError(_("Enter at least one unit."))
        return stock

    def clean_sku(self):
        sku = self.cleaned_data.get("sku")
        if not (sku or "").strip():
            import uuid
            return f"UC-{uuid.uuid4().hex[:8].upper()}"
        return sku.strip()

    def get_attribute_fields(self):
        """Return all category dynamic attribute bound fields with metadata."""
        return [self[f] for f in self.fields if f.startswith("attr_")]

    def save(self, commit=True):
        if self.category:
            self.instance.category_obj = self.category
        item = super().save(commit=False)
        if commit:
            item.save()
            for name, value in self.cleaned_data.items():
                if name.startswith("attr_") and not value and name in self.data:
                    item.attribute_values.filter(attribute_id=int(name[5:])).delete()
                elif name.startswith("attr_") and value:
                    attr_id = int(name.replace("attr_", ""))
                    ProductAttributeValue.objects.update_or_create(
                        product=item,
                        attribute_id=attr_id,
                        defaults={"value": str(value)},
                    )
        return item


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["content"]
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Ask a question or leave a comment...",
                }
            )
        }
