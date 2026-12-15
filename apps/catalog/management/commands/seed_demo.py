"""Create demo categories, products and placeholder images for trying the shop locally.

Safe to run again: existing products are left unchanged, and a product gets a
placeholder image only if it has none. Stock is set only through the stock
service, so every demo unit has a StockMovement.
"""

from decimal import Decimal
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from PIL import Image, ImageDraw, ImageFont

from apps.catalog import stock
from apps.catalog.models import Category, Product, ProductImage

# (category name, category slug, colour for placeholder images, products)
# product: (name, slug, sku, price, starting stock, featured)
DEMO_CATALOG = [
    (
        "Tea",
        "tea",
        (46, 110, 80),
        [
            ("Ceylon Black Tea 200 g", "ceylon-black-tea-200g", "TEA-CBK-200", "650.00", 20, True),
            ("Green Tea 100 g", "green-tea-100g", "TEA-GRN-100", "480.00", 15, False),
            ("Ginger Tea 100 g", "ginger-tea-100g", "TEA-GNG-100", "520.00", 12, False),
            ("Cinnamon Tea 100 g", "cinnamon-tea-100g", "TEA-CIN-100", "560.00", 10, False),
            ("Assam Black Tea 200 g", "assam-black-tea-200g", "TEA-ASM-200", "620.00", 14, False),
            ("Earl Grey Tea 100 g", "earl-grey-tea-100g", "TEA-EGR-100", "560.00", 9, False),
            ("Jasmine Green Tea 100 g", "jasmine-green-tea-100g", "TEA-JSM-100", "540.00", 0, False),
            ("Lemongrass Tea 100 g", "lemongrass-tea-100g", "TEA-LMG-100", "480.00", 2, False),
            ("Mint Tea 100 g", "mint-tea-100g", "TEA-MNT-100", "490.00", 18, False),
            ("Ceylon Orange Pekoe 500 g", "ceylon-orange-pekoe-500g", "TEA-OP-500", "1650.00", 10, True),
            ("Tea Gift Box (Assorted)", "tea-gift-box-assorted", "TEA-GFT-001", "2400.00", 6, True),
            ("Tea Infuser Ball", "tea-infuser-ball", "TEA-INF-001", "350.00", 25, False),
        ],
    ),
    (
        "Spices",
        "spices",
        (176, 84, 42),
        [
            ("Cinnamon Sticks 50 g", "cinnamon-sticks-50g", "SPC-CIN-050", "400.00", 25, False),
            ("Cardamom Pods 30 g", "cardamom-pods-30g", "SPC-CRD-030", "900.00", 8, False),
            ("Black Pepper 100 g", "black-pepper-100g", "SPC-PEP-100", "350.00", 18, False),
            ("Curry Powder 100 g", "curry-powder-100g", "SPC-CRY-100", "300.00", 30, False),
            ("Cloves 50 g", "cloves-50g", "SPC-CLV-050", "450.00", 12, False),
            ("Nutmeg Whole 40 g", "nutmeg-whole-40g", "SPC-NTM-040", "520.00", 7, False),
            ("Turmeric Powder 100 g", "turmeric-powder-100g", "SPC-TMR-100", "280.00", 30, False),
            ("Chilli Flakes 50 g", "chilli-flakes-50g", "SPC-CHF-050", "320.00", 0, False),
            ("Ceylon Cinnamon Quills 100 g", "ceylon-cinnamon-quills-100g", "SPC-CQL-100", "1100.00", 4, True),
            ("Pandan Leaves, Dried 30 g", "pandan-leaves-dried-30g", "SPC-PND-030", "240.00", 20, False),
            ("Fennel Seeds 100 g", "fennel-seeds-100g", "SPC-FNL-100", "260.00", 16, False),
            ("Garam Masala 100 g", "garam-masala-100g", "SPC-GRM-100", "360.00", 22, True),
        ],
    ),
    (
        "Household",
        "household",
        (52, 84, 140),
        [
            ("Cotton Towel", "cotton-towel", "HSD-TOW-001", "1200.00", 6, False),
            ("Steel Water Bottle 1 L", "steel-water-bottle-1l", "HSD-BTL-001", "1500.00", 9, False),
            ("Wooden Chopping Board", "wooden-chopping-board", "HSD-BRD-001", "2200.00", 5, False),
            ("Ceramic Mug", "ceramic-mug", "HSD-MUG-001", "850.00", 14, False),
            ("Bamboo Serving Tray", "bamboo-serving-tray", "HSD-TRY-001", "1800.00", 5, False),
            ("Glass Storage Jar 1 L", "glass-storage-jar-1l", "HSD-JAR-001", "950.00", 11, False),
            ("Linen Napkin Set (4)", "linen-napkin-set-4", "HSD-NPK-004", "1350.00", 3, False),
            ("Coconut Shell Spoon", "coconut-shell-spoon", "HSD-SPN-001", "280.00", 40, False),
            ("Hand-woven Basket", "hand-woven-basket", "HSD-BSK-001", "1600.00", 0, False),
            ("Digital Kitchen Scale", "digital-kitchen-scale", "HSD-SCL-001", "2900.00", 8, True),
            ("Bath Mat", "bath-mat", "HSD-MAT-001", "1100.00", 13, False),
            ("Wooden Spoon Set (3)", "wooden-spoon-set-3", "HSD-WSP-003", "750.00", 19, False),
        ],
    ),
]


def placeholder_image(label, colour):
    """A plain image with the product name on it, so the demo shows pictures without real photos."""
    image = Image.new("RGB", (800, 600), colour)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    draw.text((40, 260), label, fill=(255, 255, 255), font=font)
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Create demo categories, products and placeholder images. Safe to run again."

    def handle(self, *args, **options):
        created = 0
        for category_name, category_slug, colour, products in DEMO_CATALOG:
            category, _ = Category.objects.get_or_create(
                slug=category_slug,
                defaults={"name": category_name},
            )
            for name, slug, sku, price, units, featured in products:
                with transaction.atomic():
                    product = Product.objects.filter(Q(slug=slug) | Q(sku=sku)).first()
                    if product is None:
                        product = Product.objects.create(
                            category=category,
                            name=name,
                            slug=slug,
                            sku=sku,
                            price=Decimal(price),
                            is_featured=featured,
                        )
                        stock.set_initial_stock(product, units)
                        created += 1
                    if not product.images.exists():
                        image = ProductImage(product=product, alt_text=product.name)
                        image.image.save(
                            f"{product.slug}.jpg",
                            ContentFile(placeholder_image(product.name, colour)),
                            save=True,
                        )
        self.stdout.write(self.style.SUCCESS(f"Demo data ready. {created} new product(s) created."))
