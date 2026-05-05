"""
AI Engine — Demand Forecasting & Restock Intelligence
=====================================================
Pure-Python, no external ML libraries required.
All calculations use rolling sales data from SaleItem records.
"""
from django.utils import timezone
from datetime import timedelta
from django.db.models import Sum


def get_sales_velocity(product, days: int = 30) -> float:
    """
    Average units sold per day over the last `days` days.
    Returns 0.0 if no sales data exists.
    """
    from sales.models import SaleItem
    since = timezone.now().date() - timedelta(days=days)
    result = SaleItem.objects.filter(
        product=product,
        transaction__sale_date__gte=since,
        transaction__status='completed',
    ).aggregate(total=Sum('quantity'))['total'] or 0
    return round(result / days, 4)


def get_days_of_stock(product, days: int = 30) -> float:
    """
    Estimated days until stock runs out based on current velocity.
    Returns float('inf') if velocity is zero (no sales → no depletion).
    """
    velocity = get_sales_velocity(product, days)
    if velocity == 0:
        return float('inf')
    return round(product.stock_quantity / velocity, 1)


def get_urgency_tag(days_of_stock: float) -> str:
    """
    Returns 'critical', 'low', or 'ok' based on days of stock remaining.
    - critical : ≤ 7 days
    - low      : ≤ 14 days
    - ok       : > 14 days (or infinite — no sales history)
    """
    if days_of_stock == float('inf'):
        return 'ok'
    if days_of_stock <= 7:
        return 'critical'
    if days_of_stock <= 14:
        return 'low'
    return 'ok'


def get_demand_forecast(product, horizon_days: int = 30) -> dict:
    """
    Projects demand over the next `horizon_days` using a 30-day rolling average.
    Returns a dict with velocity, projected demand, and restock recommendation.
    """
    velocity = get_sales_velocity(product, days=30)
    projected_demand = round(velocity * horizon_days)
    restock_needed = max(0, projected_demand - product.stock_quantity)

    return {
        'product': product,
        'velocity_per_day': velocity,
        'projected_demand': projected_demand,
        'current_stock': product.stock_quantity,
        'restock_needed': restock_needed,
        'days_of_stock': get_days_of_stock(product),
        'urgency': get_urgency_tag(get_days_of_stock(product)),
    }


def get_restock_report(days: int = 30):
    """
    Returns a list of forecast dicts for all active products,
    sorted by urgency (critical first).
    """
    from inventory.models import Product
    products = Product.objects.filter(is_active=True).select_related('category')
    urgency_order = {'critical': 0, 'low': 1, 'ok': 2}
    report = [get_demand_forecast(p, days) for p in products]
    report.sort(key=lambda x: urgency_order.get(x['urgency'], 3))
    return report
