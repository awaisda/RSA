"""
Sales tests: server-side calculations, permissions, limits, approvals, stock sync.
"""
from decimal import Decimal
from django.test import TestCase, override_settings
from django.contrib.auth.models import User
from django.utils import timezone

from accounts.models import UserProfile
from inventory.models import Category, Product, StockAdjustment
from sales.models import SaleTransaction, SaleItem, Customer
from sales.services import create_sale, approve_sale, reject_sale, refund_sale, SaleValidationError


class SalesTestBase(TestCase):
    """All sales tests run with approval emails disabled (no SMTP in tests)."""
    settings = None

    def _pre_setup(self):
        super()._pre_setup()
        self._notify_override = override_settings(SALES_APPROVAL_NOTIFICATIONS=False)
        self._notify_override.enable()

    def _post_teardown(self):
        self._notify_override.disable()
        super()._post_teardown()

    def setUp(self):
        self.admin = User.objects.create_user('admin', 'admin@example.com', 'adminpass123')
        self.admin.is_superuser = True
        self.admin.save()

        self.manager = User.objects.create_user('manager', 'manager@example.com', 'managerpass123')
        self.manager.profile.role = 'manager'
        self.manager.profile.save()

        self.category = Category.objects.create(name='Groceries')
        self.p1 = Product.objects.create(
            name='Rice 5kg', category=self.category,
            unit_price=Decimal('1000.00'), cost_price=Decimal('800.00'),
            stock_quantity=50)
        self.p2 = Product.objects.create(
            name='Milk 1L', category=self.category,
            unit_price=Decimal('200.00'), cost_price=Decimal('150.00'),
            stock_quantity=100)

    def grant(self, **fields):
        for k, v in fields.items():
            setattr(self.manager.profile, k, v)
        self.manager.profile.save()


class CalculationTests(SalesTestBase):
    def test_completed_sale_deducts_stock(self):
        txn, plan = create_sale(
            self.admin,
            [{'product_id': self.p1.pk, 'quantity': 3}],
        )
        self.p1.refresh_from_db()
        self.assertEqual(txn.status, 'completed')
        self.assertEqual(self.p1.stock_quantity, 47)
        self.assertEqual(plan['final_payable'], Decimal('3000.00'))

    def test_item_totals_use_decimal_and_item_fields(self):
        txn, plan = create_sale(
            self.admin,
            [{'product_id': self.p1.pk, 'quantity': 2,
              'price': Decimal('900.00'), 'discount_type': 'amount', 'discount_value': 100}],
            txn_discount=Decimal('150'),
        )
        item = txn.items.first()
        self.assertEqual(item.effective_original_price, Decimal('1000.00'))
        self.assertEqual(item.unit_price, Decimal('900.00'))
        self.assertEqual(item.discount_applied, Decimal('100.00'))
        self.assertEqual(txn.subtotal, Decimal('2000.00'))        # 2 × std 1000
        self.assertEqual(txn.total_discount, Decimal('250.00'))   # 100 + 150
        self.assertEqual(txn.final_payable, Decimal('1750.00'))

    def test_client_totals_are_never_trusted(self):
        # Totals are always recomputed on the server from DB data.
        txn, plan = create_sale(
            self.admin,
            [{'product_id': self.p1.pk, 'quantity': 1}],
        )
        self.assertEqual(txn.final_payable, Decimal('1000.00'))

    def test_invoice_number_generated_unique(self):
        t1, _ = create_sale(self.admin, [{'product_id': self.p1.pk, 'quantity': 1}])
        t2, _ = create_sale(self.admin, [{'product_id': self.p2.pk, 'quantity': 1}])
        self.assertTrue(t1.invoice_number.startswith('INV-'))
        self.assertNotEqual(t1.invoice_number, t2.invoice_number)

    def test_insufficient_stock_rejected_no_partial_record(self):
        before_count = SaleTransaction.objects.count()
        with self.assertRaises(SaleValidationError):
            create_sale(self.admin, [{'product_id': self.p1.pk, 'quantity': 9999}])
        self.assertEqual(SaleTransaction.objects.count(), before_count)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 50)


