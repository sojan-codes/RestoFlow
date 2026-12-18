"""Pictures uploaded by restaurants, such as dishes and logos. They are public."""

import io
import secrets

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
FORMATS = ("JPEG", "PNG", "WEBP")


class ImageUploadSerializer(serializers.Serializer):
    image = serializers.FileField(max_length=200)


def image_url(path) -> str | None:
    return default_storage.url(path) if path else None


def _refuse(message):
    raise serializers.ValidationError({"image": [message]})


def store_image(file, *, restaurant_id, longest_side=1400):
    """Save a picture and return its path.

    It is always drawn anew. That removes the place and time a phone stores in a photo, and
    anything else hidden in the file.
    """
    if file.size > MAX_BYTES:
        _refuse("The picture is too large. At most 8 MB.")
    try:
        with Image.open(file, formats=FORMATS) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                _refuse("The picture has too many pixels.")
            picture = ImageOps.exif_transpose(picture)
            picture.thumbnail((longest_side, longest_side))
            has_alpha = "A" in picture.getbands() or "transparency" in picture.info
            buffer = io.BytesIO()
            picture.convert("RGBA" if has_alpha else "RGB").save(buffer, "WEBP", quality=82)
    except UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError:
        _refuse("This is not a picture we can read. Use JPEG, PNG or WebP.")
    name = f"{restaurant_id}/{secrets.token_urlsafe(16)}.webp"
    return default_storage.save(name, ContentFile(buffer.getvalue()))


def delete_image(path):
    """Delete a picture once the change that replaced it is final."""
    if path:
        transaction.on_commit(lambda: default_storage.delete(path))
