"""Create demo categories and products for trying the shop locally.

Safe to run again: anything that already exists is left unchanged. Stock is
set only through the stock service, so every demo unit has a StockMovement.
"""

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog import stock
from apps.catalog.models import Category, Product

# (category name, category slug, [(product name, slug, price, starting stock)])
DEMO_CATALOG = [
    (
        "Tea",
        "tea",
        [
            ("Ceylon Black Tea 200 g", "ceylon-black-tea-200g", "650.00", 20),
            ("Green Tea 100 g", "green-tea-100g", "480.00", 15),
            ("Ginger Tea 100 g", "ginger-tea-100g", "520.00", 12),
            ("Cinnamon Tea 100 g", "cinnamon-tea-100g", "560.00", 10),
        ],
    ),
    (
        "Spices",
        "spices",
        [
            ("Cinnamon Sticks 50 g", "cinnamon-sticks-50g", "400.00", 25),
            ("Cardamom Pods 30 g", "cardamom-pods-30g", "900.00", 8),
            ("Black Pepper 100 g", "black-pepper-100g", "350.00", 18),
            ("Curry Powder 100 g", "curry-powder-100g", "300.00", 30),
        ],
    ),
    (
        "Household",
        "household",
        [
            ("Cotton Towel", "cotton-towel", "1200.00", 6),
            ("Steel Water Bottle 1 L", "steel-water-bottle-1l", "1500.00", 9),
            ("Wooden Chopping Board", "wooden-chopping-board", "2200.00", 5),
            ("Ceramic Mug", "ceramic-mug", "850.00", 14),
        ],
    ),
]


class Command(BaseCommand):
    help = "Create demo categories and products. Safe to run again."

    def handle(self, *args, **options):
        created = 0
        for category_name, category_slug, products in DEMO_CATALOG:
            category, _ = Category.objects.get_or_create(
                slug=category_slug,
                defaults={"name": category_name},
            )
            for name, slug, price, units in products:
                if Product.objects.filter(slug=slug).exists():
                    continue
                with transaction.atomic():
                    product = Product.objects.create(
                        category=category,
                        name=name,
                        slug=slug,
                        price=Decimal(price),
                    )
                    stock.set_initial_stock(product, units)
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Demo data ready. {created} new product(s) created."))
