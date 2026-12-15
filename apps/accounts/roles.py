"""Staff role checks shared by the dashboard and the admin API.

Exactly two groups exist (see docs/ARCHITECTURE.md, "Staff dashboard and
roles"): Shop Manager has everything; Staff has orders, stock and view-only
payment review. A superuser always counts as a Shop Manager so the project
owner is never locked out by a missing group membership.
"""

SHOP_MANAGER = "Shop Manager"
STAFF = "Staff"


def is_shop_manager(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (user.is_superuser or user.groups.filter(name=SHOP_MANAGER).exists())
    )


def is_staff_group(user):
    """True for Shop Manager or Staff: anyone allowed into the dashboard at all."""
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (user.is_superuser or user.groups.filter(name__in=[SHOP_MANAGER, STAFF]).exists())
    )
