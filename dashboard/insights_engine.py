"""
Insights Engine — computes all dashboard intelligence cards.
Returns a list of insight dicts, each with:
  {
    'id':       unique str   (for DOM targeting)
    'section':  'sales' | 'inventory' | 'profitability' | 'operational'
    'title':    str
    'summary':  str
    'detail':   str | None   (optional extra context)
    'severity': 'info' | 'warning' | 'critical' | 'success'
    'link':     str | None   (URL to relevant section)
    'icon':     Bootstrap Icons class
  }
"""
from django.utils import timezone
from django.db.models import Sum, Count, Avg, F, Q
from datetime import timedelta, date
from decimal import Decimal
from inventory.models import Product, Category
from sales.models import SaleTransaction, SaleItem


# ── helpers ───────────────────────────────────────────────────────────────────

def _velocity(product, days=30):
    """Average units/day for a product over `days` days."""
    since = timezone.now().date() - timedelta(days=days)
    total = SaleItem.objects.filter(
        product=product,
        transaction__sale_date__gte=since,
        transaction__status='completed',
    ).aggregate(t=Sum('quantity'))['t'] or 0
    return total / days


def _period_revenue(start, end):
    """Sum of total_revenue for completed transactions in [start, end]."""
    txns = SaleTransaction.objects.filter(
        status='completed',
        sale_date__gte=start,
        sale_date__lte=end,
    ).prefetch_related('items')
    return sum(t.total_revenue for t in txns)


def _product_sales(product, start, end):
    return SaleItem.objects.filter(
        product=product,
        transaction__sale_date__gte=start,
        transaction__sale_date__lte=end,
        transaction__status='completed',
    ).aggregate(t=Sum('quantity'))['t'] or 0


# ── Section: Sales ────────────────────────────────────────────────────────────

def _insight_best_worst_products():
    today = date.today()
    this_week_start = today - timedelta(days=today.weekday())
    last_week_start = this_week_start - timedelta(days=7)
    last_week_end   = this_week_start - timedelta(days=1)

    # This week sales per product
    this_week = (
        SaleItem.objects
        .filter(transaction__sale_date__gte=this_week_start, transaction__status='completed')
        .values('product__name')
        .annotate(total=Sum('quantity'))
        .order_by('-total')
    )

    if not this_week.exists():
        return {
            'id': 'best_worst', 'section': 'sales', 'severity': 'info',
            'title': 'Best / Worst Products This Week',
            'summary': 'No sales recorded this week yet.',
            'detail': None,
            'link': '/sales/', 'icon': 'bi-trophy',
        }

    best = this_week.first()
    worst = this_week.last()

    # Compare best product to last week
    best_prod = Product.objects.filter(name=best['product__name']).first()
    last_week_qty = _product_sales(best_prod, last_week_start, last_week_end) if best_prod else 0
    change_pct = 0
    if last_week_qty > 0:
        change_pct = round(((best['total'] - last_week_qty) / last_week_qty) * 100, 1)

    trend = f'+{change_pct}%' if change_pct >= 0 else f'{change_pct}%'
    sev = 'success' if change_pct >= 0 else 'warning'

    return {
        'id': 'best_worst', 'section': 'sales', 'severity': sev,
        'title': 'Best / Worst Products This Week',
        'summary': (
            f'Best: {best["product__name"]} ({best["total"]} units, {trend} vs last week)  |  '
            f'Worst: {worst["product__name"]} ({worst["total"]} units)'
        ),
        'detail': None,
        'link': '/reports/sales/', 'icon': 'bi-trophy',
    }


