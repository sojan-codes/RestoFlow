"""What can be allowed inside a restaurant.

The names are fixed in code. Which of them a role contains is up to each restaurant. Code
checks a permission, never the name of a role, so custom roles work everywhere.
"""

from enum import StrEnum


class Permission(StrEnum):
    RESTAURANT_SETTINGS = "restaurant.settings"
    BRANCH_MANAGE = "branch.manage"
    PAYMENT_PROVIDER_MANAGE = "payment_provider.manage"
    OWNERSHIP_MANAGE = "ownership.manage"
    DATA_EXPORT = "data.export"
    AUDIT_VIEW = "audit.view"
    SUPPORT_REQUEST = "support.request"

    STAFF_VIEW = "staff.view"
    STAFF_MANAGE = "staff.manage"
    ROLE_MANAGE = "role.manage"
    SHIFT_MANAGE = "shift.manage"
    TASK_MANAGE = "task.manage"
    SALARY_MANAGE = "salary.manage"

    MENU_EDIT = "menu.edit"
    MENU_AVAILABILITY = "menu.availability"

    TABLE_VIEW = "table.view"
    TABLE_MANAGE = "table.manage"
    TABLE_STATUS = "table.status"
    FLOOR_EDIT = "floor.edit"

    ORDER_VIEW = "order.view"
    ORDER_CREATE = "order.create"
    ORDER_UPDATE = "order.update"
    ORDER_PRIORITIZE = "order.prioritize"
    ORDER_CANCEL = "order.cancel"
    ORDER_ASSIGN = "order.assign"
    ORDER_TRANSFER = "order.transfer"

    KITCHEN_VIEW = "kitchen.view"
    KITCHEN_UPDATE = "kitchen.update"

    BILL_VIEW = "bill.view"
    BILL_MANAGE = "bill.manage"
    PAYMENT_RECORD = "payment.record"
    REFUND_CREATE = "refund.create"
    DISCOUNT_APPLY = "discount.apply"
    DISCOUNT_MANAGE = "discount.manage"

    STOCK_VIEW = "stock.view"
    STOCK_ADJUST = "stock.adjust"
    SUPPLIER_MANAGE = "supplier.manage"
    PURCHASE_MANAGE = "purchase.manage"

    RESERVATION_MANAGE = "reservation.manage"
    COMPLAINT_MANAGE = "complaint.manage"
    REVIEW_MANAGE = "review.manage"
    CONVERSATION_HANDLE = "conversation.handle"
    CONVERSATION_TAKEOVER = "conversation.takeover"
    LOYALTY_MANAGE = "loyalty.manage"

    SITE_EDIT = "site.edit"

    EXPENSE_MANAGE = "expense.manage"
    REPORT_SHIFT = "report.shift"
    REPORT_FINANCE = "report.finance"
    REPORT_STAFF = "report.staff"


P = Permission

# No role can contain these.
OWNER_ONLY = frozenset(
    {
        P.RESTAURANT_SETTINGS,
        P.BRANCH_MANAGE,
        P.PAYMENT_PROVIDER_MANAGE,
        P.OWNERSHIP_MANAGE,
        P.DATA_EXPORT,
    }
)
# Only manager roles can. Otherwise two employees could change each other's access.
MANAGER_ONLY = frozenset({P.STAFF_MANAGE, P.ROLE_MANAGE, P.AUDIT_VIEW})

ALLOWED_IN = {
    "manager": frozenset(P) - OWNER_ONLY,
    "employee": frozenset(P) - OWNER_ONLY - MANAGER_ONLY,
}

# Copied into every new restaurant. The owner can then change or remove them.
DEFAULT_EMPLOYEE_ROLES = {
    "Waiter": {
        P.TABLE_VIEW,
        P.TABLE_STATUS,
        P.ORDER_VIEW,
        P.ORDER_CREATE,
        P.ORDER_UPDATE,
        P.BILL_VIEW,
    },
    "Cashier": {P.ORDER_VIEW, P.BILL_VIEW, P.BILL_MANAGE, P.PAYMENT_RECORD, P.DISCOUNT_APPLY},
    "Chef": {P.KITCHEN_VIEW, P.KITCHEN_UPDATE, P.MENU_AVAILABILITY, P.STOCK_VIEW},
    "Kitchen staff": {P.KITCHEN_VIEW, P.KITCHEN_UPDATE},
    "Receptionist": {P.TABLE_VIEW, P.TABLE_STATUS, P.RESERVATION_MANAGE, P.ORDER_VIEW},
}
DEFAULT_MANAGER_ROLE = "Manager"
DEFAULT_MANAGER_PERMISSIONS = ALLOWED_IN["manager"] - {
    P.AUDIT_VIEW,
    P.SALARY_MANAGE,
    P.REPORT_FINANCE,
    P.DISCOUNT_MANAGE,
    P.LOYALTY_MANAGE,
}
# Just enough for a manager to hand out the employee roles above.
DEFAULT_MANAGER_MAY_GIVE = frozenset().union(*DEFAULT_EMPLOYEE_ROLES.values())


def create_default_roles(role_model, role_permission_model, restaurant_id):
    """Takes the models as arguments so that a migration can use it too."""

    def create(name, tier, permissions, may_give=frozenset()):
        role = role_model.objects.create(restaurant_id=restaurant_id, name=name, tier=tier)
        role_permission_model.objects.bulk_create(
            role_permission_model(
                restaurant_id=restaurant_id,
                role=role,
                permission=str(permission),
                can_delegate=permission in may_give,
            )
            for permission in sorted(permissions)
        )

    create(DEFAULT_MANAGER_ROLE, "manager", DEFAULT_MANAGER_PERMISSIONS, DEFAULT_MANAGER_MAY_GIVE)
    for name, permissions in DEFAULT_EMPLOYEE_ROLES.items():
        create(name, "employee", permissions)
