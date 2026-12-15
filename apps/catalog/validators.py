"""Limits on uploaded product images (a Phase 2 default; adjust per shop if needed)."""

from django.core.exceptions import ValidationError

IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB


def validate_image_size(file):
    if file.size > MAX_IMAGE_BYTES:
        raise ValidationError("The image must be 2 MB or smaller.")
