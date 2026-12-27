from rest_framework import serializers
from inventory.models import Product, Category, StockAdjustment
from sales.models import SaleTransaction, SaleItem
from django.contrib.auth.models import User


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'description', 'created_at']
        read_only_fields = ['created_at']


class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    margin_pct = serializers.SerializerMethodField()
    urgency_tag = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id', 'name', 'sku', 'description', 'category', 'category_name',
            'unit_price', 'cost_price', 'margin_pct',
            'stock_quantity', 'low_stock_threshold', 'is_low_stock',
            'is_active', 'urgency_tag', 'created_at', 'updated_at',
        ]
        read_only_fields = ['sku', 'created_at', 'updated_at', 'is_low_stock']

    def get_margin_pct(self, obj):
        if obj.unit_price > 0:
            return round(float((obj.unit_price - obj.cost_price) / obj.unit_price * 100), 2)
        return 0.0

    def get_urgency_tag(self, obj):
        from inventory.ai_engine import get_days_of_stock, get_urgency_tag
        dos = get_days_of_stock(obj)
        return get_urgency_tag(dos)


class StockAdjustmentSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    adjusted_by_username = serializers.CharField(source='adjusted_by.username', read_only=True)

    class Meta:
        model = StockAdjustment
        fields = [
            'id', 'product', 'product_name', 'adjustment_type',
            'quantity_change', 'note', 'adjusted_by', 'adjusted_by_username', 'adjusted_at',
        ]
        read_only_fields = ['adjusted_at', 'adjusted_by', 'adjusted_by_username']


class SaleItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    original_unit_price = serializers.DecimalField(
        source='effective_original_price', max_digits=10, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_name', 'product_sku', 'quantity',
                  'unit_price', 'original_unit_price', 'item_discount', 'subtotal']


class SaleTransactionSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    total_revenue = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    final_payable = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    recorded_by_username = serializers.CharField(source='recorded_by.username', read_only=True)
    customer_name = serializers.CharField(source='customer.name', read_only=True)

    class Meta:
        model = SaleTransaction
        fields = [
            'id', 'transaction_id', 'invoice_number', 'recorded_by', 'recorded_by_username',
            'customer', 'customer_name', 'sale_date', 'status', 'discount',
            'approval_reason', 'approved_by', 'rejected_by', 'notes',
            'items', 'total_revenue', 'final_payable', 'created_at',
        ]
        read_only_fields = ['transaction_id', 'invoice_number', 'created_at',
                            'total_revenue', 'final_payable']