def _insight_sales_spikes():
    today = date.today()
    this_week_start = today - timedelta(days=7)
    last_month_start = today - timedelta(days=37)
    last_month_end   = today - timedelta(days=8)

    products = Product.objects.filter(is_active=True)
    spikes, drops = [], []

    for p in products:
        recent = _product_sales(p, this_week_start, today)
        avg_daily_30 = _velocity(p, 30)
        weekly_avg = avg_daily_30 * 7

        if weekly_avg > 0:
            ratio = recent / weekly_avg
            if ratio >= 2.0:
                spikes.append((p.name, round(ratio, 1)))
            elif ratio <= 0.5 and recent > 0:
                drops.append((p.name, round(ratio, 1)))

    if spikes:
        names = ', '.join(f'{n} ({r}x)' for n, r in spikes[:3])
        return {
            'id': 'spikes', 'section': 'sales', 'severity': 'warning',
            'title': 'Sales Spikes Detected',
            'summary': f'{len(spikes)} product(s) selling above 2x rolling average: {names}',
            'detail': 'Consider restocking these items urgently.',
            'link': '/inventory/restock-engine/', 'icon': 'bi-lightning-charge',
        }
    elif drops:
        names = ', '.join(f'{n} ({r}x)' for n, r in drops[:3])
        return {
            'id': 'spikes', 'section': 'sales', 'severity': 'info',
            'title': 'Sales Drops Detected',
            'summary': f'{len(drops)} product(s) selling below 0.5x rolling average: {names}',
            'detail': None,
            'link': '/analytics/sales-patterns/', 'icon': 'bi-lightning-charge',
        }

    return {
        'id': 'spikes', 'section': 'sales', 'severity': 'success',
        'title': 'Sales Velocity Normal',
        'summary': 'No unusual spikes or drops detected this week.',
        'detail': None,
        'link': '/analytics/sales-patterns/', 'icon': 'bi-lightning-charge',
    }


def _insight_revenue_gap():
    today = date.today()
    # Daily average over last 30 days (excluding today)
    past_30_start = today - timedelta(days=30)
    past_30_end   = today - timedelta(days=1)
    past_rev = float(_period_revenue(past_30_start, past_30_end))
    daily_avg = round(past_rev / 30, 2) if past_rev else 0

    # Today's revenue
    txns_today = SaleTransaction.objects.filter(
        sale_date=today, status='completed'
    ).prefetch_related('items')
    today_rev = float(sum(t.total_revenue for t in txns_today))
    gap = round(daily_avg - today_rev, 2)
    pct = round((today_rev / daily_avg * 100) if daily_avg > 0 else 0, 1)

    if today_rev >= daily_avg:
        return {
            'id': 'rev_gap', 'section': 'sales', 'severity': 'success',
            'title': 'Revenue vs Daily Average',
            'summary': (
                f'Today: {today_rev:,.0f} — {pct}% of daily average ({daily_avg:,.0f}). '
                f'On track!'
            ),
            'detail': None,
            'link': '/analytics/revenue-trend/', 'icon': 'bi-currency-dollar',
        }
    else:
        return {
            'id': 'rev_gap', 'section': 'sales', 'severity': 'warning',
            'title': 'Revenue Gap Today',
            'summary': (
                f'Today: {today_rev:,.0f} — only {pct}% of daily average ({daily_avg:,.0f}). '
                f'Gap: {gap:,.0f} remaining.'
            ),
            'detail': None,
            'link': '/analytics/revenue-trend/', 'icon': 'bi-currency-dollar',
        }


# ── Section: Inventory ────────────────────────────────────────────────────────

def _insight_stockout_soon():
    from inventory.ai_engine import get_days_of_stock, get_urgency_tag
    products = Product.objects.filter(is_active=True)
    at_risk = []
    for p in products:
        dos = get_days_of_stock(p)
        if dos != float('inf') and dos <= 7:
            at_risk.append((p.name, round(dos, 1)))

    at_risk.sort(key=lambda x: x[1])

    if not at_risk:
        return {
            'id': 'stockout', 'section': 'inventory', 'severity': 'success',
            'title': 'Stock-Out Risk',
            'summary': 'No products predicted to run out within 7 days.',
            'detail': None,
            'link': '/inventory/restock-engine/', 'icon': 'bi-box-seam',
        }

    names = ', '.join(f'{n} ({d}d)' for n, d in at_risk[:4])
    sev = 'critical' if any(d <= 3 for _, d in at_risk) else 'warning'
    return {
        'id': 'stockout', 'section': 'inventory', 'severity': sev,
        'title': 'Stock-Out Risk (7 days)',
        'summary': f'{len(at_risk)} product(s) running out soon: {names}',
        'detail': 'Restock these immediately.',
        'link': '/inventory/restock-engine/', 'icon': 'bi-box-seam',
    }


def _insight_dead_stock():
    since = timezone.now().date() - timedelta(days=30)
    sold_ids = SaleItem.objects.filter(
        transaction__sale_date__gte=since,
        transaction__status='completed',
    ).values_list('product_id', flat=True).distinct()

    dead = Product.objects.filter(
        is_active=True,
        stock_quantity__gt=0,
    ).exclude(id__in=sold_ids)

    if not dead.exists():
        return {
            'id': 'dead_stock', 'section': 'inventory', 'severity': 'success',
            'title': 'Dead Stock',
            'summary': 'All stocked products have sold at least once in 30 days.',
            'detail': None,
            'link': '/inventory/products/', 'icon': 'bi-archive',
        }

    sample = ', '.join(p.name for p in dead[:3])
    return {
        'id': 'dead_stock', 'section': 'inventory', 'severity': 'warning',
        'title': 'Dead Stock Detected',
        'summary': f'{dead.count()} product(s) with zero sales in 30 days: {sample}{"…" if dead.count() > 3 else ""}',
        'detail': 'Consider discounting or returning these items to supplier.',
        'link': '/inventory/products/', 'icon': 'bi-archive',
    }


