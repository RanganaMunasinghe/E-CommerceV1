"""Creates the two staff groups (see docs/ARCHITECTURE.md, "Staff dashboard
and roles"). Shop Manager gets Django's built-in model permissions for every
app except accounts (so a manager account cannot grant itself more access
through the groups/permissions UI); Staff gets permissions on orders and
stock only. The dashboard and admin API enforce the real rules themselves
(see apps/accounts/roles.py); these Django permissions only keep Django
admin's own screens consistent with the same roles.
"""

from django.db import migrations

SHOP_MANAGER = "Shop Manager"
STAFF = "Staff"

# Apps whose add/change/delete/view permissions Shop Manager receives.
MANAGER_APPS = ["catalog", "orders", "cart", "core"]
# Apps whose permissions Staff receives: orders and stock (stock lives on catalog.Product/StockMovement).
STAFF_APPS = ["orders", "catalog"]


def create_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")

    manager_group, _ = Group.objects.get_or_create(name=SHOP_MANAGER)
    manager_permissions = Permission.objects.filter(content_type__app_label__in=MANAGER_APPS)
    manager_group.permissions.set(manager_permissions)

    staff_group, _ = Group.objects.get_or_create(name=STAFF)
    staff_permissions = Permission.objects.filter(content_type__app_label__in=STAFF_APPS)
    staff_group.permissions.set(staff_permissions)


def remove_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name__in=[SHOP_MANAGER, STAFF]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_apikey"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("catalog", "0002_product_featured_and_image_limits"),
        ("orders", "0002_address_is_default_alter_stockmovement_reason"),
        ("cart", "0001_initial"),
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_groups, remove_groups),
    ]
