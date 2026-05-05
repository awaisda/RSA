"""
Management Command: send_low_stock_alerts
Usage: python manage.py send_low_stock_alerts
- Emails all admin users about low-stock products
- 24-hour cooldown per product (enforced via last_alerted field)
"""
from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import F, Q
from datetime import timedelta
from inventory.models import Product


class Command(BaseCommand):
    help = 'Send low-stock email alerts to admin users (24hr cooldown per product)'

    def handle(self, *args, **options):
        cooldown = timezone.now() - timedelta(hours=24)

        # Products that are low-stock AND (never alerted OR last alert >24h ago)
        products_to_alert = Product.objects.filter(
            is_active=True,
            stock_quantity__lte=F('low_stock_threshold'),
        ).filter(
            Q(last_alerted__isnull=True) |
            Q(last_alerted__lt=cooldown)
        )

        if not products_to_alert.exists():
            self.stdout.write(self.style.SUCCESS('No products need alerting right now.'))
            return

        # Get all admin email addresses
        admin_emails = list(
            User.objects.filter(is_staff=True, is_active=True)
            .exclude(email='')
            .values_list('email', flat=True)
        )

        if not admin_emails:
            self.stdout.write(self.style.WARNING(
                'No admin email addresses found. Add emails to staff accounts first.'
            ))
            return

        # Build email body
        lines = ['The following products are below their low-stock threshold:\n']
        for p in products_to_alert:
            lines.append(
                f'  \u2022 {p.name} (SKU: {p.sku}) \u2014 {p.stock_quantity} units left '
                f'(threshold: {p.low_stock_threshold})'
            )
        lines.append('\nPlease restock these items as soon as possible.')
        body = '\n'.join(lines)

        send_mail(
            subject=f'[RSA] Low Stock Alert \u2014 {products_to_alert.count()} product(s) need restocking',
            message=body,
            from_email=None,  # uses DEFAULT_FROM_EMAIL from settings
            recipient_list=admin_emails,
            fail_silently=False,
        )

        # Update last_alerted timestamp for all alerted products
        now = timezone.now()
        alerted_names = []
        for p in products_to_alert:
            p.last_alerted = now
            p.save(update_fields=['last_alerted'])
            alerted_names.append(p.sku)

        self.stdout.write(
            self.style.SUCCESS(
                f'Alert sent to {len(admin_emails)} admin(s) for '
                f'{len(alerted_names)} product(s): {", ".join(alerted_names)}'
            )
        )
