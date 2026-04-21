from django.urls import path
from . import views

app_name = 'sales'

urlpatterns = [
    path('', views.SaleListView.as_view(), name='sale_list'),
    path('new/', views.SaleCreateView.as_view(), name='sale_new'),
    path('<int:pk>/', views.SaleDetailView.as_view(), name='sale_detail'),
    path('<int:pk>/receipt/', views.ReceiptView.as_view(), name='sale_receipt'),
    path('<int:pk>/refund/', views.SaleRefundView.as_view(), name='sale_refund'),
]
