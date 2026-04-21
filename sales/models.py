from django.db import models
from django.contrib.auth.models import User
from datetime import date
from inventory.models import Product

class SaleTransaction(models.Model):
    STATUS_CHOICES = [
        ('completed', 'Completed'),
        ('refunded', 'Refunded'),
        ('pending', 'Pending'),
    ]
    transaction_id = models.CharField(max_length=20, unique=True, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    sale_date = models.DateField(default=date.today)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='completed')
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0) # Changed from max_digits=5 to 10 for consistency
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.transaction_id} ({self.sale_date})"

    @property
    def total_revenue(self):
        # Revenue = sum of subtotals - absolute discount (or percentage?)
        # Requirements say: Revenue = sum of (unit_price × quantity) for all items, minus discount
        items_total = sum(item.subtotal for item in self.items.all())
        return items_total - self.discount

    def save(self, *args, **kwargs):
        if not self.transaction_id:
            today_str = date.today().strftime('%Y%m%d')
            prefix = f"TXN-{today_str}-"
            last_txn = SaleTransaction.objects.filter(transaction_id__startswith=prefix).order_by('-transaction_id').first()
            if last_txn:
                last_counter = int(last_txn.transaction_id.split('-')[-1])
                new_counter = str(last_counter + 1).zfill(4)
            else:
                new_counter = "0001"
            self.transaction_id = f"{prefix}{new_counter}"
        super().save(*args, **kwargs)

class SaleItem(models.Model):
    transaction = models.ForeignKey(SaleTransaction, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2) # snapshot at sale time

    def __str__(self):
        return f"{self.product.name} x {self.quantity}"

    @property
    def subtotal(self):
        return self.quantity * self.unit_price
    
    class Meta:
        verbose_name = "Sale Item"
        verbose_name_plural = "Sale Items"
