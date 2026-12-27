from django.db.models import Q, F
from django.db.models import Sum
from django.utils import timezone
from datetime import timedelta, date
from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from inventory.models import Product, Category
from sales.models import SaleTransaction, SaleItem
from accounts.models import is_admin
import json


def _scoped_completed(request):
    """Completed sales scoped by role: managers only see their own."""
    from accounts.models import is_admin
    qs = SaleTransaction.objects.filter(status='completed')
    if not is_admin(request.user):
        qs = qs.filter(recorded_by=request.user)
    return qs


class RevenueTrendView(LoginRequiredMixin, TemplateView):
    """
    12-month revenue trend with month-over-month growth %.
    Returns chart-ready JSON in context.
    """
    template_name = 'analytics/revenue_trend.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.now().date()

        labels = []
        revenues = []
        growth_rates = []

        prev_revenue = None
        for i in range(11, -1, -1):
            # First day of the month i months ago
            ref = (today.replace(day=1) - timedelta(days=1)).replace(day=1) if i == 0 else today
            # Calculate month boundaries
            month_start = (today - timedelta(days=i * 30)).replace(day=1)
            if i == 0:
                month_start = today.replace(day=1)
            # End of that month
            if month_start.month == 12:
                month_end = month_start.replace(year=month_start.year + 1, month=1, day=1)
            else:
                month_end = month_start.replace(month=month_start.month + 1, day=1)

            txns = _scoped_completed(self.request).filter(
                sale_date__gte=month_start,
                sale_date__lt=month_end,
            ).prefetch_related('items')

            month_rev = float(sum(t.total_revenue for t in txns))
            label = month_start.strftime('%b %Y')
            labels.append(label)
            revenues.append(round(month_rev, 2))

            if prev_revenue is not None and prev_revenue > 0:
                growth = round(((month_rev - prev_revenue) / prev_revenue) * 100, 1)
            elif prev_revenue == 0 and month_rev > 0:
                growth = 100.0
            else:
                growth = 0.0
            growth_rates.append(growth)
            prev_revenue = month_rev

        context['chart_labels'] = json.dumps(labels)
        context['chart_revenues'] = json.dumps(revenues)
        context['chart_growth'] = json.dumps(growth_rates)
        context['total_revenue'] = sum(revenues)
        context['avg_monthly'] = round(sum(revenues) / 12, 2) if revenues else 0

        # Current vs previous month
        if len(revenues) >= 2:
            context['current_month_revenue'] = revenues[-1]
            context['mom_growth'] = growth_rates[-1]
        else:
            context['current_month_revenue'] = 0
            context['mom_growth'] = 0

        return context


class ProfitabilityReportView(LoginRequiredMixin, TemplateView):
    """
    Per-product profitability: margin = (unit_price - cost_price) / unit_price * 100
    Color-coded badges: green >40%, yellow 20-40%, red <20%
    """
    template_name = 'analytics/profitability.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        products = Product.objects.filter(is_active=True).select_related('category').order_by('category__name', 'name')

        report = []
        for p in products:
            if p.unit_price > 0:
                margin = float(((p.unit_price - p.cost_price) / p.unit_price) * 100)
            else:
                margin = 0.0

            if margin >= 40:
                badge = 'success'
                label = 'High'
            elif margin >= 20:
                badge = 'warning'
                label = 'Medium'
            else:
                badge = 'danger'
                label = 'Low'

            # Units sold last 30 days
            since = timezone.now().date() - timedelta(days=30)
            units_filter = SaleItem.objects.filter(
                transaction__sale_date__gte=since,
                transaction__status='completed'
            )
            if not is_admin(self.request):
                units_filter = units_filter.filter(transaction__recorded_by=self.request.user)
            units_sold = units_filter.filter(
                product=p
            ).aggregate(total=Sum('quantity'))['total'] or 0

            profit_per_unit = float(p.unit_price - p.cost_price)
            total_profit_30d = round(profit_per_unit * units_sold, 2)

            report.append({
                'product': p,
                'margin': round(margin, 1),
                'badge': badge,
                'label': label,
                'profit_per_unit': round(profit_per_unit, 2),
                'units_sold_30d': units_sold,
                'total_profit_30d': total_profit_30d,
            })

        # Summary stats
        if report:
            avg_margin = round(sum(r['margin'] for r in report) / len(report), 1)
        else:
            avg_margin = 0

        context['report'] = report
        context['avg_margin'] = avg_margin
        context['high_count'] = sum(1 for r in report if r['badge'] == 'success')
        context['medium_count'] = sum(1 for r in report if r['badge'] == 'warning')
        context['low_count'] = sum(1 for r in report if r['badge'] == 'danger')
        context['total_profit_30d'] = sum(r['total_profit_30d'] for r in report)
        return context


class SalesPatternsView(LoginRequiredMixin, TemplateView):
    """
    Sales patterns:
    - Hourly heatmap (last 30 days, hour × day-of-week grid)
    - Category breakdown
    - Peak day detection
    """
    template_name = 'analytics/sales_patterns.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        since = timezone.now().date() - timedelta(days=30)

        completed_txns = _scoped_completed(self.request).filter(
            sale_date__gte=since,
        ).prefetch_related('items__product__category')

        # ── Hourly heatmap data (hour 0-23 × weekday 0=Mon..6=Sun) ──────────
        heatmap = [[0] * 24 for _ in range(7)]  # [weekday][hour]
        day_totals = [0] * 7
        days_map = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

        for txn in completed_txns:
            dt = txn.created_at
            weekday = dt.weekday()   # 0=Mon
            hour = dt.hour
            heatmap[weekday][hour] += 1
            day_totals[weekday] += 1

        # Flatten for Chart.js
        heatmap_data = []
        for d in range(7):
            for h in range(24):
                if heatmap[d][h] > 0:
                    heatmap_data.append({'x': h, 'y': d, 'v': heatmap[d][h]})

        peak_day_idx = day_totals.index(max(day_totals)) if any(day_totals) else 0
        context['peak_day'] = days_map[peak_day_idx]
        context['heatmap_data'] = json.dumps(heatmap_data)
        context['day_labels'] = json.dumps(days_map)
        context['day_totals'] = json.dumps(day_totals)

        # ── Category breakdown ────────────────────────────────────────────────
        cat_sales = {}
        for txn in completed_txns:
            for item in txn.items.all():
                cat_name = item.product.category.name if item.product.category else 'Uncategorized'
                cat_sales[cat_name] = cat_sales.get(cat_name, 0) + item.quantity

        sorted_cats = sorted(cat_sales.items(), key=lambda x: x[1], reverse=True)
        context['cat_labels'] = json.dumps([c[0] for c in sorted_cats])
        context['cat_values'] = json.dumps([c[1] for c in sorted_cats])

        # ── Summary ───────────────────────────────────────────────────────────
        context['total_txns_30d'] = completed_txns.count()
        context['period_days'] = 30

        return context