def _insight_overstock():
    since = timezone.now().date() - timedelta(days=30)
    products = Product.objects.filter(is_active=True)
    overstocked = []

    for p in products:
        demand_30 = SaleItem.objects.filter(
            product=p,
            transaction__sale_date__gte=since,
            transaction__status='completed',
        ).aggregate(t=Sum('quantity'))['t'] or 0

        if demand_30 > 0 and p.stock_quantity > (3 * demand_30):
            overstocked.append((p.name, p.stock_quantity, demand_30))

    if not overstocked:
        return {
            'id': 'overstock', 'section': 'inventory', 'severity': 'info',
            'title': 'Overstock Check',
            'summary': 'No significantly overstocked items detected.',
            'detail': None,
            'link': '/reports/inventory/', 'icon': 'bi-boxes',
        }

    sample = ', '.join(f'{n} ({s} stocked / {d} sold)' for n, s, d in overstocked[:3])
    return {
        'id': 'overstock', 'section': 'inventory', 'severity': 'info',
        'title': 'Overstocked Items',
        'summary': f'{len(overstocked)} item(s) holding >3x monthly demand: {sample}',
        'detail': 'Consider reducing reorder quantities or running promotions.',
        'link': '/reports/inventory/', 'icon': 'bi-boxes',
    }


# ── Section: Profitability ────────────────────────────────────────────────────

def _insight_margin_leaders():
    products = Product.objects.filter(is_active=True, unit_price__gt=0)
    margins = []
    for p in products:
        m = float((p.unit_price - p.cost_price) / p.unit_price * 100)
        margins.append((p.name, round(m, 1)))
    margins.sort(key=lambda x: x[1], reverse=True)

    top3  = margins[:3]
    bot3  = margins[-3:][::-1]
    loss  = [(n, m) for n, m in margins if m < 0]

    top_str = ', '.join(f'{n} ({m}%)' for n, m in top3)
    bot_str = ', '.join(f'{n} ({m}%)' for n, m in bot3)

    if loss:
        return {
            'id': 'margins', 'section': 'profitability', 'severity': 'critical',
            'title': 'Products Sold at a Loss',
            'summary': f'{len(loss)} product(s) have negative margin: ' +
                       ', '.join(f'{n} ({m}%)' for n, m in loss[:3]),
            'detail': f'Top earners: {top_str}',
            'link': '/analytics/profitability/', 'icon': 'bi-graph-down-arrow',
        }

    return {
        'id': 'margins', 'section': 'profitability', 'severity': 'info',
        'title': 'Margin Leaders vs Laggards',
        'summary': f'Top: {top_str}  |  Bottom: {bot_str}',
        'detail': None,
        'link': '/analytics/profitability/', 'icon': 'bi-graph-up-arrow',
    }


def _insight_category_profit():
    since = timezone.now().date() - timedelta(days=30)
    categories = Category.objects.all()
    cat_profits = []

    for cat in categories:
        items = SaleItem.objects.filter(
            product__category=cat,
            transaction__sale_date__gte=since,
            transaction__status='completed',
        ).select_related('product')

        profit = sum(
            float((item.unit_price - item.product.cost_price) * item.quantity)
            for item in items
        )
        if profit != 0:
            cat_profits.append((cat.name, round(profit, 2)))

    if not cat_profits:
        return {
            'id': 'cat_profit', 'section': 'profitability', 'severity': 'info',
            'title': 'Category Profit Comparison',
            'summary': 'No sales data to compare category profits.',
            'detail': None,
            'link': '/analytics/profitability/', 'icon': 'bi-pie-chart',
        }

    cat_profits.sort(key=lambda x: x[1], reverse=True)
    best = cat_profits[0]
    worst = cat_profits[-1]

    return {
        'id': 'cat_profit', 'section': 'profitability', 'severity': 'info',
        'title': 'Category Profit (30 days)',
        'summary': (
            f'Most profitable: {best[0]} ({best[1]:,.0f})  |  '
            f'Least: {worst[0]} ({worst[1]:,.0f})'
        ),
        'detail': None,
        'link': '/analytics/profitability/', 'icon': 'bi-pie-chart',
    }


