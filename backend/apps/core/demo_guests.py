"""Sample guests: what they thought, reserved and asked. Part of the seed_demo command."""

import random
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AnonymousUser
from django.utils import timezone

from apps.access.models import Membership
from apps.accounts.models import User
from apps.billing.models import Bill
from apps.engagement.models import Complaint, LoyaltyEntry, LoyaltyProgram, Reservation, Review
from apps.engagement.services import STAY, earn
from apps.messaging import services as messaging
from apps.messaging.models import ChatbotRule, Conversation, TeamMessage
from apps.orders.models import Customer, Order, OrderItem, SessionParticipant, TableSession
from apps.orders.services import hash_token
from apps.support import services as support
from apps.support.models import SupportTicket
from apps.tables.models import DiningTable

from .demo_data import (
    CHAT_RULES,
    COMPLAINTS,
    GUEST_QUESTIONS,
    GUESTS,
    RESERVATIONS,
    REVIEWS,
    TEAM_MESSAGES,
)


def member_of(people, name):
    return Membership.objects.get(user=people[name], status=Membership.Status.ACTIVE)


def create_guests():
    """Guests who have written reviews. They have no password, so nobody can sign in as them."""
    found = []
    for number, name in enumerate(GUESTS, start=1):
        email = f"guest{number}@demo.test"
        found.append(
            User.objects.filter(email=email).first()
            or User.objects.create_user(email, full_name=name)
        )
    return found


def join(visit, user):
    """As if this person had sat there with their account, and ordered everything."""
    owner = {"restaurant_id": visit.restaurant_id, "branch_id": visit.branch_id}
    customer, _ = Customer.objects.get_or_create(restaurant_id=visit.restaurant_id, user=user)
    person = SessionParticipant.objects.create(
        **owner,
        session=visit,
        customer=customer,
        display_name=user.full_name.split()[0],
        token_hash=hash_token(secrets.token_urlsafe(32)),
    )
    Order.objects.filter(session=visit).update(participant=person)
    OrderItem.objects.filter(order__session=visit).update(participant=person)
    for bill in Bill.objects.filter(session=visit, status=Bill.Status.PAID):
        earn(bill)
    return customer


def finished_visits(branch, count):
    """The latest visits that nobody with an account has claimed yet."""
    return list(
        TableSession.objects.filter(
            branch=branch, closed_at__isnull=False, participants=None, orders__status="completed"
        )
        .distinct()
        .order_by("-opened_at")[:count]
    )


def create_reviews(restaurant, branches, guests, *, place):
    if Review.objects.exists():
        return
    dice = random.Random(restaurant.slug)  # noqa: S311 - sample data, not a secret.
    # The list begins with the best, so some restaurants are a little better than others.
    pool = REVIEWS[: len(REVIEWS) - 2 * (place % 3)]
    for branch in branches:
        visits = finished_visits(branch, 60)
        count = min(len(visits), len(guests), len(pool), dice.randint(6, 10))
        chosen = zip(
            dice.sample(visits, count),
            dice.sample(guests, count),
            dice.sample(pool, count),
            strict=True,
        )
        for visit, guest, (rating, comment, reply) in chosen:
            written = min(visit.closed_at + timedelta(hours=dice.randint(1, 30)), timezone.now())
            review = Review.objects.create(
                restaurant=restaurant,
                branch=branch,
                session=visit,
                customer=join(visit, guest),
                rating=rating,
                comment=comment,
                reply=reply,
                replied_at=written + timedelta(hours=3) if reply else None,
            )
            Review.objects.filter(id=review.id).update(created_at=written)


def create_program():
    """Before the reviews, so that the visits of their authors earn points."""
    program = LoyaltyProgram.current()
    if not program.is_active:
        program.is_active, program.points_per_100 = True, 2
        program.save()


def create_requests(restaurant, branch, people, guests):
    """What is waiting for the staff of the main restaurant today."""
    here = {"restaurant": restaurant, "branch": branch}
    customer, new = Customer.objects.get_or_create(restaurant=restaurant, user=people["Customer"])
    if new or not LoyaltyEntry.objects.filter(customer=customer).exists():
        for visit in finished_visits(branch, 3):
            join(visit, people["Customer"])
        LoyaltyEntry.objects.create(
            restaurant=restaurant, customer=customer, points=150, reason="adjusted", note="Welcome"
        )
    if not Reservation.objects.exists():
        create_reservations(here, customer)
    if not Complaint.objects.exists():
        for (body, status, resolution), visit, guest in zip(
            COMPLAINTS, finished_visits(branch, len(COMPLAINTS)), guests, strict=False
        ):
            Complaint.objects.create(
                **here,
                customer=join(visit, guest),
                session=visit,
                body=body,
                status=status,
                resolution=resolution,
                resolved_at=timezone.now() if resolution else None,
            )


def create_reservations(here, customer):
    branch = here["branch"]
    today, zone = branch.business_day(), ZoneInfo(branch.timezone)
    free = list(DiningTable.objects.filter(branch=branch, is_archived=False).order_by("seats"))
    for name, phone, people, ahead, hour, status, note in RESERVATIONS:
        day = today + timedelta(days=ahead)
        starts = datetime(day.year, day.month, day.day, hour, tzinfo=zone)
        table = None
        if status == Reservation.Status.CONFIRMED:
            table = next((entry for entry in free if entry.seats >= people), None)
            if table:
                free.remove(table)
        Reservation.objects.create(
            **here,
            # The first one belongs to the customer one can sign in as.
            customer=customer if name is None else None,
            name=name or customer.user.full_name,
            phone=phone,
            party_size=people,
            starts_at=starts,
            ends_at=starts + STAY,
            status=status,
            note=note,
            table=table,
        )


def create_messages(restaurant, branch, people):
    if not ChatbotRule.objects.exists():
        ChatbotRule.objects.bulk_create(
            ChatbotRule(restaurant=restaurant, keywords=words, answer=answer, position=position)
            for position, (words, answer) in enumerate(CHAT_RULES)
        )
    if not Conversation.objects.exists():
        conversation, _ = messaging.begin(branch, AnonymousUser())
        for question in GUEST_QUESTIONS:
            messaging.customer_writes(conversation, question)
    if not TeamMessage.objects.exists():
        for name, body in TEAM_MESSAGES:
            TeamMessage.objects.create(
                restaurant=restaurant, member=member_of(people, name), body=body
            )
    if not SupportTicket.objects.exists():
        support.open_ticket(
            restaurant.id,
            subject="Printing QR codes on A5 paper",
            body="The codes come out very small on our printer. Is there a setting for the size?",
            author=people["Owner"],
            member=member_of(people, "Owner"),
        )
