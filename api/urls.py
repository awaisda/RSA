from rest_framework.routers import DefaultRouter
from .viewsets import (
    CategoryViewSet, ProductViewSet,
    StockAdjustmentViewSet, SaleTransactionViewSet,
)

router = DefaultRouter()
router.register(r'categories', CategoryViewSet, basename='category')
router.register(r'products', ProductViewSet, basename='product')
router.register(r'stock-adjustments', StockAdjustmentViewSet, basename='stock-adjustment')
router.register(r'sales', SaleTransactionViewSet, basename='sale')

urlpatterns = router.urls
