"""Gives the two staff groups their Django permissions on a fresh database.

0003 created the groups but assigned permissions with a query. Django only
creates Permission rows in its post_migrate signal, after *all* migrations
have run, so on a fresh database that query found nothing and both groups
stayed empty (an existing database that had already been migrated once was
fine). This migration creates the permissions first, then assigns them with
the same app lists as 0003. It is idempotent and safe on any database.
"""

from django.contrib.auth.management import create_permissions
from django.db import migrations

SHOP_MANAGER = "Shop Manager"
STAFF = "Staff"

# Same lists as 0003: Shop Manager gets every app except accounts (so it cannot
# grant itself more through the groups screen); Staff gets orders and stock.
MANAGER_APPS = ["catalog", "orders", "cart", "core"]
STAFF_APPS = ["orders", "catalog"]


def assign_permissions(apps, schema_editor):
    # create_permissions skips an app whose models_module is None, which is
    # always the case for the historical app registry used in migrations.
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for name, app_labels in ((SHOP_MANAGER, MANAGER_APPS), (STAFF, STAFF_APPS)):
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(Permission.objects.filter(content_type__app_label__in=app_labels))


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_staff_groups"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("catalog", "0002_product_featured_and_image_limits"),
        ("orders", "0004_seed_delivery_zones"),
        ("cart", "0001_initial"),
        ("core", "0002_sitesettings_free_delivery_threshold"),
    ]

    operations = [
        migrations.RunPython(assign_permissions, migrations.RunPython.noop),
    ]
