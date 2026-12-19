"""What an export contains.

Every tenant table must be listed here, either to be exported or with a reason why not.
tests/test_exports.py fails if a new one is missing, so none can be forgotten.
"""

import io
import json
import zipfile

from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.access.models import (
    BranchAssignment,
    Membership,
    OwnershipChange,
    PermissionOverride,
    Role,
    RolePermission,
)
from apps.audit.models import AuditLog
from apps.billing.models import (
    Bill,
    BillingSettings,
    BillLine,
    BillReduction,
    Coupon,
    Discount,
    Payment,
    PaymentEvent,
    Refund,
)
from apps.engagement.models import (
    Complaint,
    LoyaltyEntry,
    LoyaltyProgram,
    Reservation,
    Review,
)
from apps.inventory.models import (
    Ingredient,
    Purchase,
    PurchaseLine,
    RecipeLine,
    StockLevel,
    StockMovement,
    Supplier,
)
from apps.menu.models import BranchMenuItem, MenuCategory, MenuItem, Option, OptionGroup
from apps.messaging.models import (
    ChatbotRule,
    ChatSettings,
    Conversation,
    ConversationMessage,
    TeamMessage,
)
from apps.orders.models import (
    Customer,
    Order,
    OrderEvent,
    OrderItem,
    OrderItemOption,
    TableSession,
    WaiterCall,
)
from apps.support.models import AccessGrant, SupportMessage, SupportTicket
from apps.tables.models import DiningTable, Floor, FloorLayout
from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import Branch, Restaurant, RestaurantProfile
from apps.website.models import Site, SiteImage
from apps.workforce.models import (
    Expense,
    Salary,
    SalaryPayment,
    Shift,
    ShiftReport,
    Task,
)