# ── Section: Operational ──────────────────────────────────────────────────────

def _insight_peak_patterns():
    since = timezone.now().date() - timedelta(days=30)
    txns = SaleTransaction.objects.filter(
        status='completed', sale_date__gte=since
    )

    hour_counts = [0] * 24
    day_counts  = [0] * 7
    days_map = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

    for t in txns:
        hour_counts[t.created_at.hour] += 1
        day_counts[t.created_at.weekday()] += 1

    peak_hour = hour_counts.index(max(hour_counts)) if any(hour_counts) else 0
    peak_day  = day_counts.index(max(day_counts)) if any(day_counts) else 0

    return {
        'id': 'peak', 'section': 'operational', 'severity': 'info',
        'title': 'Peak Selling Patterns',
        'summary': (
            f'Peak hour: {peak_hour:02d}:00  |  '
            f'Peak day: {days_map[peak_day]}  |  '
            f'Based on last 30 days'
        ),
        'detail': 'Ensure maximum staffing and stock availability during these times.',
        'link': '/analytics/sales-patterns/', 'icon': 'bi-clock-history',
    }


def _insight_alert_log():
    from django.utils.timezone import now
    cutoff = now() - __import__('datetime').timedelta(days=7)
    recently_alerted = Product.objects.filter(
        last_alerted__gte=cutoff
    ).order_by('-last_alerted')

    if not recently_alerted.exists():
        return {
            'id': 'alert_log', 'section': 'operational', 'severity': 'info',
            'title': 'Low-Stock Alert Log',
            'summary': 'No low-stock alerts sent in the last 7 days.',
            'detail': 'Run: python manage.py send_low_stock_alerts',
            'link': '/inventory/low-stock/', 'icon': 'bi-bell',
        }

    sample = ', '.join(
        f'{p.name} ({p.last_alerted.strftime("%d %b %H:%M")})'
        for p in recently_alerted[:3]
    )
    return {
        'id': 'alert_log', 'section': 'operational', 'severity': 'warning',
        'title': 'Low-Stock Alert Log (7 days)',
        'summary': f'{recently_alerted.count()} alert(s) sent: {sample}',
        'detail': None,
        'link': '/inventory/low-stock/', 'icon': 'bi-bell',
    }


def _insight_restock_urgency():
    from inventory.ai_engine import get_days_of_stock, get_urgency_tag
    products = Product.objects.filter(is_active=True)
    counts = {'critical': 0, 'low': 0, 'ok': 0}
    for p in products:
        dos = get_days_of_stock(p)
        tag = get_urgency_tag(dos)
        counts[tag] += 1

    sev = 'critical' if counts['critical'] > 0 else ('warning' if counts['low'] > 0 else 'success')
    return {
        'id': 'restock_summary', 'section': 'operational', 'severity': sev,
        'title': 'Restock Urgency Summary',
        'summary': (
            f'Critical: {counts["critical"]}  |  '
            f'Low: {counts["low"]}  |  '
            f'OK: {counts["ok"]}'
        ),
        'detail': 'Click to view full AI restock report.',
        'link': '/inventory/restock-engine/', 'icon': 'bi-robot',
    }


# ── Public entry point ────────────────────────────────────────────────────────

def compute_all_insights():
    """
    Returns all insight cards grouped by section.
    Each section is a list of insight dicts.
    """
    fns = [
        _insight_best_worst_products,
        _insight_sales_spikes,
        _insight_revenue_gap,
        _insight_stockout_soon,
        _insight_dead_stock,
        _insight_overstock,
        _insight_margin_leaders,
        _insight_category_profit,
        _insight_peak_patterns,
        _insight_alert_log,
        _insight_restock_urgency,
    ]

    insights = []
    for fn in fns:
        try:
            insights.append(fn())
        except Exception as e:
            insights.append({
                'id': fn.__name__, 'section': 'operational',
                'title': fn.__name__.replace('_insight_', '').replace('_', ' ').title(),
                'summary': f'Could not compute: {e}',
                'detail': None, 'severity': 'info',
                'link': None, 'icon': 'bi-question-circle',
            })

    # Group by section
    sections = {'sales': [], 'inventory': [], 'profitability': [], 'operational': []}
    for i in insights:
        sections.setdefault(i['section'], []).append(i)

    return sections
