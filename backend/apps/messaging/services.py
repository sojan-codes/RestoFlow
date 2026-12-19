"""Conversations with visitors, and the staff's own chat."""

import secrets

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access.permissions import Permission
from apps.core import live
from apps.core.errors import Conflict
from apps.notifications.services import notify
from apps.orders.models import Customer
from apps.orders.services import hash_token

from . import bot
from .models import ChatSettings, Conversation, ConversationMessage

Handler = Conversation.Handler
Sender = ConversationMessage.Sender


def find(token, user):
    """The visitor's conversation, open or closed, or None."""
    if not token:
        return None
    found = (
        Conversation.objects.select_related("branch", "customer", "assigned_to__user")
        .filter(token_hash=hash_token(token))
        .first()
    )
    # On a shared computer, the next person must not read what someone with an account wrote.
    if found and found.customer and found.customer.user_id != user.pk:
        return None
    return found


def begin(branch, user):
    token = secrets.token_urlsafe(32)
    customer = None
    if user.is_authenticated:
        customer, _ = Customer.objects.get_or_create(restaurant_id=branch.restaurant_id, user=user)
    conversation = Conversation.objects.create(
        restaurant_id=branch.restaurant_id,
        branch=branch,
        customer=customer,
        token_hash=hash_token(token),
    )
    return conversation, token


def lock(conversation):
    return (
        Conversation.objects.select_for_update(of=("self",))
        .select_related("branch__restaurant", "assigned_to__user", "customer__user")
        .get(id=conversation.id)
    )


def _announce(conversation):
    """To the staff who may answer, and to the visitor."""
    groups = [
        live.branch_group(conversation.branch_id, live.CHAT),
        live.conversation_group(conversation.id),
    ]
    live.tell(groups, "conversation.updated", id=str(conversation.id))


def _write(conversation, sender, body, member=None):
    ConversationMessage.objects.create(
        restaurant_id=conversation.restaurant_id,
        branch_id=conversation.branch_id,
        conversation=conversation,
        sender=sender,
        member=member,
        body=body,
    )
    conversation.last_message_at = timezone.now()
    conversation.save()
    _announce(conversation)


def require_open(conversation):
    if conversation.closed_at:
        raise Conflict("This conversation has ended.", code="conversation_closed")


def customer_writes(conversation, body):
    """The conversation must be locked."""
    require_open(conversation)
    _write(conversation, Sender.CUSTOMER, body)
    if conversation.handler != Handler.BOT:
        return
    reply = bot.reply_to(conversation.branch, body)
    if reply.wants_person:
        ask_for_person(conversation)
    else:
        _write(conversation, Sender.BOT, reply.body)


def ask_for_person(conversation):
    require_open(conversation)
    if conversation.handler != Handler.BOT:
        return
    conversation.handler = Handler.WAITING
    _write(conversation, Sender.BOT, bot.HANDED_OVER)
    notify(
        conversation.branch,
        Permission.CONVERSATION_HANDLE,
        "conversation.waiting",
        branch=conversation.branch.name,
        conversation_id=str(conversation.id),
    )


def take(conversation, access):
    """Answer it oneself. Interrupting the chatbot or a colleague needs one more permission."""
    require_open(conversation)
    member = access.membership
    if conversation.assigned_to_id == member.id:
        return
    if conversation.handler != Handler.WAITING and not access.has(
        Permission.CONVERSATION_TAKEOVER, conversation.branch_id
    ):
        raise PermissionDenied("Only someone who may take over conversations can do this.")
    conversation.handler, conversation.assigned_to = Handler.PERSON, member
    conversation.save()
    _announce(conversation)


def staff_writes(conversation, access, body):
    take(conversation, access)
    _write(conversation, Sender.STAFF, body, access.membership)


def close(conversation, access):
    """The history stays. The visitor sees the closing message."""
    take(conversation, access)
    if text := ChatSettings.current().closing_message:
        _write(conversation, Sender.BOT, text)
    conversation.closed_at = timezone.now()
    conversation.save()
    _announce(conversation)
