from apps.access.models import Membership
from apps.access.resolver import load_access
from apps.core import live

from .models import Notification


def notify_members(members, kind, /, **data):
    members = list(members)
    Notification.objects.bulk_create(
        Notification(restaurant_id=m.restaurant_id, membership=m, type=kind, data=data)
        for m in members
    )
    live.tell([live.member_group(m.id) for m in members], "notification.new")


def notify(branch, permission, kind, /, **data):
    """Tell everyone who holds a permission at the branch. Owners hold all of them."""
    active = Membership.objects.filter(status=Membership.Status.ACTIVE).select_related("restaurant")
    notify_members((m for m in active if load_access(m).has(permission, branch.id)), kind, **data)
