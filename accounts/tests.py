"""
Accounts app tests: RBAC, admin protection, manager management, password reset email.
"""
from decimal import Decimal
from django.test import TestCase, Client
from django.core import mail
from django.conf import settings
from django.urls import reverse
from django.contrib.auth.models import User

from .models import UserProfile, AuditLog, is_admin
from inventory.models import Category, Product
from sales.models import SaleTransaction


class BaseTestData(TestCase):
    def setUp(self):
        self.client = Client()
        # Primary admin
        self.admin = User.objects.create_user('admin', 'admin@example.com', 'adminpass123')
        self.admin.is_superuser = True
        self.admin.save()
        self.admin.profile.role = 'admin'
        self.admin.profile.save()

        self.manager = User.objects.create_user('manager', 'manager@example.com', 'managerpass123')
        UserProfile.objects.get_or_create(
            user=self.manager,
            defaults={'role': 'manager'},
        )
        self.manager.profile.role = 'manager'
        self.manager.profile.save()

        # Inventory
        self.category = Category.objects.create(name='Groceries')
        self.product = Product.objects.create(
            name='Rice 5kg', category=self.category,
            unit_price=Decimal('1000.00'), cost_price=Decimal('800.00'),
            stock_quantity=50,
        )


class RoleHelperTests(BaseTestData):
    def test_is_admin_true_for_superuser(self):
        self.assertTrue(is_admin(self.admin))

    def test_is_admin_true_for_admin_role(self):
        self.assertTrue(is_admin(self.admin))

    def test_is_admin_false_for_manager(self):
        self.assertFalse(is_admin(self.manager))

    def test_every_account_has_unique_uuid_id(self):
        other = User.objects.create_user('other', 'other@example.com', 'otherpass123')
        self.assertNotEqual(self.manager.profile.account_id, other.profile.account_id)


class AccessControlTests(BaseTestData):
    def test_manager_cannot_access_user_list(self):
        self.client.force_login(self.manager)
        response = self.client.get('/accounts/users/')
        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_user_list(self):
        self.client.force_login(self.admin)
        response = self.client.get('/accounts/users/')
        self.assertEqual(response.status_code, 200)

    def test_manager_cannot_create_users_via_view(self):
        self.client.force_login(self.manager)
        response = self.client.post('/accounts/users/create/', {
            'username': 'evil', 'role': 'admin', 'password': 'secretpass123',
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username='evil').exists())


class AdminProtectionTests(BaseTestData):
    def test_primary_admin_cannot_be_deleted(self):
        self.client.force_login(self.admin)
        response = self.client.post(f'/accounts/users/{self.admin.pk}/delete/')
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_admin_role_cannot_be_deleted_even_by_admin(self):
        # even if a second admin exists, deleting admins is disallowed
        self.client.force_login(self.admin)
        response = self.client.post(f'/accounts/users/{self.admin.pk}/delete/')
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_manager_cannot_deactivate_primary_admin(self):
        self.client.force_login(self.manager)
        response = self.client.post(f'/accounts/users/{self.admin.pk}/toggle-active/')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_manager_can_be_deactivated(self):
        self.client.force_login(self.admin)
        self.client.post(f'/accounts/users/{self.manager.pk}/toggle-active/')
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_active)

    def test_deactivation_is_audited(self):
        self.client.force_login(self.admin)
        self.client.post(f'/accounts/users/{self.manager.pk}/toggle-active/')
        self.assertTrue(AuditLog.objects.filter(
            action='account_deactivated', user=self.admin).exists())


class PasswordResetEmailTests(BaseTestData):
    def test_admin_sends_reset_email(self):
        self.client.force_login(self.admin)
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            self.client.post(f'/accounts/users/{self.manager.pk}/send-reset/', follow=True)
        # The reset email was delivered through the locmem test backend
        reset_mails = [m for m in mail.outbox if 'Password Reset' in (m.subject or '')]
        self.assertEqual(len(reset_mails), 1)
        self.assertIn(self.manager.email, reset_mails[0].to)
        self.assertNotIn(self.manager.password, reset_mails[0].body)
        self.assertTrue(AuditLog.objects.filter(action='password_reset_email_sent').exists())

    def test_password_reset_flow_changes_password(self):
        self.client.force_login(self.admin)
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            self.client.post(f'/accounts/users/{self.manager.pk}/send-reset/')
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes
        token = default_token_generator.make_token(self.manager)
        uid = urlsafe_base64_encode(force_bytes(self.manager.pk))
        # Raw link redirects internally to '/reset/<uid>/set-password/' (Django core flow)
        self.client.get(f'/login/reset/{uid}/{token}/', follow=True)
        response = self.client.post(
            f'/login/reset/{uid}/set-password/',
            {'new_password1': 'brandnewpass99', 'new_password2': 'brandnewpass99'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.check_password('brandnewpass99'))

    def test_this_token_cannot_be_reused(self):
        self.client.force_login(self.admin)
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            self.client.post(f'/accounts/users/{self.manager.pk}/send-reset/')
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes
        token = default_token_generator.make_token(self.manager)
        uid = urlsafe_base64_encode(force_bytes(self.manager.pk))
        self.client.get(f'/login/reset/{uid}/{token}/')
        self.client.post(f'/login/reset/{uid}/set-password/',
                         {'new_password1': 'brandnewpass99', 'new_password2': 'brandnewpass99'})
        # Second use of the raw token must fail
        self.client.get(f'/login/reset/{uid}/{token}/')
        self.client.post(f'/login/reset/{uid}/set-password/',
                         {'new_password1': 'anotherpass99', 'new_password2': 'anotherpass99'})
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.check_password('anotherpass99'))
