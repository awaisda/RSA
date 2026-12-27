from django.urls import path
from . import views

app_name = 'sales'

urlpatterns = [
    path('', views.SaleListView.as_view(), name='sale_list'),
    path('new/', views.SaleCreateView.as_view(), name='sale_new'),
    path('approvals/', views.ApprovalListView.as_view(), name='approval_list'),
    path('<int:pk>/', views.SaleDetailView.as_view(), name='sale_detail'),
    path('<int:pk>/receipt/', views.ReceiptView.as_view(), name='sale_receipt'),
    path('<int:pk>/invoice-pdf/', views.InvoicePdfView.as_view(), name='sale_invoice_pdf'),
    path('<int:pk>/refund/', views.SaleRefundView.as_view(), name='sale_refund'),
    path('<int:pk>/approve/', views.SaleApproveView.as_view(), name='sale_approve'),
    path('<int:pk>/reject/', views.SaleRejectView.as_view(), name='sale_reject'),

    # Customers
    path('customers/', views.CustomerListView.as_view(), name='customer_list'),
    path('customers/new/', views.CustomerCreateView.as_view(), name='customer_new'),
    path('customers/<int:pk>/edit/', views.CustomerUpdateView.as_view(), name='customer_edit'),
]
