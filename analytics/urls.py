from django.urls import path
from . import views

app_name = 'analytics'

urlpatterns = [
    path('revenue-trend/', views.RevenueTrendView.as_view(), name='revenue_trend'),
    path('profitability/', views.ProfitabilityReportView.as_view(), name='profitability'),
    path('sales-patterns/', views.SalesPatternsView.as_view(), name='sales_patterns'),
]
