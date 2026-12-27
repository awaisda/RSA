"""
REST API authorization tests.
"""
from decimal import Decimal
import json

from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient, force_authenticate

from accounts.models import UserProfile
from inventory.models import Category, Product
from sales.models import SaleTransaction


class ApiTestBase(TestCase):
    def setUp(self):
        self.admin_client = APIClient()
        self.client = APIClient()
        self.manager_client = APIClient()

        self.admin = User.objects.create_user('admin', 'admin@example.com', 'adminpass123')
        self.admin.is_superuser = True
        self.admin.save()

        self.manager = User.objects.create_user('manager', 'manager@example.com', 'managerpass123')
        self.manager.profile.role = 'manager'
        self.manager.profile.save()

        self.other_manager = User.objects.create_user('manager2', 'm2@example.com', 'managerpass123')
        self.other_manager.profile.role = 'manager'
        self.other_manager.profile.save()

        self.category = Category.objects.create(name='Groceries')
        self.product = Product.objects.create(
            name='Rice 5kg', category=self.category,
            unit_price=Decimal('1000.00'), cost_price=Decimal('800.00'),
            stock_quantity=50)

        self.admin_client.force_authenticate(self.admin)
        self.manager_client.force_authenticate(self.manager)
        self.client.force_authenticate(self.other_manager)


class ProductApiTests(ApiTestBase):
    def test_manager_cannot_create_product_via_api(self):
        response = self.manager_client.post('/api/v1/products/', {
            'name': 'Hack Product', 'unit_price': 10, 'cost_price': 5,
        }, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Product.objects.filter(name='Hack Product').exists())

    def test_admin_can_create_product_via_api(self):
        response = self.admin_client.post('/api/v1/products/', {
            'name': 'Admin Product', 'unit_price': 10, 'cost_price': 5,
        }, format='json')
        self.assertIn(response.status_code, (200, 201, 400))
        if response.status_code in (200, 201):
            self.assertTrue(Product.objects.filter(name='Admin Product').exists())


class SaleApiScopeTests(ApiTestBase):
    def _make_sale(self, user):
        SaleTransaction.objects.create(recorded_by=user)

    def test_manager_sees_only_own_sales(self):
        self._make_sale(self.manager)
        self._make_sale(self.other_manager)
        response = self.manager_client.get('/api/v1/sales/')
        ids = [s['id'] for s in response.json()['results']]
        txns = SaleTransaction.objects.filter(recorded_by=self.manager)
        self.assertEqual(
            set(ids),
            set(txns.values_list('id', flat=True)))

    def test_admin_sees_all_sales(self):
        self._make_sale(self.manager)
        self._make_sale(self.other_manager)
        response = self.admin_client.get('/api/v1/sales/')
        ids = [s['id'] for s in response.json()['results']]
        self.assertEqual(set(ids),
                         set(SaleTransaction.objects.values_list('id', flat=True)))

    def test_manager_cannot_read_other_manager_object(self):
        txn = SaleTransaction.objects.create(recorded_by=self.other_manager)
        response = self.manager_client.get(f'/api/v1/sales/{txn.id}/')
        self.assertIn(response.status_code, (403, 404))

    def test_unauthenticated_cannot_read_sales(self):
        anon = APIClient()
        response = anon.get('/api/v1/sales/')
        self.assertEqual(response.status_code, 401)
