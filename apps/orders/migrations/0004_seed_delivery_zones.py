"""Creates a DeliveryZone for each of the 25 districts.

The fees are example starting values for a template shop, in the shop
currency: change them in Django admin for each client. The district list is
copied here rather than imported, so this migration never changes if the
constants module does.
"""

from decimal import Decimal

from django.db import migrations

EXAMPLE_FEES = {
    "Colombo": "300.00",
    "Gampaha": "350.00",
    "Kalutara": "350.00",
}
DEFAULT_FEE = "450.00"

DISTRICTS = [
    "Colombo", "Gampaha", "Kalutara",
    "Kandy", "Matale", "Nuwara Eliya",
    "Galle", "Matara", "Hambantota",
    "Jaffna", "Kilinochchi", "Mannar", "Mullaitivu", "Vavuniya",
    "Batticaloa", "Ampara", "Trincomalee",
    "Kurunegala", "Puttalam",
    "Anuradhapura", "Polonnaruwa",
    "Badulla", "Monaragala",
    "Ratnapura", "Kegalle",
]


def create_zones(apps, schema_editor):
    DeliveryZone = apps.get_model("orders", "DeliveryZone")
    for district in DISTRICTS:
        DeliveryZone.objects.get_or_create(
            district=district, defaults={"fee": Decimal(EXAMPLE_FEES.get(district, DEFAULT_FEE))}
        )


def remove_zones(apps, schema_editor):
    apps.get_model("orders", "DeliveryZone").objects.filter(district__in=DISTRICTS).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0003_deliveryzone"),
    ]

    operations = [
        migrations.RunPython(create_zones, remove_zones),
    ]
