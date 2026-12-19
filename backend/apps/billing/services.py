"""Bills and payments.

Everything that changes money locks the visit or the bill first. Sums are worked out here and
nowhere else, with exact decimals, rounded half up to two places.
"""

import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import connection
from django.db.models import Prefetch, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core import live
from apps.core.errors import Conflict
from apps.orders.models import OrderItem
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import (
    ZERO,
    Bill,
    BillingSettings,
    BillLine,
    BillReduction,
    Coupon,
    Payment,
    PaymentEvent,
    Reduction,
    Refund,
)
from .providers import Outcome, get_provider

logger = logging.getLogger(__name__)

Status = Payment.Status
ONLINE_WITHIN = timedelta(minutes=15)
# How long a payment that ran out of time may still turn out to be paid.
LATE_FOR = timedelta(days=1)


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP)


# --- what is owed --------------------------------------------------------------------------


def unbilled(session):
    """(item, quantity) for everything ordered that is on no bill yet."""
    items = (
        OrderItem.objects.filter(order__session=session)
        .exclude(status=OrderItem.Status.CANCELLED)
        .select_related("participant")
        .prefetch_related(
            "options",
            Prefetch("bill_lines", BillLine.objects.exclude(bill__status=Bill.Status.VOID)),
        )
        .order_by("id")
    )
    left = (
        (item, item.quantity - sum(x.quantity for x in item.bill_lines.all())) for item in items
    )
    return [(item, quantity) for item, quantity in left if quantity > 0]


def refuse_billed(items):
    """A dish on a bill can no longer change. The bill has to go first."""
    if (
        BillLine.objects.filter(order_item__in=items)
        .exclude(bill__status=Bill.Status.VOID)
        .exists()
    ):
        raise Conflict("This is on a bill already. Cancel the bill first.", code="billed")


def paid(bill):
    return bill.payments.filter(status=Status.VERIFIED).aggregate(
        total=Coalesce(Sum("amount"), ZERO)
    )["total"]


def outstanding(bill):
    """What is left to pay. Below zero if a late payment came on top."""
    return bill.total - paid(bill) if bill.status != Bill.Status.VOID else ZERO


def unpaid(session):
    """Everything the party still owes, on bills or not."""
    on_bills = sum(
        (max(outstanding(b), ZERO) for b in session.bills.filter(status=Bill.Status.OPEN)), ZERO
    )
    return on_bills + sum(
        (item.unit_price * quantity for item, quantity in unbilled(session)), ZERO
    )


# --- bills ---------------------------------------------------------------------------------


def _next_number(branch_id, restaurant_id):
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO billing_billcounter (id, restaurant_id, branch_id, last_number)"
            " VALUES (gen_random_uuid(), %s, %s, 1)"
            " ON CONFLICT (branch_id)"
            " DO UPDATE SET last_number = billing_billcounter.last_number + 1"
            " RETURNING last_number",
            [restaurant_id, branch_id],
        )
        return cursor.fetchone()[0]


def create_bill(session, picks=None):
    """Make a bill. The visit must be locked.

    `picks` is {order item ID: quantity} for a part of the table, or None for all that is left.
    """
    left = unbilled(session)
    if picks is not None:
        available = {item.id: (item, quantity) for item, quantity in left}
        chosen = []
        for item_id, quantity in picks.items():
            item, most = available.get(item_id, (None, 0))
            if quantity > most:
                raise Conflict("Some of this is on another bill already.", code="billed")
            chosen.append((item, quantity))
        left = chosen
    if not left:
        raise Conflict("There is nothing to pay.", code="nothing_to_bill")
    rules = BillingSettings.current()
    currency = Restaurant.objects.values_list("currency", flat=True).get(id=session.restaurant_id)
    owner = {"restaurant_id": session.restaurant_id, "branch_id": session.branch_id}
    bill = Bill.objects.create(
        **owner,
        session=session,
        number=_next_number(session.branch_id, session.restaurant_id),
        business_day=session.branch.business_day(),
        currency=currency,
        service_charge_rate=rules.service_charge_rate,
        tax_name=rules.tax_name,
        tax_rate=rules.tax_rate,
        prices_include_tax=rules.prices_include_tax,
    )
    BillLine.objects.bulk_create(
        BillLine(**owner, bill=bill, order_item=item, quantity=n, amount=item.unit_price * n)
        for item, n in left
    )
    recalculate(bill)
    return bill


