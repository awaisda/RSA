from django.urls import path
from . import views

app_name = 'inventory'

urlpatterns = [
    # Categories
    path('categories/', views.CategoryListView.as_view(), name='category_list'),
    path('categories/create/', views.CategoryCreateView.as_view(), name='category_create'),
    path('categories/<int:pk>/edit/', views.CategoryUpdateView.as_view(), name='category_edit'),
    path('categories/<int:pk>/delete/', views.CategoryDeleteView.as_view(), name='category_delete'),
    
    # Products
    path('products/', views.ProductListView.as_view(), name='product_list'),
    path('products/create/', views.ProductCreateView.as_view(), name='product_create'),
    path('products/<int:pk>/', views.ProductDetailView.as_view(), name='product_detail'),
    path('products/<int:pk>/edit/', views.ProductUpdateView.as_view(), name='product_edit'),
    path('products/<int:pk>/delete/', views.ProductDeleteView.as_view(), name='product_delete'),
    path('products/<int:pk>/adjust-stock/', views.adjust_stock, name='adjust_stock'),
    
    # Adjustments & Low Stock
    path('stock-adjustments/', views.StockAdjustmentListView.as_view(), name='adjustment_list'),
    path('low-stock/', views.LowStockListView.as_view(), name='low_stock'),

    # AI Restock Engine
    path('restock-engine/', views.RestockEngineView.as_view(), name='restock_engine'),
]
