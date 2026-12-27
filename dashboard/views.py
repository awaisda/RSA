from decimal import Decimal
from django.shortcuts import render, get_object_or_404
from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum, Count, F, Q
from django.utils import timezone
from django.http import JsonResponse
from django.views import View
from datetime import timedelta, date
from inventory.models import Product, StockAdjustment
from sales.models import SaleTransaction, SaleItem
from accounts.models import UserProfile, is_admin


def _completed(user=None, admin=False, **kw):
    qs = SaleTransaction.objects.filter(status='completed', **kw)
    if not admin:
        qs = qs.filter(recorded_by=user)
    return qs


def _revenue(txns):
    return sum(t.final_payable for t in txns)


class DashboardView(LoginRequiredMixin, ListView):
    template_name = 'dashboard/home.html'
    context_object_name = 'recent_transactions'

    def get_queryset(self):
        user = self.request.user
        admin = is_admin(user)
        qs = _completed(user, admin)
        if admin:
            return qs.select_related('recorded_by', 'customer')[:5]
        return qs.select_related('recorded_by', 'customer')[:5]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        admin = is_admin(user)
        today = timezone.now().date()
        start_of_month = today.replace(day=1)

        admin_rows = None
        if admin:
            # ── Manager overview for the admin dashboard ────────────────────
            admin_rows = []
            for prof in UserProfile.objects.filter(role='manager').select_related('user'):
                txns = _completed(recorded_by=prof.user)
                admin_rows.append({
                    'profile': prof,
                    'sales_count': txns.count(),
                    'revenue': _revenue(txns),
                    'discounts': sum(t.total_discount for t in txns),
                })

        # ── Role-scoped sales sets ───────────────────────────────────────────
        txns_today = _completed(user, admin, sale_date=today)
        week_start = today - timedelta(days=today.weekday())
        txns_week = _completed(user, admin, sale_date__gte=week_start)
        txns_month = _completed(user, admin, sale_date__gte=start_of_month)
        txns_all = _completed(user, admin)

        pending = SaleTransaction.objects.filter(status='pending')
        pending = pending if admin else pending.filter(recorded_by=user)

        context.update({
            'today_sales_count': txns_today.count(),
            'today_revenue': _revenue(txns_today),
            'week_revenue': _revenue(txns_week),
            'week_sales_count': txns_week.count(),
            'month_revenue': _revenue(txns_month),
            'month_sales_count': txns_month.count(),
            'all_time_revenue': _revenue(txns_all),
            'total_discounts': sum(t.total_discount for t in txns_all),
            'pending_sales': pending.select_related('recorded_by', 'customer')
                                    .prefetch_related('items__product')[:10],
            'pending_count': pending.count(),
            'invoice_count': txns_all.count(),
            'admin_rows': admin_rows,
        })

        if admin:
            context['total_managers'] = UserProfile.objects.filter(role='manager').count()
            context['active_managers'] = UserProfile.objects.filter(
                role='manager', user__is_active=True).count()
            context['inactive_managers'] = context['total_managers'] - context['active_managers']
            context['total_products'] = Product.objects.filter(is_active=True).count()

            # Product-wise sales (this month)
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

            # Sales trend (last 7 days) for admin chart
            trend = []
            for i in range(6, -1, -1):
                d = today - timedelta(days=i)
                day_txns = _completed(sale_date=d)
                trend.append({
                    'label': d.strftime('%a'),
                    'revenue': float(_revenue(day_txns)),
                    'count': day_txns.count(),
                })
            context['sales_trend'] = trend
            context['trend_max'] = max([t['revenue'] for t in trend] + [1])
        else:
            # Manager: own invoices summary
            context['my_invoices'] = txns_all.select_related('customer')[:5]
            context['total_products'] = None

        # Insights Section (admin) — preserved engine
        if admin:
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