def charges(base, rates):
    """Service charge, tax and total for an amount. `rates` is a bill or the settings."""
    service = money(base * rates.service_charge_rate / 100)
    taxable = base + service
    if rates.prices_include_tax:
        return service, money(taxable * rates.tax_rate / (100 + rates.tax_rate)), taxable
    tax = money(taxable * rates.tax_rate / 100)
    return service, tax, taxable + tax


def recalculate(bill):
    """Work out the sums again: discounts first, then service charge, then tax."""
    subtotal = bill.lines.aggregate(total=Coalesce(Sum("amount"), ZERO))["total"]
    discount = ZERO
    for row in bill.reductions.order_by("id"):
        left = subtotal - discount
        wanted = left * row.value / 100 if row.kind == Reduction.Kind.PERCENT else row.value
        row.amount = min(money(wanted), left)
        row.save()
        discount += row.amount
    service, tax, total = charges(subtotal - discount, bill)
    bill.subtotal, bill.discount = subtotal, discount
    bill.service_charge, bill.tax, bill.total = service, tax, total
    bill.save()
    _finish_if_paid(bill)
    _tell(bill)


def _tell(bill):
    live.session_changed(bill.session, "bill.updated")


def lock_bill(bill_id, **scope):
    bill = (
        Bill.objects.select_for_update(of=("self",))
        .select_related("session")
        .filter(id=bill_id, **scope)
        .first()
    )
    if bill is None:
        raise NotFound()
    return bill


def _require_open(bill):
    if bill.status != Bill.Status.OPEN:
        raise Conflict(f"This bill is already {bill.status}.", code="wrong_status")


def require_untouched(bill):
    _require_open(bill)
    if bill.payments.filter(status__in=[*Payment.OPEN, Status.VERIFIED]).exists():
        raise Conflict("A payment for this bill has begun.", code="payment_begun")


def void(bill, reason):
    require_untouched(bill)
    for row in bill.reductions.filter(points__gt=0):
        _return_points(row)
    bill.status, bill.void_reason = Bill.Status.VOID, reason
    bill.save()
    _tell(bill)


def _return_points(reduction):
    from apps.engagement.services import give_back

    give_back(reduction)


def _finish_if_paid(bill):
    if bill.status == Bill.Status.OPEN and outstanding(bill) <= 0:
        bill.status, bill.paid_at = Bill.Status.PAID, timezone.now()
        bill.save()
        # Loyalty builds on bills, so this one step back is looked up only when needed.
        from apps.engagement.services import earn

        earn(bill)
        _undo_points(bill)  # A part may have been given back before the rest was paid.


# --- discounts -----------------------------------------------------------------------------


def _reduce(bill, reduction, **link):
    if bill.reductions.filter(**link).exists():
        raise Conflict("This is on the bill already.", code="already_applied")
    BillReduction.objects.create(
        restaurant_id=bill.restaurant_id,
        branch_id=bill.branch_id,
        bill=bill,
        name=reduction.name,
        kind=reduction.kind,
        value=reduction.value,
        **link,
    )
    recalculate(bill)


def apply_discount(bill, discount, member):
    require_untouched(bill)
    _reduce(bill, discount, discount=discount)
    bill.reductions.filter(discount=discount).update(applied_by=member)


