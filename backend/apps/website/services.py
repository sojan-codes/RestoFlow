from apps.core.images import delete_image, image_url
from apps.menu.models import MenuItem

from .models import Site, SiteImage


def used_images(sections):
    return {image["id"] for section in sections for image in section.get("images", [])}


def keep_known(sections):
    """As they are stored: without pictures and dishes that this restaurant does not have."""
    images = {str(i) for i in SiteImage.objects.values_list("id", flat=True)}
    dishes = {
        str(i) for i in MenuItem.objects.filter(is_archived=False).values_list("id", flat=True)
    }
    return [
        {
            **section,
            "images": [
                {"id": str(image["id"]), "caption": image["caption"]}
                for image in section["images"]
                if str(image["id"]) in images
            ],
            "item_ids": [str(i) for i in section["item_ids"] if str(i) in dishes],
        }
        for section in sections
    ]


def shown(site, *, only_visible):
    """The page with the addresses of its pictures."""
    paths = {str(image.id): image.path for image in SiteImage.objects.all()}
    sections = [
        {
            **section,
            "images": [
                {**image, "url": image_url(paths[image["id"]])}
                for image in section.get("images", [])
                if image["id"] in paths
            ],
        }
        for section in site.sections
        if section["is_visible"] or not only_visible
    ]
    return {
        "brand_color": site.brand_color,
        "accent_color": site.accent_color,
        "font": site.font,
        "sections": sections,
        "version": site.version,
    }


def public_site():
    # A visitor only reads, so nothing is created for a page that nobody has changed.
    return shown(Site.objects.first() or Site(), only_visible=True)


def delete_unused_images(before):
    """Uploaded, but never saved on the page, or taken off it."""
    site = Site.objects.first()
    used = used_images(site.sections) if site else set()
    for image in SiteImage.objects.filter(created_at__lte=before):
        if str(image.id) not in used:
            delete_image(image.path)
            image.delete()
