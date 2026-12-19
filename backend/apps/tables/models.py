import secrets

from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from apps.tenancy.models import BranchModel


class Floor(BranchModel):
    """A part of a branch with its own tables, such as the terrace."""

    name = models.CharField(max_length=100)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint("branch", Lower("name"), name="floor_name_unique"),
        ]


class DiningTable(BranchModel):
    class Cleaning(models.TextChoices):
        CLEAN = "clean"
        NEEDED = "needed"
        CLEANING = "cleaning"

    floor = models.ForeignKey(
        Floor, on_delete=models.PROTECT, related_name="tables", db_constraint=False
    )
    label = models.CharField(max_length=30)
    seats = models.PositiveSmallIntegerField(default=4)
    cleaning_status = models.CharField(
        max_length=20, choices=Cleaning.choices, default=Cleaning.CLEAN
    )
    is_archived = models.BooleanField(default=False)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                "branch",
                Lower("label"),
                condition=models.Q(is_archived=False),
                name="table_label_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(cleaning_status__in=["clean", "needed", "cleaning"]),
                name="table_cleaning_valid",
            ),
        ]


def new_token():
    return secrets.token_urlsafe(16)


class TableQr(BranchModel):
    """The code printed on a table. Replacing it makes the old one useless.

    The token is stored as it is, unlike a password, so that the same code can be printed
    again. Anyone at the table can read it anyway, and it allows nothing but ordering there.
    """

    table = models.ForeignKey(
        DiningTable, on_delete=models.CASCADE, related_name="codes", db_constraint=False
    )
    token = models.CharField(max_length=40, unique=True, default=new_token)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["table"], condition=models.Q(revoked_at=None), name="table_one_active_code"
            ),
        ]

    @classmethod
    def for_table(cls, table):
        return cls.objects.get_or_create(
            restaurant_id=table.restaurant_id,
            branch_id=table.branch_id,
            table=table,
            revoked_at=None,
        )[0]

    @classmethod
    def replace(cls, table):
        cls.objects.filter(table=table, revoked_at=None).update(revoked_at=timezone.now())
        return cls.for_table(table)

    @classmethod
    def find(cls, token):
        """The active code at a table in use, or None."""
        return (
            cls.objects.select_related("table", "branch")
            .filter(
                token=token,
                revoked_at=None,
                table__is_archived=False,
                branch__is_active=True,
            )
            .first()
        )


class FloorLayout(BranchModel):
    """Where things stand on a floor. A floor can have several, and shows the active one.

    The objects are JSON, because nothing else refers to walls or plants. A table among them
    names its DiningTable. Measures are whole centimetres, and x and y are an object's middle.
    """

    floor = models.ForeignKey(
        Floor, on_delete=models.CASCADE, related_name="layouts", db_constraint=False
    )
    name = models.CharField(max_length=60)
    width = models.PositiveIntegerField(default=1200)
    depth = models.PositiveIntegerField(default=800)
    objects_on_it = models.JSONField(default=list)
    is_active = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)  # Goes up with every change.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint("floor", Lower("name"), name="layout_name_unique"),
            models.UniqueConstraint(
                fields=["floor"], condition=models.Q(is_active=True), name="layout_one_active"
            ),
        ]