def apply_coupon(bill, code):
    """One answer for every reason a code cannot be used, except an amount that is too small."""
    require_untouched(bill)
    refused = ValidationError({"code": ["This code cannot be used."]})
    # Locked, so that the last use of a code cannot happen twice.
    coupon = Coupon.objects.select_for_update().filter(code__iexact=code, is_archived=False).first()
    if coupon is None:
        raise refused
    today = bill.session.branch.business_day()
    if (coupon.valid_from and today < coupon.valid_from) or (
        coupon.valid_until and today > coupon.valid_until
    ):
        raise refused
    used = coupon.uses.exclude(bill__status=Bill.Status.VOID).count()
    if coupon.usage_limit is not None and used >= coupon.usage_limit:
        raise refused
    if bill.subtotal < coupon.minimum:
        raise ValidationError({"code": [f"Only for bills of {coupon.minimum} or more."]})
    _reduce(bill, coupon, coupon=coupon)


def remove_reduction(bill, reduction_id):
    require_untouched(bill)
    row = bill.reductions.filter(id=reduction_id).first()
    if row is None:
        raise NotFound()
    _return_points(row)
    row.delete()
    recalculate(bill)


# --- payments taken by staff ---------------------------------------------------------------


def _event(payment, kind, actor=None, **data):
    PaymentEvent.objects.create(
        restaurant_id=payment.restaurant_id,
        branch_id=payment.branch_id,
        payment=payment,
        type=kind,
        actor=actor,
        data=data,
    )


def record_payment(bill, *, method, amount, tendered, member, actor):
    """Cash, or a card on the restaurant's own terminal."""
    _require_open(bill)
    left = outstanding(bill)
    if amount > left:
        raise ValidationError({"amount": [f"Only {left} is left to pay."]})
    if tendered is not None and tendered < amount:
        raise ValidationError({"tendered": ["This is less than the amount."]})
    payment = Payment.objects.create(
        restaurant_id=bill.restaurant_id,
        branch_id=bill.branch_id,
        bill=bill,
        method=method,
        amount=amount,
        tendered=tendered,
        currency=bill.currency,
        status=Status.VERIFIED,
        member=member,
        verified_at=timezone.now(),
    )
    _event(payment, "recorded", actor)
    _finish_if_paid(bill)
    _tell(bill)
    return payment


def refund(payment, *, amount, reason, member, actor):
    """Give money back. The bill and then the payment must be locked."""
    if payment.status != Status.VERIFIED:
        raise Conflict("Only money that was paid can be given back.", code="wrong_status")
    left = payment.amount - refunded(payment)
    if amount > left:
        raise ValidationError({"amount": [f"At most {left} can be given back."]})
    row = Refund.objects.create(
        restaurant_id=payment.restaurant_id,
        branch_id=payment.branch_id,
        payment=payment,
        amount=amount,
        reason=reason,
        approved_by=member,
    )
    _event(payment, "refunded", actor, amount=amount, reason=reason)
    _undo_points(payment.bill)
    _tell(payment.bill)
    return row


def _undo_points(bill):
    from apps.engagement.services import undo

    total = Refund.objects.filter(payment__bill=bill).aggregate(n=Coalesce(Sum("amount"), ZERO))
    if bill.status == Bill.Status.PAID and total["n"]:
        undo(bill, refunded=total["n"], paid=paid(bill))


def refunded(payment):
    return payment.refunds.aggregate(total=Coalesce(Sum("amount"), ZERO))["total"]


# --- payments online -----------------------------------------------------------------------
# These talk to a payment company, which can be slow or down. So each step opens its own short
# transaction, and none is open while waiting for the company.


def offered_providers():
    """Online ways to pay that this restaurant has switched on."""
    simulated = get_provider("simulated")
    if BillingSettings.current().demo_payments and simulated.is_available():
        return [simulated]
    return []


