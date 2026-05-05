"""
Management Command: topup_demo_data
Adds on top of existing seed data:
  - 250 more sale transactions (recent months heavier → shows growth trend)
  - Forces 10 products to critically low / zero stock (triggers alerts)
  - 40 more stock adjustments (restocks + damages)
  - Boosts current-month sales so dashboard revenue looks active
  - Adds high-value transactions to lift total revenue

Usage: python manage.py topup_demo_data
"""
import random
from datetime import date, timedelta, datetime, time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone

from inventory.models import Product, StockAdjustment
from sales.models import SaleTransaction, SaleItem

HOUR_WEIGHTS = [
    0, 0, 0, 0, 0, 0,
    1, 3, 8, 12, 15, 18,
    20, 18, 15, 16, 18, 20,
    15, 10, 6, 3, 1, 0,
]

# More transactions in recent months to create visible growth trend
# index 0 = 6 months ago ... index 5 = this month
MONTH_WEIGHTS = [5, 6, 8, 10, 14, 22]


class Command(BaseCommand):
    help = 'Top-up demo data: +250 transactions, low-stock products, boost revenue'

    def handle(self, *args, **options):
        admin = User.objects.filter(is_superuser=True).first()
        manager = User.objects.filter(is_staff=True, is_superuser=False).first() or admin
        users = [u for u in [admin, manager] if u]

        products = list(Product.objects.filter(is_active=True))
        if not products:
            self.stdout.write(self.style.ERROR('No products found. Run seed_demo_data first.'))
            return

        today = date.today()

        # ── 1. Force 10 products to low / critical stock ──────────────────────
        self.stdout.write('Setting low-stock scenarios...')
        low_stock_products = random.sample(products, min(10, len(products)))
        for i, p in enumerate(low_stock_products):
            if i < 4:
                # critical: 0-3 units (well below threshold)
                p.stock_quantity = random.randint(0, 3)
            else:
                # low: just below threshold
                p.stock_quantity = max(1, p.low_stock_threshold - random.randint(1, 4))
            p.save(update_fields=['stock_quantity'])
        self.stdout.write(self.style.SUCCESS(f'  10 products set to low/critical stock.'))

        # ── 2. Add 40 more stock adjustments ─────────────────────────────────
        self.stdout.write('Adding stock adjustments...')
        adj_types_weights = [
            ('restock', 55),
            ('damage', 20),
            ('return', 15),
            ('correction', 10),
        ]
        adj_count = 0
        for _ in range(40):
            product = random.choice(products)
            adj_type = random.choices(
                [a[0] for a in adj_types_weights],
                weights=[a[1] for a in adj_types_weights]
            )[0]

            if adj_type == 'restock':
                qty = random.randint(20, 100)
            elif adj_type in ('damage', 'correction'):
                qty = -random.randint(1, 8)
            else:
                qty = random.randint(1, 6)

            days_ago = random.randint(0, 180)
            adj_dt = timezone.now() - timedelta(days=days_ago)

            adj = StockAdjustment.objects.create(
                product=product,
                adjustment_type=adj_type,
                quantity_change=qty,
                note=f'Top-up {adj_type}',
                adjusted_by=random.choice(users),
            )
            StockAdjustment.objects.filter(pk=adj.pk).update(adjusted_at=adj_dt)
            adj_count += 1

        self.stdout.write(self.style.SUCCESS(f'  {adj_count} adjustments added.'))

        # ── 3. Add 250 more transactions (growth-weighted by month) ──────────
        self.stdout.write('Adding 250 more sale transactions...')

        # Build pool: days weighted by month recency
        month_pools = []
        for m_idx in range(6):
            month_start = (today.replace(day=1) -
                           timedelta(days=30 * (5 - m_idx)))
            if m_idx == 5:
                month_end = today
            else:
                next_m = month_start.replace(day=28) + timedelta(days=4)
                month_end = next_m - timedelta(days=next_m.day)

            days_in_range = (month_end - month_start).days + 1
            day_list = [month_start + timedelta(days=d)
                        for d in range(days_in_range)]
            weight = MONTH_WEIGHTS[m_idx]
            month_pools.extend(day_list * weight)

        txn_count = 0
        item_count = 0

        # High-value products (top 30% by unit_price) for premium transactions
        sorted_by_price = sorted(products, key=lambda p: p.unit_price, reverse=True)
        premium_products = sorted_by_price[:max(1, len(sorted_by_price) // 3)]

        for i in range(250):
            sale_date = random.choice(month_pools)
            hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
            sale_dt = timezone.make_aware(
                datetime.combine(sale_date, time(
                    hour=hour,
                    minute=random.randint(0, 59),
                    second=random.randint(0, 59)
                ))
            )

            # 20% chance of a high-value multi-item transaction
            is_premium = random.random() < 0.20
            discount = Decimal(str(random.choice([0, 0, 0, 0, 100, 200, 500, 0, 0])))
            status = random.choices(
                ['completed', 'refunded'],
                weights=[90, 10]
            )[0]

            txn = SaleTransaction.objects.create(
                recorded_by=random.choice(users),
                discount=discount,
                notes='',
                status=status,
            )
            SaleTransaction.objects.filter(pk=txn.pk).update(
                sale_date=sale_date,
                created_at=sale_dt,
            )

            # Pick products for this transaction
            num_items = random.randint(2, 6) if is_premium else random.randint(1, 3)
            pool = premium_products if is_premium else products
            chosen = random.sample(pool, min(num_items, len(pool)))

            txn_items = 0
            for product in chosen:
                qty = random.randint(1, 8) if is_premium else random.randint(1, 4)
                if status == 'completed' and product.stock_quantity >= qty:
                    SaleItem.objects.create(
                        transaction=txn,
                        product=product,
                        quantity=qty,
                        unit_price=product.unit_price,
                    )
                    product.stock_quantity = max(0, product.stock_quantity - qty)
                    product.save(update_fields=['stock_quantity'])
                    txn_items += 1
                elif status != 'completed':
                    SaleItem.objects.create(
                        transaction=txn,
                        product=product,
                        quantity=qty,
                        unit_price=product.unit_price,
                    )
                    txn_items += 1

            if txn_items == 0:
                txn.delete()
                continue

            txn_count += 1
            item_count += txn_items

        self.stdout.write(self.style.SUCCESS(
            f'  {txn_count} transactions added with {item_count} line items.'
        ))

        # ── 4. Inject today's sales for dashboard "Today Revenue" ─────────────
        self.stdout.write("Adding today's sales for live dashboard...")
        today_count = 0
        for _ in range(random.randint(8, 15)):
            hour = random.randint(8, 20)
            sale_dt = timezone.make_aware(
                datetime.combine(today, time(hour=hour, minute=random.randint(0, 59)))
            )
            chosen = random.sample(products, random.randint(1, 3))
            txn = SaleTransaction.objects.create(
                recorded_by=random.choice(users),
                discount=Decimal('0'),
                status='completed',
            )
            SaleTransaction.objects.filter(pk=txn.pk).update(
                sale_date=today,
                created_at=sale_dt,
            )
            for p in chosen:
                qty = random.randint(1, 3)
                if p.stock_quantity >= qty:
                    SaleItem.objects.create(
                        transaction=txn, product=p,
                        quantity=qty, unit_price=p.unit_price,
                    )
                    p.stock_quantity = max(0, p.stock_quantity - qty)
                    p.save(update_fields=['stock_quantity'])
            today_count += 1

        self.stdout.write(self.style.SUCCESS(f"  {today_count} today's transactions added."))

        # ── Final counts ──────────────────────────────────────────────────────
        from inventory.models import Category
        self.stdout.write('\n' + '='*55)
        self.stdout.write(self.style.SUCCESS(
            f'[DONE] Top-up complete!\n'
            f'   New transactions added:    {txn_count + today_count}\n'
            f'   New line items added:      {item_count}\n'
            f'   New adjustments added:     {adj_count}\n'
        ))
        self.stdout.write('='*55)

        # Live DB totals
        from sales.models import SaleTransaction as ST, SaleItem as SI
        from inventory.models import Product as P
        from django.db.models import F
        low = P.objects.filter(stock_quantity__lte=F('low_stock_threshold'), is_active=True).count()
        self.stdout.write(self.style.SUCCESS(
            f'[DB TOTALS NOW]\n'
            f'   Total Transactions:  {ST.objects.count()}\n'
            f'   Total Sale Items:    {SI.objects.count()}\n'
            f'   Total Products:      {P.objects.count()}\n'
            f'   Low Stock Products:  {low}\n'
            f"   Today's Sales:       {ST.objects.filter(sale_date=date.today(), status='completed').count()}\n"
        ))
