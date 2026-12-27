from rest_framework import viewsets, filters
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from datetime import timedelta
from inventory.models import Product, Category, StockAdjustment
from sales.models import SaleTransaction
from accounts.models import is_admin
from . import permissions as api_permissions
from .serializers import (
    ProductSerializer, CategorySerializer,
    StockAdjustmentSerializer, SaleTransactionSerializer,
)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """List and retrieve categories."""
    queryset = Category.objects.all().order_by('name')
    serializer_class = CategorySerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['name']


class ProductViewSet(viewsets.ModelViewSet):
    """
    Full CRUD for products (writes admin-only; everyone can read).
    Extra actions:
      GET /api/v1/products/low-stock/   — products below threshold
      GET /api/v1/products/restock/     — AI restock report
    """
    queryset = Product.objects.filter(is_active=True).select_related('category').order_by('name')
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticated, api_permissions.IsAdminRole]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'sku', 'category__name', 'description']
    ordering_fields = ['name', 'stock_quantity', 'unit_price', 'created_at']

    @action(detail=False, methods=['get'], url_path='low-stock')
    def low_stock(self, request):
        from django.db.models import F
        qs = Product.objects.filter(
            is_active=True,
            stock_quantity__lte=F('low_stock_threshold')
        ).order_by('stock_quantity')
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='restock-report')
    def restock_report(self, request):
        from inventory.ai_engine import get_restock_report
        report = get_restock_report(days=30)
        return Response([{
            'product_id': r['product'].id,
            'product_name': r['product'].name,
            'sku': r['product'].sku,
            'current_stock': r['current_stock'],
            'velocity_per_day': r['velocity_per_day'],
            'days_of_stock': r['days_of_stock'] if r['days_of_stock'] != float('inf') else None,
            'projected_demand_30d': r['projected_demand'],
            'restock_needed': r['restock_needed'],
            'urgency': r['urgency'],
        } for r in report])


class StockAdjustmentViewSet(viewsets.ModelViewSet):
    """CRUD for stock adjustments. Sets adjusted_by automatically."""
    queryset = StockAdjustment.objects.all().select_related('product', 'adjusted_by').order_by('-adjusted_at')
    serializer_class = StockAdjustmentSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['product__name', 'product__sku', 'adjustment_type']

    def perform_create(self, serializer):
        serializer.save(adjusted_by=self.request.user)


class SaleTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only sales API. Managers only see their OWN transactions.
    Extra actions:
      GET /api/v1/sales/summary/   — last 30-day revenue summary
    """
    serializer_class = SaleTransactionSerializer
    permission_classes = [IsAuthenticated, api_permissions.ManagerSelfScope]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['transaction_id', 'recorded_by__username', 'status']
    ordering_fields = ['sale_date', 'created_at']

    def get_queryset(self):
        qs = SaleTransaction.objects.all().prefetch_related('items__product') \
            .select_related('customer').order_by('-created_at')
        if not is_admin(self.request.user):
            qs = qs.filter(recorded_by=self.request.user)
        return qs

    @action(detail=False, methods=['get'], url_path='summary')
    def summary(self, request):
        since = timezone.now().date() - timedelta(days=30)
        txns = self.get_queryset().filter(
            status='completed', sale_date__gte=since
        ).prefetch_related('items')
        total = sum(t.total_revenue for t in txns)
        return Response({
            'period_days': 30,
            'transaction_count': txns.count(),
            'total_revenue': float(total),
        })
