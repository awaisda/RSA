from django.urls import path
from . import views

app_name = 'reports'

urlpatterns = [
    path('sales/', views.SalesReportView.as_view(), name='sales_report'),
    path('sales/export/', views.ExportSalesReportView.as_view(), name='export_sales'),
    path('inventory/', views.InventoryReportView.as_view(), name='inventory_report'),
    path('stock-movement/', views.StockMovementReportView.as_view(), name='stock_movement_report'),
]
