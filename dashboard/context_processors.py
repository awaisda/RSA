from django.db.models import F
from django.conf import settings

def low_stock_alerts(request):
    if not request.user.is_authenticated:
        return {'low_stock_count': 0, 'CURRENCY_SYMBOL': getattr(settings, 'CURRENCY_SYMBOL', 'PKR')}
    
    try:
        from inventory.models import Product
        low_stock_count = Product.objects.filter(
            stock_quantity__lte=F('low_stock_threshold'),
            is_active=True
        ).count()
    except Exception:
        low_stock_count = 0
        
    return {
        'low_stock_count': low_stock_count,
        'CURRENCY_SYMBOL': getattr(settings, 'CURRENCY_SYMBOL', 'PKR')
    }
