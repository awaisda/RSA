import random
import string
from django.db import models
from django.contrib.auth.models import User
from django.utils.text import slugify

class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name

class Product(models.Model):
    name = models.CharField(max_length=200)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name='products')
    sku = models.CharField(max_length=100, unique=True, blank=True)
    description = models.TextField(blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=10)
    is_active = models.BooleanField(default=True)
    last_alerted = models.DateTimeField(null=True, blank=True)  # for email cooldown
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.sku})"

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.low_stock_threshold

    def save(self, *args, **kwargs):
        if not self.sku:
            cat_prefix = slugify(self.category.name)[:4].upper() if self.category else "GEN"
            random_digits = ''.join(random.choices(string.digits, k=6))
            self.sku = f"PRD-{cat_prefix}-{random_digits}"
            # Ensure uniqueness
            while Product.objects.filter(sku=self.sku).exists():
                random_digits = ''.join(random.choices(string.digits, k=6))
                self.sku = f"PRD-{cat_prefix}-{random_digits}"
        super().save(*args, **kwargs)

class StockAdjustment(models.Model):
    ADJUSTMENT_TYPES = [
        ('restock', 'Restock'),
        ('damage', 'Damage'),
        ('return', 'Return'),
        ('correction', 'Correction'),
    ]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='adjustments')
    adjustment_type = models.CharField(max_length=20, choices=ADJUSTMENT_TYPES)
    quantity_change = models.IntegerField() # positive = add, negative = remove
    note = models.TextField(blank=True)
    adjusted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    adjusted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.adjustment_type} - {self.product.name} ({self.quantity_change})"
