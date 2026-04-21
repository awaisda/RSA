import random
from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from inventory.models import Category, Product
from sales.models import SaleTransaction, SaleItem

class Command(BaseCommand):
    help = 'Seeds initial data for testing the application'

    def handle(self, *args, **kwargs):
        self.stdout.write('Seeding initial data...')

        # 1. Create Users
        admin_user, _ = User.objects.get_or_create(username='admin', email='admin@example.com')
        admin_user.set_password('admin123')
        admin_user.is_staff = True
        admin_user.is_superuser = True
        admin_user.save()
        admin_user.profile.role = 'admin'
        admin_user.profile.save()

        manager_user, _ = User.objects.get_or_create(username='manager', email='manager@example.com')
        manager_user.set_password('manager123')
        manager_user.save()
        manager_user.profile.role = 'manager'
        manager_user.profile.save()

        # 2. Categories
        categories_names = ['Electronics', 'Clothing', 'Food & Beverages', 'Stationery', 'Accessories']
        cats = []
        for name in categories_names:
            cat, _ = Category.objects.get_or_create(name=name)
            cats.append(cat)

        # 3. Products
        products_data = [
            ('Laptop Pro 15', cats[0], 120000, 100000, 15),
            ('Bluetooth Speaker', cats[0], 5500, 4000, 45),
            ('USB-C Hub', cats[0], 3500, 2200, 8), # Low stock
            ('Cotton T-Shirt', cats[1], 1500, 800, 120),
            ('Denim Jeans', cats[1], 4500, 3000, 50),
            ('Leather Belt', cats[4], 2500, 1200, 30),
            ('Mineral Water 1.5L', cats[2], 100, 70, 200),
            ('Organic Green Tea', cats[2], 850, 600, 60),
            ('Notebook A5', cats[3], 450, 250, 10), # Low stock
            ('Gel Pen set', cats[3], 300, 150, 100),
        ]

        products = []
        for name, cat, price, cost, qty in products_data:
            p, created = Product.objects.get_or_create(
                name=name,
                category=cat,
                defaults={
                    'unit_price': price,
                    'cost_price': cost,
                    'stock_quantity': qty,
                    'low_stock_threshold': 10
                }
            )
            products.append(p)

        # 4. Transactions (Simulating data over 30 days)
        for i in range(10):
            days_ago = random.randint(0, 30)
            txn_date = date.today() - timedelta(days=days_ago)
            
            txn = SaleTransaction.objects.create(
                recorded_by=random.choice([admin_user, manager_user]),
                sale_date=txn_date,
                discount=random.randint(0, 500),
                status='completed'
            )
            
            # Add 2-4 items per transaction
            sampled_products = random.sample(products, random.randint(2, 4))
            for p in sampled_products:
                qty = random.randint(1, 3)
                SaleItem.objects.create(
                    transaction=txn,
                    product=p,
                    quantity=qty,
                    unit_price=p.unit_price
                )
                p.stock_quantity -= qty
                p.save()

        self.stdout.write(self.style.SUCCESS('Successfully seeded sample data.'))
