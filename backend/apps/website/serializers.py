import re

from rest_framework import serializers

from apps.core.images import image_url

from .models import Site

KINDS = [
    "menu",
    "reviews",
    "text",
    "picture",
    "gallery",
    "highlights",
    "hours",
    "questions",
    "reserve",
]
INK = "#2a1c00"  # What is written on the accent colour.


def contrast(one, other):
    """How well two colours can be told apart, from 1 to 21, as WCAG defines it."""

    def brightness(color):
        parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    light, dark = sorted((brightness(one), brightness(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


class ColorField(serializers.CharField):
    """A colour on which text in `written` can be read."""

    def __init__(self, written, **options):
        self.written = written
        super().__init__(max_length=7, **options)

    def to_internal_value(self, data):
        color = super().to_internal_value(data).lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", color):
            raise serializers.ValidationError("Write a colour as #1a2b3c.")
        if contrast(color, self.written) < 4.5:
            hint = "darker" if self.written == "#ffffff" else "lighter"
            raise serializers.ValidationError(f"Text on it is hard to read. Choose a {hint} one.")
        return color


class SectionImageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    caption = serializers.CharField(max_length=150, allow_blank=True, default="")
    url = serializers.CharField(read_only=True)


class QuestionSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=200)
    answer = serializers.CharField(max_length=1000)


class SectionSerializer(serializers.Serializer):
    """One part of the page. Each kind uses some of the fields, and the others stay empty."""

    id = serializers.RegexField(r"^[\w-]{1,40}$")
    kind = serializers.ChoiceField(choices=KINDS)
    is_visible = serializers.BooleanField(default=True)
    title = serializers.CharField(max_length=100, allow_blank=True, default="")
    body = serializers.CharField(max_length=3000, allow_blank=True, default="")
    images = SectionImageSerializer(many=True, default=list, max_length=12)
    item_ids = serializers.ListField(child=serializers.UUIDField(), default=list, max_length=8)
    questions = QuestionSerializer(many=True, default=list, max_length=15)


class SiteImageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.SerializerMethodField()

    def get_url(self, image) -> str:
        return image_url(image.path)


class SiteSerializer(serializers.Serializer):
    brand_color = ColorField("#ffffff")
    accent_color = ColorField(INK)
    font = serializers.ChoiceField(choices=Site.Font.choices)
    sections = SectionSerializer(many=True, max_length=25)
    version = serializers.IntegerField(help_text="The version these changes are based on")

    def validate_sections(self, sections):
        ids = [section["id"] for section in sections]
        if len(set(ids)) < len(ids):
            raise serializers.ValidationError("Two sections have the same ID.")
        menus = [section for section in sections if section["kind"] == "menu"]
        if len(menus) != 1 or not menus[0]["is_visible"]:
            raise serializers.ValidationError("The page needs the menu, once.")
        return sections


class PublicSiteSerializer(serializers.Serializer):
    brand_color = serializers.CharField()
    accent_color = serializers.CharField()
    font = serializers.ChoiceField(choices=Site.Font.choices)
    sections = SectionSerializer(many=True)
