"""Reservations, reviews, complaints and points."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.access.models import Membership
from apps.access.permissions import Permission
from apps.billing.models import BillReduction, Reduction
from apps.billing.services import recalculate, require_untouched
from apps.core.errors import Conflict
from apps.notifications.services import notify
from apps.orders.models import Customer, Order, TableSession
from apps.tables.models import DiningTable
from apps.tenancy.models import Plan

from .models import Complaint, LoyaltyEntry, LoyaltyProgram, Reservation, Review

Status = Reservation.Status
STAY = timedelta(hours=2)
FURTHEST = timedelta(days=90)
SOONEST = timedelta(minutes=30)


# --- reservations --------------------------------------------------------------------------


def request_reservation(branch, *, customer, starts_at, **fields):
    """A guest asks for a table. Staff decide."""
    branch.restaurant.require_feature(Plan.Feature.RESERVATIONS)
    now = timezone.now()
    if not now + SOONEST <= starts_at <= now + FURTHEST:
        raise ValidationError(
            {"starts_at": ["Choose a time from half an hour from now to 90 days ahead."]}
        )
    if not branch.is_open(starts_at):
        raise ValidationError({"starts_at": ["The restaurant is closed at that time."]})
    waiting = Reservation.objects.filter(
        customer=customer, status__in=Reservation.EXPECTED, starts_at__gte=now
    )
    if waiting.count() >= 5:
        raise Conflict("You have five reservations here already.", code="too_many")
    reservation = Reservation.objects.create(
        restaurant_id=branch.restaurant_id,
        branch=branch,
        customer=customer,
        starts_at=starts_at,
        ends_at=starts_at + STAY,
        **fields,
    )
    notify(
        branch,
        Permission.RESERVATION_MANAGE,
        "reservation.requested",
        name=reservation.name,
        people=str(reservation.party_size),
        branch=branch.name,
    )
    return reservation


def refuse_double_booking(branch, table, starts_at, ends_at, except_id=None):
    """The table must be locked by the caller, so two people cannot book it at once."""
    taken = Reservation.objects.filter(
        branch=branch,
        table=table,
        status=Status.CONFIRMED,
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exclude(id=except_id)
    if taken.exists():
        raise Conflict("This table is reserved at that time.", code="table_reserved")


def lock_table(branch, table_id):
    if table_id is None:
        return None
    table = (
        DiningTable.objects.select_for_update()
        .filter(id=table_id, branch=branch, is_archived=False)
        .first()
    )
    if table is None:
        raise ValidationError({"table_id": ["This table does not exist."]})
    return table


_STEPS = {
    Status.CONFIRMED: (Status.REQUESTED, Status.CONFIRMED),
    Status.DECLINED: (Status.REQUESTED,),
    Status.CANCELLED: (Status.REQUESTED, Status.CONFIRMED),
    Status.SEATED: (Status.CONFIRMED,),
    Status.NO_SHOW: (Status.CONFIRMED,),
}


def move_reservation(reservation, status, *, member=None, answer=""):
    from .tasks import send_reservation_email

    if reservation.status not in _STEPS[status]:
        raise Conflict(f"This reservation is already {reservation.status}.", code="wrong_status")
    reservation.status, reservation.handled_by = status, member
    reservation.answer = answer or reservation.answer
    reservation.save()
    told = (Status.CONFIRMED, Status.DECLINED, Status.CANCELLED)
    if reservation.customer_id and member and status in told:
        send_reservation_email.enqueue(
            restaurant_id=str(reservation.restaurant_id), reservation_id=str(reservation.id)
        )
    if member is None:  # The guest cancelled it themselves.
        notify(
            reservation.branch,
            Permission.RESERVATION_MANAGE,
            "reservation.cancelled",
            name=reservation.name,
            people=str(reservation.party_size),
            branch=reservation.branch.name,
        )


# --- reviews and complaints ----------------------------------------------------------------


def own_visit(user, session_id, *, served=True):
    """A visit this person took part in and where something was served, or None.

    Without `served`, an order is enough: food that never came is a reason to complain.
    """
    had = {"orders__status__in": [Order.Status.SERVED, Order.Status.COMPLETED]}
    return (
        TableSession.objects.filter(
            id=session_id,
            participants__customer__user=user,
            **(had if served else {"orders__isnull": False}),
        )
        .select_related("branch")
        .distinct()
        .first()
    )


def save_review(session, user, *, rating, comment):
    from apps.discovery.tasks import refresh_listing

    if Membership.objects.filter(user=user, status=Membership.Status.ACTIVE).exists():
        raise Conflict("You work here, so you cannot review it.", code="own_restaurant")
    customer = Customer.objects.get(user=user)
    review, created = Review.objects.update_or_create(
        restaurant_id=session.restaurant_id,
        branch_id=session.branch_id,
        session=session,
        customer=customer,
        defaults={"rating": rating, "comment": comment},
    )
    refresh_listing.enqueue(restaurant_id=str(session.restaurant_id))
    if created:
        notify(
            session.branch,
            Permission.REVIEW_MANAGE,
            "review.new",
            rating=str(rating),
            branch=session.branch.name,
            review_id=str(review.id),
        )
    return review


def open_complaint(branch, *, body, customer=None, session=None, name=""):
    complaint = Complaint.objects.create(
        restaurant_id=branch.restaurant_id,
        branch=branch,
        customer=customer,
        session=session,
        name=name,
        body=body,
    )
    notify(
        branch,
        Permission.COMPLAINT_MANAGE,
        "complaint.new",
        branch=branch.name,
        complaint_id=str(complaint.id),
    )
    return complaint


# --- points --------------------------------------------------------------------------------


def balance(customer):
    return LoyaltyEntry.objects.filter(customer=customer).aggregate(n=Sum("points"))["n"] or 0


def earn(bill):
    """Points for everyone with an account, for what they ordered themselves.

    Called when a bill is paid. Pretend money earns nothing.
    """
    program = LoyaltyProgram.current()
    if not program.is_running or not bill.subtotal:
        return
    if bill.payments.filter(status="verified", is_simulated=True).exists():
        return
    spent = defaultdict(Decimal)
    for line in bill.lines.select_related("order_item__participant"):
        person = line.order_item.participant
        if person and person.customer_id:
            spent[person.customer_id] += line.amount
    # After discounts, so that points are never earned on points.
    share = (bill.subtotal - bill.discount) / bill.subtotal
    for customer_id, amount in spent.items():
        points = int(amount * share / 100 * program.points_per_100)
        if points:
            LoyaltyEntry.objects.get_or_create(
                restaurant_id=bill.restaurant_id,
                customer_id=customer_id,
                bill=bill,
                reason=LoyaltyEntry.Reason.EARNED,
                defaults={"points": points},
            )


def spend(bill, customer, points):
    """Use points for a bill. The bill must be locked."""
    program = LoyaltyProgram.current()
    if not program.is_running:
        raise Conflict("This restaurant has no loyalty program.", code="no_program")
    require_untouched(bill)
    # Locked, so the same points cannot pay for two bills at once.
    customer = Customer.objects.select_for_update().get(id=customer.id)
    if bill.reductions.filter(points__gt=0).exists():
        raise Conflict("Points were used on this bill already.", code="already_applied")
    if points < program.minimum_points or points > balance(customer):
        raise ValidationError(
            {"points": [f"Use at least {program.minimum_points}, and no more than you have."]}
        )
    left = bill.subtotal - bill.discount
    useful = int(left / program.point_value) if program.point_value else 0
    points = min(points, useful)  # Never more than the bill is worth.
    if points <= 0:
        raise ValidationError({"points": ["There is nothing left to pay with points."]})
    owner = {"restaurant_id": bill.restaurant_id}
    LoyaltyEntry.objects.create(
        **owner,
        customer=customer,
        points=-points,
        reason=LoyaltyEntry.Reason.SPENT,
        bill=bill,
    )
    BillReduction.objects.create(
        **owner,
        branch_id=bill.branch_id,
        bill=bill,
        name=f"{points} points",
        kind=Reduction.Kind.AMOUNT,
        value=points * program.point_value,
        points=points,
        points_of=customer,
    )
    recalculate(bill)


def give_back(reduction):
    """The bill was cancelled, or the points were taken off it again."""
    if reduction.points:
        LoyaltyEntry.objects.create(
            restaurant_id=reduction.restaurant_id,
            customer_id=reduction.points_of_id,
            points=reduction.points,
            reason=LoyaltyEntry.Reason.RETURNED,
            bill_id=reduction.bill_id,
        )


def undo(bill, *, refunded, paid):
    """Money of this paid bill was given back, `refunded` of `paid` in all. The bill must be locked.

    Earned points go in the same proportion, but nobody falls below zero for points they have
    used meanwhile. Points spent on the bill come back once all of its money did.
    """
    everything = refunded >= paid
    entries = LoyaltyEntry.objects.filter(bill=bill)
    if everything and not entries.filter(reason=LoyaltyEntry.Reason.RETURNED).exists():
        for reduction in bill.reductions.filter(points__gt=0):
            give_back(reduction)
    for earned in entries.filter(reason=LoyaltyEntry.Reason.EARNED).order_by("customer_id"):
        # Locked, like for spending, so the same points cannot be used at this moment.
        customer = Customer.objects.select_for_update().get(id=earned.customer_id)
        due = earned.points if everything else int(earned.points * refunded / paid)
        taken = entries.filter(customer=customer, reason=LoyaltyEntry.Reason.REFUNDED)
        due += taken.aggregate(n=Sum("points"))["n"] or 0
        points = min(due, balance(customer))
        if points > 0:
            LoyaltyEntry.objects.create(
                restaurant_id=bill.restaurant_id,
                customer=customer,
                points=-points,
                reason=LoyaltyEntry.Reason.REFUNDED,
                bill=bill,
            )
