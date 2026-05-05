from django.shortcuts import render
from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum, Count, F
from django.utils import timezone
from django.http import JsonResponse
from django.views import View
from datetime import timedelta
from inventory.models import Product, StockAdjustment
from sales.models import SaleTransaction, SaleItem


class DashboardView(LoginRequiredMixin, ListView):
    template_name = 'dashboard/home.html'
    context_object_name = 'recent_transactions'

    def get_queryset(self):
        return SaleTransaction.objects.all().order_by('-created_at')[:5]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.now().date()
        start_of_month = today.replace(day=1)

        # Summary Cards
        context['total_products'] = Product.objects.filter(is_active=True).count()
        context['today_sales_count'] = SaleTransaction.objects.filter(
            sale_date=today, status='completed'
        ).count()

        # Today's Revenue
        today_txns = SaleTransaction.objects.filter(
            sale_date=today, status='completed'
        ).prefetch_related('items')
        context['today_revenue'] = sum(txn.total_revenue for txn in today_txns)

        context['low_stock_count'] = Product.objects.filter(
            stock_quantity__lte=F('low_stock_threshold'), is_active=True
        ).count()

        # Top Selling Products (This Month)
        context['top_products'] = SaleItem.objects.filter(
            transaction__sale_date__gte=start_of_month,
            transaction__status='completed'
        ).values('product__name', 'product__sku').annotate(
            total_sold=Sum('quantity')
        ).order_by('-total_sold')[:5]

        # Low Stock Alerts List
        context['low_stock_list'] = Product.objects.filter(
            stock_quantity__lte=F('low_stock_threshold'), is_active=True
        ).order_by('stock_quantity')[:5]

        # Recent Stock Adjustments
        context['recent_adjustments'] = StockAdjustment.objects.all()\
            .select_related('product', 'adjusted_by').order_by('-adjusted_at')[:5]

        # Insights Section
        from .insights_engine import compute_all_insights
        context['insights'] = compute_all_insights()

        return context


class InsightsRefreshView(LoginRequiredMixin, View):
    """AJAX endpoint — returns fresh insights as JSON for the refresh button."""

    def get(self, request):
        from .insights_engine import compute_all_insights
        sections = compute_all_insights()
        # Flatten for JSON serialisation
        flat = []
        for section_name, cards in sections.items():
            for card in cards:
                flat.append({**card, 'section': section_name})
        return JsonResponse({'insights': flat})
