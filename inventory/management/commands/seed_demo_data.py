"""
Management Command: seed_demo_data
Generates realistic demo records:
  - Categories (8)
  - Products (40)
  - Stock Adjustments (60)
  - Sale Transactions (150-180) with line items (250-300 total items)
  - Spreads sales across last 6 months with realistic hourly/daily patterns

Usage:  python manage.py seed_demo_data
        python manage.py seed_demo_data --clear   (wipe existing demo data first)
"""
import random
from datetime import date, timedelta, datetime, time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone

from inventory.models import Category, Product, StockAdjustment
from sales.models import SaleTransaction, SaleItem


# ── Realistic product catalog ─────────────────────────────────────────────────
CATALOG = {
    "Electronics": [
        ("USB-C Charging Cable 2m",      350,  180),
        ("Wireless Earbuds",            2500, 1400),
        ("Portable Power Bank 10000mAh",1800,  950),
        ("Bluetooth Speaker Mini",      3200, 1700),
        ("Screen Protector (Universal)", 250,  100),
        ("Phone Stand Adjustable",       450,  200),
        ("HDMI Cable 1.5m",              400,  180),
    ],
    "Stationery": [
        ("A4 Notebook 200 pages",        180,   80),
        ("Ballpoint Pen (Pack of 10)",   120,   50),
        ("Highlighter Set 6 colors",     220,   95),
        ("Sticky Notes 3x3 (100pk)",     150,   60),
        ("Stapler Heavy Duty",           550,  280),
        ("Scissors 8 inch",              200,   90),
    ],
    "Food & Beverages": [
        ("Instant Coffee Sachet Box",    850,  450),
        ("Green Tea Bags (50pk)",        320,  150),
        ("Mixed Nuts 500g",              650,  380),
        ("Mineral Water 1.5L",            60,   25),
        ("Energy Drink 250ml",           120,   55),
        ("Biscuit Assorted Pack",        280,  130),
        ("Dark Chocolate Bar 100g",      180,   85),
    ],
    "Cleaning Supplies": [
        ("Multipurpose Spray Cleaner",   350,  160),
        ("Microfiber Cloth Set (5pk)",   280,  120),
        ("Dish Soap 500ml",              160,   65),
        ("Rubber Gloves (Pair)",         150,   60),
        ("Mop Replacement Head",         450,  210),
        ("Trash Bags 50pk",              280,  120),
    ],
    "Health & Personal Care": [
        ("Hand Sanitizer 500ml",         280,  110),
        ("Face Mask Box (50pk)",         450,  200),
        ("Paracetamol 500mg Strip",      120,   45),
        ("Vitamin C Tablets 30pk",       350,  150),
        ("Lip Balm SPF 15",              180,   75),
        ("Cotton Swabs 200pk",           120,   45),
    ],
    "Office Supplies": [
        ("A4 Copy Paper (500 sheets)",   650,  320),
        ("Whiteboard Markers Set",       380,  160),
        ("Filing Folder A4",             120,   45),
        ("Desk Organizer Plastic",       480,  210),
        ("Correction Fluid 20ml",         80,   30),
    ],
    "Tools & Hardware": [
        ("Screwdriver Set 12pc",         850,  420),
        ("Measuring Tape 5m",            280,  120),
        ("AA Batteries Pack of 8",       320,  140),
        ("Extension Cord 3m",            450,  200),
        ("Cable Ties 100pk",             150,   60),
    ],
    "Packaging": [
        ("Bubble Wrap Roll 1m x 10m",    550,  250),
        ("Cardboard Boxes Small (10pk)", 480,  200),
        ("Packing Tape 48mm x 50m",      180,   70),
        ("Brown Paper Bags (50pk)",      320,  130),
    ],
}

# Realistic sales hour weights (0-23)
HOUR_WEIGHTS = [
    0, 0, 0, 0, 0, 0,      # 0-5 am  (closed)
    1, 3, 8, 12, 15, 18,   # 6-11 am (opening, morning rush)
    20, 18, 15, 16, 18, 20, # 12-17 (lunch + afternoon)
    15, 10, 6, 3, 1, 0,    # 18-23 (evening wind-down)
]

WEEKDAY_WEIGHTS = [10, 12, 11, 13, 16, 18, 8]  # Mon-Sun


