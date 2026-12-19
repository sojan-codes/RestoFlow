from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.access.models import Membership
from apps.orders.models import Customer
from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import Branch, BranchModel, TenantModel


class Conversation(BranchModel):
    """A visitor of the public page talking to the chatbot, and then maybe to a person.

    A visitor is known by a secret in a cookie. If they were signed in, the conversation also
    belongs to their account, and the cookie alone does not open it.
    """

    class Handler(models.TextChoices):
        BOT = "bot"
        WAITING = "waiting"  # They asked for a person, and nobody has answered yet.
        PERSON = "person"

    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    token_hash = models.CharField(max_length=64, unique=True)
    handler = models.CharField(max_length=20, choices=Handler.choices, default=Handler.BOT)
    assigned_to = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=~models.Q(handler="person") | models.Q(assigned_to__isnull=False),
                name="conversation_person_named",
            ),
        ]
        indexes = [models.Index(fields=["branch", "-last_message_at"], name="conversation_by_time")]


class ConversationMessage(BranchModel):
    append_only = True

    class Sender(models.TextChoices):
        CUSTOMER = "customer"
        BOT = "bot"
        STAFF = "staff"

    conversation = models.ForeignKey(
        Conversation, on_delete=models.PROTECT, related_name="messages", db_constraint=False
    )
    sender = models.CharField(max_length=20, choices=Sender.choices)
    member = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)


class ChatSettings(TenantModel):
    """One row, made when first needed."""

    is_enabled = models.BooleanField(default=True)
    welcome = models.CharField(
        max_length=300, default="Hello! Ask me about our opening hours, dishes or a table."
    )
    closing_message = models.CharField(
        max_length=300, default="Thank you for writing to us. We hope to see you soon!"
    )

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant"], name="chat_settings_once"),
        ]

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(restaurant_id=current_restaurant_id())[0]


class ChatbotRule(TenantModel):
    """What the chatbot says when it reads one of these words. Comes before what it knows."""

    class Answer(models.TextChoices):
        TEXT = "text"  # The text below. The others use the restaurant's own data.
        HOURS = "hours"
        PLACE = "place"
        MENU = "menu"
        RESERVATION = "reservation"
        PERSON = "person"

    keywords = ArrayField(models.CharField(max_length=60), size=20)
    answer_type = models.CharField(max_length=20, choices=Answer.choices, default=Answer.TEXT)
    answer = models.TextField(max_length=1000, blank=True)
    position = models.PositiveSmallIntegerField(default=0)


class TeamMessage(TenantModel):
    """Staff talking to each other. Never in the same table as what customers read."""

    append_only = True

    # Empty for the room everyone is in.
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    member = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        indexes = [models.Index(fields=["restaurant", "branch", "-id"], name="team_message_room")]