def begin_online(participant, bill_id, *, provider_name, amount, request_key):
    """Note that someone wants to pay. Inside a transaction."""
    bill = lock_bill(bill_id, session_id=participant.session_id)
    earlier = bill.payments.filter(request_key=request_key).first()
    if earlier:
        return earlier
    _require_open(bill)
    provider = next((p for p in offered_providers() if p.name == provider_name), None)
    if provider is None:
        raise ValidationError({"provider": ["This way to pay is not available."]})
    now = timezone.now()
    reserved = bill.payments.filter(status__in=Payment.OPEN, expires_at__gt=now).aggregate(
        total=Coalesce(Sum("amount"), ZERO)
    )["total"]
    left = outstanding(bill) - reserved
    amount = left if amount is None else amount
    if amount <= 0 or amount > left:
        raise Conflict(
            f"Someone else is paying. {max(left, ZERO)} is left at the moment.", code="amount_taken"
        )
    payment = Payment.objects.create(
        restaurant_id=bill.restaurant_id,
        branch_id=bill.branch_id,
        bill=bill,
        method=Payment.Method.ONLINE,
        provider=provider.name,
        is_simulated=provider.is_simulated,
        amount=amount,
        currency=bill.currency,
        participant=participant,
        request_key=request_key,
        expires_at=now + ONLINE_WITHIN,
    )
    _event(payment, "created")
    return payment


def start_online(restaurant, payment_id):
    """Register the payment with the company. Returns the address where the customer pays."""
    from .tasks import RECHECK_AFTER, check_payment

    with tenant_context(restaurant.id):
        payment = Payment.objects.get(id=payment_id)
    if payment.status != Status.CREATED:
        raise Conflict("This payment has begun already.", code="payment_begun")
    started = get_provider(payment.provider).start(
        payment_id=payment.id,
        payee=restaurant.name,
        amount=payment.amount,
        currency=payment.currency,
        return_url=f"{settings.FRONTEND_URL}/r/{restaurant.slug}/payment/{payment.id}",
    )
    with tenant_context(restaurant.id):
        payment = Payment.objects.select_for_update().get(id=payment_id)
        if payment.status != Status.CREATED:
            raise Conflict("This payment has begun already.", code="payment_begun")
        payment.status, payment.provider_reference = Status.PENDING, started.reference
        payment.save()
        _event(payment, "started")
        check_payment.using(run_after=timezone.now() + RECHECK_AFTER[0]).enqueue(
            restaurant_id=str(restaurant.id), payment_id=str(payment.id)
        )
    return started.pay_url


def verify(restaurant_id, payment_id):
    """Ask the company what became of a payment, and act on its answer alone.

    Safe to call as often as one likes, by anyone and at the same time. Returns the status.
    """
    with tenant_context(restaurant_id):
        payment = Payment.objects.filter(id=payment_id).first()
    if payment is None:
        raise NotFound()
    if not _worth_asking(payment):
        return payment.status
    answer = get_provider(payment.provider).check(payment.provider_reference)
    with tenant_context(restaurant_id):
        # The bill first, like everywhere else, so two steps cannot wait for each other.
        bill = lock_bill(payment.bill_id)
        payment = Payment.objects.select_for_update().get(id=payment_id)
        if not _worth_asking(payment):
            return payment.status  # Someone else has just done the work.
        _settle(bill, payment, answer)
        return payment.status


def _worth_asking(payment):
    late = payment.status == Status.EXPIRED and payment.expires_at + LATE_FOR > timezone.now()
    return bool(payment.provider_reference) and (payment.status == Status.PENDING or late)


def _settle(bill, payment, answer):
    now = timezone.now()
    if answer.outcome == Outcome.PAID:
        if (answer.amount, answer.currency) != (payment.amount, payment.currency):
            logger.error("Payment %s: the provider reports another amount", payment.id)
            payment.status = Status.FAILED
            _event(payment, "mismatch", amount=answer.amount, currency=answer.currency)
        else:
            payment.status, payment.verified_at = Status.VERIFIED, now
            _event(payment, "verified")
    elif answer.outcome == Outcome.REFUSED:
        payment.status = Status.FAILED
        _event(payment, "failed")
    elif payment.status == Status.PENDING and payment.expires_at <= now:
        payment.status = Status.EXPIRED
        _event(payment, "expired")
    else:
        return
    payment.save()
    if payment.status == Status.VERIFIED:
        _finish_if_paid(bill)
    _tell(bill)
