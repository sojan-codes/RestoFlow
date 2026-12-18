from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from rest_framework.exceptions import APIException, NotFound, PermissionDenied

from apps.access.ownership import invite_first_owner, resend_first_invitation
from apps.access.services import create_restaurant
from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.tenancy.models import Restaurant

from .models import RestaurantApplication
from .tasks import send_rejection

Status = RestaurantApplication.Status
_SALT = "applications.tracking"
TRACKING_SECONDS = 365 * 24 * 60 * 60


class InvalidApplicationLink(APIException):
    status_code = 400
    default_code = "invalid_link"
    default_detail = "This link is not valid."


def make_tracking_token(application):
    return signing.dumps(str(application.id), salt=_SALT)


@transaction.atomic
def open_tracking_link(token):
    """Return the application. The first visit proves the email and starts the review."""
    try:
        application_id = signing.loads(token, salt=_SALT, max_age=TRACKING_SECONDS)
    except signing.BadSignature as error:
        raise InvalidApplicationLink() from error
    application = (
        RestaurantApplication.objects.select_for_update().filter(id=application_id).first()
    )
    if application is None:
        raise InvalidApplicationLink()
    if application.status == Status.UNCONFIRMED:
        application.status, application.confirmed_at = Status.PENDING, timezone.now()
        application.save()
    return application


def _for_decision(request, application_id, is_platform_owner):
    application = (
        RestaurantApplication.objects.select_for_update()
        .filter(id=application_id)
        .exclude(status=Status.UNCONFIRMED)
        .first()
    )
    if application is None:
        raise NotFound()
    if application.status != Status.PENDING:
        raise Conflict("This application was already decided.", code="already_decided")
    if application.email == request.user.email and not is_platform_owner:
        raise PermissionDenied("Someone else must decide this one.", code="own_application")
    return application


def _free_slug(name):
    # A name in another script can leave nothing, so there is always something to start from.
    base = slugify(name)[:50].strip("-") or "restaurant"
    slug, number = base, 1
    while Restaurant.objects.filter(slug=slug).exists():
        number += 1
        slug = f"{base}-{number}"
    return slug


def _decide(application, request, status):
    application.status = status
    application.decided_by, application.decided_at = request.user, timezone.now()
    application.save()


@transaction.atomic
def approve(*, request, application_id, is_platform_owner, slug=None):
    """Create the restaurant and invite the applicant as its owner, all or nothing.

    Nobody can enter the new restaurant until that invitation is accepted. In particular,
    the person who approves gets no access to it.
    """
    application = _for_decision(request, application_id, is_platform_owner)
    if slug and Restaurant.objects.filter(slug=slug).exists():
        raise Conflict("This web address is taken.", code="slug_taken")
    restaurant = create_restaurant(
        name=application.restaurant_name, slug=slug or _free_slug(application.restaurant_name)
    )
    application.created_restaurant = restaurant.id
    _decide(application, request, Status.APPROVED)
    invite_first_owner(restaurant=restaurant, email=application.email)
    record(
        Action.APPLICATION_APPROVED,
        actor=request.user,
        request=request,
        target=application,
        restaurant=str(restaurant.id),
    )
    return application


@transaction.atomic
def reject(*, request, application_id, is_platform_owner, reason):
    application = _for_decision(request, application_id, is_platform_owner)
    application.reason = reason
    _decide(application, request, Status.REJECTED)
    send_rejection.enqueue(application_id=str(application.id))
    record(
        Action.APPLICATION_REJECTED,
        actor=request.user,
        request=request,
        target=application,
        reason=reason,
    )
    return application


@transaction.atomic
def resend_owner_invitation(*, application_id):
    application = RestaurantApplication.objects.filter(
        id=application_id, status=Status.APPROVED
    ).first()
    if application is None:
        raise NotFound()
    resend_first_invitation(application.created_restaurant)