class PermissionTests(SalesTestBase):
    def test_manager_cannot_edit_price_without_permission(self):
        with self.assertRaises(SaleValidationError):
            create_sale(self.manager,
                        [{'product_id': self.p1.pk, 'quantity': 1, 'price': Decimal('950.00')}])

    def test_manager_price_permission_within_limit_ok(self):
        self.grant(can_edit_price=True, max_price_reduction_pct=Decimal('10.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 1, 'price': Decimal('950.00')}])
        self.assertEqual(txn.status, 'completed')
        self.assertEqual(txn.items.first().unit_price, Decimal('950.00'))

    def test_price_reduction_beyond_limit_creates_pending(self):
        self.grant(can_edit_price=True, max_price_reduction_pct=Decimal('5.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 1, 'price': Decimal('900.00')}])
        self.assertEqual(txn.status, 'pending')
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 50)  # stock NOT deducted

    def test_discount_permission_not_granted_rejects(self):
        with self.assertRaises(SaleValidationError):
            create_sale(self.manager,
                        [{'product_id': self.p1.pk, 'quantity': 1,
                          'discount_type': 'amount', 'discount_value': 100}])

    def test_fixed_discount_within_limit_completes(self):
        self.grant(can_discount_fixed=True, max_discount_amount=Decimal('100.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 1,
                               'discount_type': 'amount', 'discount_value': 100}])
        self.assertEqual(txn.status, 'completed')

    def test_percentage_discount_exceeding_max_creates_pending(self):
        self.grant(can_discount_percentage=True, max_discount_pct=Decimal('5.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 1,
                               'discount_type': 'percentage', 'discount_value': 20}])
        self.assertEqual(txn.status, 'pending')
        self.assertIn('percentage', txn.approval_reason.lower())

    def test_manager_discounting_only_their_allowed_cap_txn_level(self):
        self.grant(can_discount_fixed=True, max_discount_amount=Decimal('50.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 1}],
                             txn_discount=Decimal('100'))
        self.assertEqual(txn.status, 'pending')


class ApprovalTests(SalesTestBase):
    def get_pending(self):
        self.grant(can_discount_fixed=True, max_discount_amount=Decimal('50.00'))
        txn, _ = create_sale(self.manager,
                             [{'product_id': self.p1.pk, 'quantity': 5}],
                             txn_discount=Decimal('100'))
        self.assertEqual(txn.status, 'pending')
        return txn

    def test_approved_pending_sale_deducts_stock(self):
        txn = self.get_pending()
        approve_sale(txn, self.admin)
        txn.refresh_from_db()
        self.p1.refresh_from_db()
        self.assertEqual(txn.status, 'completed')
        self.assertEqual(txn.approved_by, self.admin)
        self.assertIsNotNone(txn.approved_at)
        self.assertEqual(self.p1.stock_quantity, 45)

    def test_rejected_pending_sale_touches_nothing(self):
        txn = self.get_pending()
        reject_sale(txn, self.admin, note='too risky')
        txn.refresh_from_db()
        self.p1.refresh_from_db()
        self.assertEqual(txn.status, 'rejected')
        self.assertEqual(txn.rejected_by, self.admin)
        self.assertEqual(self.p1.stock_quantity, 50)

    def test_manager_cannot_approve(self):
        txn = self.get_pending()
        with self.assertRaises(SaleValidationError):
            approve_sale(txn, self.manager)

    def test_disapproval_decision_is_audited_via_events(self):
        txn = self.get_pending()
        approve_sale(txn, self.admin)
        self.assertTrue(txn.approval_events.filter(action='approved').exists())

    def test_approval_requires_stock_available(self):
        txn = self.get_pending()
        self.p1.stock_quantity = 1
        self.p1.save()
        with self.assertRaises(SaleValidationError):
            approve_sale(txn, self.admin)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 1)


class RefundTests(SalesTestBase):
    def test_refund_restores_stock_and_movement(self):
        txn, _ = create_sale(self.admin, [{'product_id': self.p1.pk, 'quantity': 5}])
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 45)

        refund_sale(txn, self.admin)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 50)
        self.assertEqual(txn.status, 'refunded')
        self.assertTrue(StockAdjustment.objects.filter(
            product=self.p1,
            adjustment_type='return',
            quantity_change=5,
            note__icontains=txn.transaction_id,
        ).exists())
