from django import forms
from .models import Message

# Max upload for chat photos (~2 MB)
CHAT_IMAGE_MAX_BYTES = 2 * 1024 * 1024


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["content", "image"]
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "class": "chat-input",
                    "placeholder": "Write a message...",
                    "rows": "1",
                    "autocomplete": "off",
                    "enterkeyhint": "send",
                }
            ),
            "image": forms.FileInput(
                attrs={
                    "id": "chat-image-input",
                    "accept": "image/*",
                    "hidden": True,
                }
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        content = (cleaned_data.get("content") or "").strip()
        image = cleaned_data.get("image")
        if not content and not image:
            raise forms.ValidationError("Enter a message or attach an image.")
        cleaned_data["content"] = content
        return cleaned_data

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image:
            return image
        if getattr(image, "size", 0) > CHAT_IMAGE_MAX_BYTES:
            raise forms.ValidationError("Image must be 2 MB or smaller.")
        content_type = getattr(image, "content_type", "") or ""
        if content_type and not content_type.startswith("image/"):
            raise forms.ValidationError("Only image files are allowed.")
        return image
