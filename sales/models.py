from decimal import Decimal
from django.db import models
from django.contrib.auth.models import User
from datetime import date
from inventory.models import Product


class Customer(models.Model):
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name}" + (f" ({self.phone})" if self.phone else "")


class SaleTransaction(models.Model):
    STATUS_CHOICES = [
        ('completed', 'Completed'),
        ('refunded', 'Refunded'),
        ('pending', 'Pending Admin Approval'),
        ('rejected', 'Rejected'),
    ]
    transaction_id = models.CharField(max_length=20, unique=True, blank=True)
    invoice_number = models.CharField(max_length=24, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='sales')
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    sale_date = models.DateField(default=date.today)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='completed')
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)  # transaction-level fixed amount
    # ─── Approval workflow ───────────────────────────────────────────────────
    approval_reason = models.TextField(blank=True,
        help_text="Why this sale exceeded the manager's limits and needs approval.")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='approved_sales')
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='rejected_sales')
    rejected_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.transaction_id} ({self.sale_date})"

    # ─── Calculations (Decimal everywhere) ───────────────────────────────────
    @property
    def subtotal(self):
        """Sum of (quantity × original unit price) for all items."""
        return sum(Decimal(item.effective_original_price * item.quantity) for item in self.items.all())

    @property
    def item_discount_total(self):
        return sum(Decimal(item.discount_applied) for item in self.items.all())

    @property
    def total_discount(self):
        """Transaction discount + item discounts, without double counting."""
        return Decimal(self.discount) + Decimal(self.item_discount_total)

    @property
    def final_payable(self):
        total = Decimal(self.subtotal) - Decimal(self.total_discount)
        return max(Decimal('0.00'), total)

    @property
    def total_revenue(self):
        """Backward compatible revenue metric for existing code."""
        return self.final_payable

    def save(self, *args, **kwargs):
        # ── Transaction ID (existing behaviour preserved) ────────────────────
        if not self.transaction_id:
            today_str = date.today().strftime('%Y%m%d')
            prefix = f"TXN-{today_str}-"
            last_txn = SaleTransaction.objects.filter(
                transaction_id__startswith=prefix).order_by('-transaction_id').first()
            if last_txn:
                last_counter = int(last_txn.transaction_id.split('-')[-1])
                new_counter = str(last_counter + 1).zfill(4)
            else:
                new_counter = "0001"
            self.transaction_id = f"{prefix}{new_counter}"
        # ── Invoice number (new, same rolling pattern) ───────────────────────
        if not self.invoice_number:
            prefix = f"INV-{self.sale_date.strftime('%Y%m%d')}-"
            last = SaleTransaction.objects.filter(
                invoice_number__startswith=prefix).order_by('-invoice_number').first()
            counter = (int(last.invoice_number.split('-')[-1]) + 1) if last else 1
            self.invoice_number = f"{prefix}{str(counter).zfill(4)}"
        super().save(*args, **kwargs)


class SaleItem(models.Model):
    transaction = models.ForeignKey(SaleTransaction, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)  # actual selling price (snapshot)
    original_unit_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Standard selling price at sale time. Falls back to unit_price if unset (legacy rows).")
    item_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0,
        help_text="Product-level discount (fixed amount) applied to this line.")

    def __str__(self):
        return f"{self.product.name} x {self.quantity}"

    @property
    def effective_original_price(self):
        return self.original_unit_price if self.original_unit_price is not None else self.unit_price

    @property
    def subtotal(self):
        """Quantity × original unit price (gross)."""
        return Decimal(self.effective_original_price * self.quantity).quantize(Decimal('0.01'))

    @property
    def discount_applied(self):
        return Decimal(self.item_discount)

    @property
    def net_amount(self):
        return max(Decimal('0.00'), self.subtotal - self.discount_applied)

    class Meta:
        verbose_name = "Sale Item"
        verbose_name_plural = "Sale Items"


class SaleApprovalAudit(models.Model):
    """Extra-granular approval trail for sales (who/when/decision)."""
    transaction = models.ForeignKey(SaleTransaction, on_delete=models.CASCADE, related_name='approval_events')
    action = models.CharField(max_length=20, choices=[('approved', 'Approved'), ('rejected', 'Rejected')])
    by_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    at = models.DateTimeField(auto_now_add=True)
    note = models.TextField(blank=True)

    def __str__(self):
        return f"{self.transaction.transaction_id} {self.action} by {self.by_user}"
