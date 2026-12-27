from django.db.models import F
from django.conf import settings


def common_badges(request):
    """Global sidebar/navbar badges: low-stock (all roles) + pending approvals (admins)."""
    if not request.user.is_authenticated:
        return {'low_stock_count': 0, 'pending_approval_count': 0,
                'CURRENCY_SYMBOL': getattr(settings, 'CURRENCY_SYMBOL', 'PKR'),
                'is_admin_user': False}

    from accounts.models import is_admin

    low_stock_count = 0
    pending_approval_count = 0
    try:
        from inventory.models import Product
        low_stock_count = Product.objects.filter(
            stock_quantity__lte=F('low_stock_threshold'),
            is_active=True
        ).count()
    except Exception:
        pass
    try:
        from sales.models import SaleTransaction
        if is_admin(request.user):
            pending_approval_count = SaleTransaction.objects.filter(status='pending').count()
        else:
            pending_approval_count = SaleTransaction.objects.filter(
                status='pending', recorded_by=request.user).count()
    except Exception:
        pass

    return {
        'low_stock_count': low_stock_count,
        'pending_approval_count': pending_approval_count,
        'CURRENCY_SYMBOL': getattr(settings, 'CURRENCY_SYMBOL', 'PKR'),
        'is_admin_user': is_admin(request.user),
    }


def low_stock_alerts(request):
    """Backward-compatible alias — settings still reference the old name."""
    return common_badges(request)