class Command(BaseCommand):
    help = 'Seed 200-300 realistic demo records for testing analytics'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true',
                            help='Clear existing inventory/sales data before seeding')

    def handle(self, *args, **options):
        if options['clear']:
            self.stdout.write(self.style.WARNING('Clearing existing data…'))
            SaleItem.objects.all().delete()
            SaleTransaction.objects.all().delete()
            StockAdjustment.objects.all().delete()
            Product.objects.all().delete()
            Category.objects.all().delete()
            self.stdout.write(self.style.SUCCESS('Cleared.'))

        # Get or create users
        admin_user, _ = User.objects.get_or_create(
            username='admin',
            defaults={'is_staff': True, 'is_superuser': True}
        )
        manager_user, _ = User.objects.get_or_create(
            username='manager',
            defaults={'is_staff': False}
        )
        users = [admin_user, manager_user]

        # ── 1. Categories & Products ──────────────────────────────────────────
        self.stdout.write('Creating categories and products…')
        products_created = []

        for cat_name, items in CATALOG.items():
            category, _ = Category.objects.get_or_create(
                name=cat_name,
                defaults={'description': f'{cat_name} products'}
            )
            for item_name, sell_price, cost_price in items:
                if Product.objects.filter(name=item_name).exists():
                    p = Product.objects.get(name=item_name)
                else:
                    stock = random.randint(20, 150)
                    threshold = random.randint(5, 20)
                    p = Product.objects.create(
                        name=item_name,
                        category=category,
                        unit_price=Decimal(str(sell_price)),
                        cost_price=Decimal(str(cost_price)),
                        stock_quantity=stock,
                        low_stock_threshold=threshold,
                        is_active=True,
                    )
                products_created.append(p)

        self.stdout.write(self.style.SUCCESS(f'  {len(products_created)} products ready.'))

        # ── 2. Stock Adjustments (60 records) ────────────────────────────────
        self.stdout.write('Creating stock adjustments…')
        adj_types = ['restock', 'damage', 'return', 'correction']
        adj_count = 0

        for _ in range(60):
            product = random.choice(products_created)
            adj_type = random.choice(adj_types)
            if adj_type == 'restock':
                qty = random.randint(10, 80)
            elif adj_type in ('damage', 'correction'):
                qty = -random.randint(1, 10)
            else:  # return
                qty = random.randint(1, 5)

            days_ago = random.randint(0, 180)
            adj_dt = timezone.now() - timedelta(days=days_ago)

            adj = StockAdjustment.objects.create(
                product=product,
                adjustment_type=adj_type,
                quantity_change=qty,
                note=f'Demo {adj_type} adjustment',
                adjusted_by=random.choice(users),
            )
            # Backdate
            StockAdjustment.objects.filter(pk=adj.pk).update(adjusted_at=adj_dt)
            adj_count += 1

        self.stdout.write(self.style.SUCCESS(f'  {adj_count} stock adjustments created.'))

        # ── 3. Sale Transactions (160 transactions) ───────────────────────────
        self.stdout.write('Creating sales transactions…')
        txn_count = 0
        item_count = 0

        # Spread across last 6 months, weighted by weekday and hour
        all_days = [date.today() - timedelta(days=i) for i in range(180)]

        # Weight days by weekday
        weighted_days = []
        for d in all_days:
            weight = WEEKDAY_WEIGHTS[d.weekday()]
            weighted_days.extend([d] * weight)

        # Generate 160 transactions
        used_dates = []
        for _ in range(160):
            sale_date = random.choice(weighted_days)
            used_dates.append(sale_date)

            # Pick a realistic hour
            hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
            sale_dt = timezone.make_aware(
                datetime.combine(sale_date, time(hour=hour, minute=random.randint(0, 59)))
            )

            discount = Decimal(str(random.choice([0, 0, 0, 50, 100, 0, 0, 200, 0])))
            status = random.choices(
                ['completed', 'completed', 'completed', 'refunded'],
                weights=[85, 85, 85, 15]
            )[0]

            # Create transaction with temporary today date (will backdate)
            txn = SaleTransaction.objects.create(
                recorded_by=random.choice(users),
                discount=discount,
                notes='',
                status=status,
            )
            # Backdate the transaction
            SaleTransaction.objects.filter(pk=txn.pk).update(
                sale_date=sale_date,
                created_at=sale_dt,
            )

            # Add 1-4 line items per transaction
            num_items = random.randint(1, 4)
            chosen_products = random.sample(products_created, min(num_items, len(products_created)))
            txn_item_count = 0

            for product in chosen_products:
                qty = random.randint(1, 5)
                # Only deduct if completed and stock allows
                if status == 'completed' and product.stock_quantity >= qty:
                    SaleItem.objects.create(
                        transaction=txn,
                        product=product,
                        quantity=qty,
                        unit_price=product.unit_price,
                    )
                    product.stock_quantity = max(0, product.stock_quantity - qty)
                    product.save(update_fields=['stock_quantity'])
                    txn_item_count += 1
                elif status != 'completed':
                    SaleItem.objects.create(
                        transaction=txn,
                        product=product,
                        quantity=qty,
                        unit_price=product.unit_price,
                    )
                    txn_item_count += 1

            if txn_item_count == 0:
                # If no items added (all out of stock), delete the empty transaction
                txn.delete()
                continue

            txn_count += 1
            item_count += txn_item_count

        self.stdout.write(self.style.SUCCESS(
            f'  {txn_count} transactions created with {item_count} line items.'
        ))

        # ── Summary ───────────────────────────────────────────────────────────
        total = len(products_created) + adj_count + txn_count + item_count
        self.stdout.write('\n' + '='*50)
        self.stdout.write(self.style.SUCCESS(
            f'[OK] Seed complete! Total records created: ~{total}\n'
            f'   Products:           {len(products_created)}\n'
            f'   Stock Adjustments:  {adj_count}\n'
            f'   Transactions:       {txn_count}\n'
            f'   Sale Line Items:    {item_count}\n'
            f'   Categories:         {len(CATALOG)}\n'
        ))
        self.stdout.write('='*50)
        self.stdout.write(self.style.WARNING(
            'Now visit:\n'
            '  /inventory/restock-engine/   -> AI urgency tags\n'
            '  /analytics/revenue-trend/    -> 6-month chart\n'
            '  /analytics/profitability/    -> margin badges\n'
            '  /analytics/sales-patterns/  -> heatmap + category chart\n'
            '  /api/v1/sales/summary/       -> JSON revenue summary\n'
        ))