# Fields are named one by one, so a new column is not exported by accident.
EXPORTED = {
    "branches": (
        Branch,
        [
            "id",
            "name",
            "address",
            "phone",
            "timezone",
            "opening_hours",
            "latitude",
            "longitude",
            "accepts_pickup",
            "day_starts_at",
            "is_active",
            "created_at",
        ],
    ),
    "profile": (RestaurantProfile, ["id", "description", "phone", "email"]),
    "menu_categories": (MenuCategory, ["id", "name", "position", "is_archived"]),
    "menu_items": (
        MenuItem,
        ["id", "category_id", "name", "description", "price", "position", "is_archived"],
    ),
    "option_groups": (OptionGroup, ["id", "item_id", "name", "min_choices", "max_choices"]),
    "options": (Option, ["id", "group_id", "name", "price_change"]),
    "branch_menu_items": (
        BranchMenuItem,
        ["id", "branch_id", "item_id", "is_available", "price_override"],
    ),
    "floors": (Floor, ["id", "branch_id", "name", "position"]),
    "floor_plans": (
        FloorLayout,
        ["id", "floor_id", "name", "width", "depth", "objects_on_it", "is_active"],
    ),
    "website": (Site, ["id", "brand_color", "accent_color", "font", "sections"]),
    "website_pictures": (SiteImage, ["id", "path", "created_at"]),
    "tables": (
        DiningTable,
        ["id", "branch_id", "floor_id", "label", "seats", "cleaning_status", "is_archived"],
    ),
    "members": (
        Membership,
        [
            "id",
            "user__full_name",
            "user__email",
            "invited_email",
            "is_owner",
            "status",
            "created_at",
        ],
    ),
    "roles": (Role, ["id", "name", "tier", "created_at"]),
    "role_permissions": (RolePermission, ["role_id", "permission", "can_delegate"]),
    "member_roles": (BranchAssignment, ["membership_id", "role_id", "branch_id"]),
    "member_exceptions": (
        PermissionOverride,
        ["membership_id", "branch_id", "permission", "effect", "set_by_owner"],
    ),
    "ownership_changes": (
        OwnershipChange,
        ["id", "kind", "status", "requested_by_id", "target_id", "created_at"],
    ),
    "customers": (Customer, ["id", "user__full_name", "user__email", "created_at"]),
    "visits": (
        TableSession,
        [
            "id",
            "branch_id",
            "kind",
            "table_id",
            "waiter_id",
            "contact_name",
            "contact_phone",
            "opened_at",
            "closed_at",
        ],
    ),
    "orders": (
        Order,
        [
            "id",
            "branch_id",
            "session_id",
            "business_day",
            "number",
            "status",
            "priority",
            "note",
            "member_id",
            "placed_at",
            "started_at",
            "ready_at",
            "served_at",
        ],
    ),
    "order_items": (
        OrderItem,
        [
            "id",
            "order_id",
            "item_id",
            "name",
            "unit_price",
            "quantity",
            "note",
            "status",
            "cancel_reason",
        ],
    ),
    "order_item_options": (OrderItemOption, ["id", "order_item_id", "name", "price_change"]),
    "order_events": (OrderEvent, ["id", "order_id", "type", "actor_id", "data", "created_at"]),
    "waiter_calls": (
        WaiterCall,
        ["id", "branch_id", "session_id", "reason", "created_at", "handled_at", "handled_by_id"],
    ),
    "billing_settings": (
        BillingSettings,
        [
            "id",
            "tax_name",
            "tax_rate",
            "prices_include_tax",
            "service_charge_rate",
            "legal_name",
            "tax_number",
            "footer",
        ],
    ),
    "discounts": (Discount, ["id", "name", "kind", "value", "is_archived"]),
    "coupons": (
        Coupon,
        [
            "id",
            "code",
            "name",
            "kind",
            "value",
            "minimum",
            "valid_from",
            "valid_until",
            "usage_limit",
            "is_archived",
        ],
    ),
    "bills": (
        Bill,
        [
            "id",
            "branch_id",
            "session_id",
            "number",
            "business_day",
            "status",
            "currency",
            "subtotal",
            "discount",
            "service_charge",
            "tax",
            "total",
            "service_charge_rate",
            "tax_name",
            "tax_rate",
            "prices_include_tax",
            "created_at",
            "paid_at",
            "void_reason",
        ],
    ),
    "bill_lines": (BillLine, ["id", "bill_id", "order_item_id", "quantity", "amount"]),
    "bill_reductions": (
        BillReduction,
        ["id", "bill_id", "name", "kind", "value", "amount", "applied_by_id"],
    ),
    "payments": (
        Payment,
        [
            "id",
            "bill_id",
            "method",
            "provider",
            "is_simulated",
            "amount",
            "tendered",
            "currency",
            "status",
            "provider_reference",
            "member_id",
            "created_at",
            "verified_at",
        ],
    ),
    "payment_events": (PaymentEvent, ["id", "payment_id", "type", "data", "created_at"]),
    "refunds": (Refund, ["id", "payment_id", "amount", "reason", "approved_by_id", "created_at"]),
    "ingredients": (Ingredient, ["id", "name", "unit", "is_archived"]),
    "recipes": (RecipeLine, ["id", "item_id", "option_id", "ingredient_id", "quantity"]),
    "stock": (StockLevel, ["id", "branch_id", "ingredient_id", "quantity", "low_stock_at"]),
    "stock_movements": (
        StockMovement,
        [
            "id",
            "branch_id",
            "ingredient_id",
            "change",
            "balance",
            "reason",
            "order_item_id",
            "purchase_id",
            "note",
            "actor_id",
            "created_at",
        ],
    ),
    "suppliers": (
        Supplier,
        ["id", "name", "contact_name", "phone", "email", "note", "is_archived"],
    ),
    "purchases": (
        Purchase,
        [
            "id",
            "branch_id",
            "supplier_id",
            "status",
            "reference",
            "total",
            "note",
            "created_by_id",
            "created_at",
            "received_at",
        ],
    ),
    "purchase_lines": (
        PurchaseLine,
        ["id", "purchase_id", "ingredient_id", "quantity", "unit_cost"],
    ),
    "shifts": (
        Shift,
        [
            "id",
            "branch_id",
            "member_id",
            "starts_at",
            "ends_at",
            "note",
            "clocked_in_at",
            "clocked_out_at",
        ],
    ),
    "tasks": (
        Task,
        ["id", "branch_id", "title", "note", "assigned_to_id", "due_at", "done_at", "done_by_id"],
    ),
    "expenses": (
        Expense,
        [
            "id",
            "branch_id",
            "category",
            "amount",
            "spent_on",
            "note",
            "from_till",
            "recorded_by_id",
        ],
    ),
    "shift_reports": (
        ShiftReport,
        [
            "id",
            "branch_id",
            "business_day",
            "opening_cash",
            "expected_cash",
            "counted_cash",
            "note",
            "figures",
            "submitted_by_id",
            "submitted_at",
        ],
    ),
    "salaries": (Salary, ["id", "member_id", "amount", "period", "starts_on"]),
    "salary_payments": (
        SalaryPayment,
        ["id", "member_id", "amount", "period_start", "period_end", "paid_on", "note"],
    ),
    "reservations": (
        Reservation,
        [
            "id",
            "branch_id",
            "customer_id",
            "table_id",
            "name",
            "phone",
            "party_size",
            "starts_at",
            "ends_at",
            "status",
            "note",
            "answer",
            "created_at",
        ],
    ),
    "reviews": (
        Review,
        [
            "id",
            "branch_id",
            "session_id",
            "customer_id",
            "rating",
            "comment",
            "is_hidden",
            "reply",
            "created_at",
        ],
    ),
    "complaints": (
        Complaint,
        [
            "id",
            "branch_id",
            "customer_id",
            "session_id",
            "name",
            "body",
            "status",
            "assigned_to_id",
            "resolution",
            "created_at",
            "resolved_at",
        ],
    ),
    "loyalty_program": (
        LoyaltyProgram,
        ["id", "is_active", "points_per_100", "point_value", "minimum_points"],
    ),
    "loyalty_entries": (
        LoyaltyEntry,
        ["id", "customer_id", "points", "reason", "bill_id", "note", "created_at"],
    ),
    "conversations": (
        Conversation,
        [
            "id",
            "branch_id",
            "customer_id",
            "handler",
            "assigned_to_id",
            "created_at",
            "closed_at",
        ],
    ),
    "conversation_messages": (
        ConversationMessage,
        ["id", "conversation_id", "sender", "member_id", "body", "created_at"],
    ),
    "chat_settings": (ChatSettings, ["id", "is_enabled", "welcome", "closing_message"]),
    "chatbot_rules": (ChatbotRule, ["id", "keywords", "answer_type", "answer", "position"]),
    "team_messages": (TeamMessage, ["id", "branch_id", "member_id", "body", "created_at"]),
    "support_tickets": (SupportTicket, ["id", "subject", "status", "opened_by_id", "created_at"]),
    "support_messages": (
        SupportMessage,
        ["id", "ticket_id", "author__full_name", "from_platform", "body", "created_at"],
    ),
    "support_access": (
        AccessGrant,
        [
            "id",
            "ticket_id",
            "staff__user__full_name",
            "areas",
            "hours",
            "reason",
            "status",
            "approved_by_id",
            "issued_by_platform",
            "created_at",
            "expires_at",
        ],
    ),
}
NOT_EXPORTED = {
    "notifications_notification": "Short notices about things that are exported themselves.",
    "billing_billcounter": "Only counts. The bills have their numbers.",
    "orders_sessionparticipant": "Names that guests made up for one evening.",
    "orders_cartitem": "Never ordered.",
    "orders_ordercounter": "Only counts. The orders have their numbers.",
    "orders_idempotencykey": "Technical, and deleted after a day.",
    "exports_dataexport": "Holds the keys of export files.",
    "tables_tableqr": "Holds the codes that let someone order at a table.",
}
AUDIT_FIELDS = ["created_at", "action", "actor__full_name", "target_type", "target_id", "details"]


class WrongRestaurantError(RuntimeError):
    """A row of another restaurant was about to be exported."""


def _rows(queryset, fields):
    """Read rows, and check each one once more before it leaves the database layer."""
    expected = current_restaurant_id()
    rows = []
    for row in queryset.order_by("id").values(*fields, "restaurant_id").iterator():
        if row.pop("restaurant_id") != expected:
            raise WrongRestaurantError
        rows.append(row)
    return rows


def build_archive():
    """Return a ZIP file with everything the current restaurant owns."""
    restaurant = Restaurant.objects.values(
        "id", "name", "slug", "status", "currency", "created_at"
    ).get(id=current_restaurant_id())
    files = {"restaurant": restaurant}
    for name, (model, fields) in EXPORTED.items():
        files[name] = _rows(model.objects.all(), fields)
    # PostgreSQL shows only this restaurant's own events here.
    files["audit_log"] = _rows(AuditLog.objects.all(), AUDIT_FIELDS)
    files["about"] = {
        "restaurant_id": restaurant["id"],
        "created_at": timezone.now(),
        "format_version": 1,
        "rows": {name: len(rows) for name, rows in files.items() if isinstance(rows, list)},
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            text = json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
            archive.writestr(f"{name}.json", text)
    return buffer.getvalue()
