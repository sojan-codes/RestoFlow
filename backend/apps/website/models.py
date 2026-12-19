from django.db import models

from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import TenantModel


def default_sections():
    return [
        {"id": "menu", "kind": "menu", "is_visible": True},
        {"id": "reviews", "kind": "reviews", "is_visible": True},
    ]


class Site(TenantModel):
    """How a restaurant's public page looks, and what is on it. One row, made when needed.

    Sections hold plain text, numbers and IDs, never HTML, so nobody can put a script on the
    page. serializers.SectionSerializer says what each kind may contain.
    """

    class Font(models.TextChoices):
        MODERN = "modern"
        CLASSIC = "classic"
        ROUND = "round"

    brand_color = models.CharField(max_length=7, default="#0b6b50")
    accent_color = models.CharField(max_length=7, default="#ffb31f")
    font = models.CharField(max_length=20, choices=Font.choices, default=Font.MODERN)
    sections = models.JSONField(default=default_sections)
    version = models.PositiveIntegerField(default=1)  # Goes up with every change.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant"], name="site_once"),
            models.CheckConstraint(
                condition=models.Q(
                    brand_color__regex=r"^#[0-9a-f]{6}$", accent_color__regex=r"^#[0-9a-f]{6}$"
                ),
                name="site_colors_valid",
            ),
        ]

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(restaurant_id=current_restaurant_id())[0]


class SiteImage(TenantModel):
    """A picture uploaded for the page. Housekeeping deletes those that no section uses."""

    path = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
