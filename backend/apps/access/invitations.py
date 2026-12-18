"""Joining a restaurant by invitation.

The link proves that the person reads the invited address. They must also be signed in to
the account with that address, so a forwarded link is worth nothing to anyone else.
"""

from datetime import timedelta

from django.core import signing
from django.db import transaction
from rest_framework.exceptions import APIException, PermissionDenied

from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import Membership

_SALT = "access.invitation"
VALID_FOR = timedelta(days=7)


class InvalidInvitation(APIException):
    status_code = 400
    default_code = "invalid_link"
    default_detail = "This invitation is not valid any more. Please ask for a new one."


def make_invitation_token(member):
    return signing.dumps(
        [str(member.restaurant_id), str(member.id), member.invited_email], salt=_SALT
    )


@transaction.atomic
def accept_invitation(*, request, token):
    try:
        restaurant_id, member_id, email = signing.loads(token, salt=_SALT, max_age=VALID_FOR)
    except signing.BadSignature as error:
        raise InvalidInvitation() from error
    if request.user.email != email:
        raise PermissionDenied("Sign in with the account that was invited.", code="wrong_account")
    with tenant_context(restaurant_id):
        member = (
            Membership.objects.select_for_update(of=("self",), no_key=True)
            .select_related("restaurant")
            .filter(id=member_id, status=Membership.Status.INVITED, invited_email=email)
            .first()
        )
        if member is None or member.restaurant.status != Restaurant.Status.ACTIVE:
            raise InvalidInvitation()
        if (
            Membership.objects.filter(user=request.user)
            .exclude(status=Membership.Status.REMOVED)
            .exists()
        ):
            raise Conflict("You are already a member of this restaurant.", code="already_member")
        member.user, member.invited_email = request.user, ""
        member.status = Membership.Status.ACTIVE
        member.save()
        record(
            Action.MEMBER_JOINED,
            actor=request.user,
            request=request,
            target=member,
            restaurant_id=member.restaurant_id,
        )
    return member.restaurant
