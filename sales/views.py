import json
from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import ListView, DetailView, CreateView, View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, F
from inventory.models import Product
from .models import SaleTransaction, SaleItem
from accounts.decorators import role_required
from django.utils.decorators import method_decorator

class SaleListView(LoginRequiredMixin, ListView):
    model = SaleTransaction
    template_name = 'sales/sale_list.html'
    context_object_name = 'sales'
    paginate_by = 25
    
    def get_queryset(self):
        queryset = SaleTransaction.objects.all().prefetch_related('items').order_by('-created_at')

        # Smart Search: transaction ID, product name, or recorded-by username
        search = self.request.GET.get('search', '').strip()
        if search:
            queryset = queryset.filter(
                Q(transaction_id__icontains=search) |
                Q(items__product__name__icontains=search) |
                Q(items__product__sku__icontains=search) |
                Q(recorded_by__username__icontains=search)
            ).distinct()

        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)

        return queryset

class SaleDetailView(LoginRequiredMixin, DetailView):
    model = SaleTransaction
    template_name = 'sales/sale_detail.html'
    context_object_name = 'sale'

class SaleCreateView(LoginRequiredMixin, View):
    template_name = 'sales/sale_form.html'
    
    def get(self, request):
        products = Product.objects.filter(is_active=True, stock_quantity__gt=0)
        return render(request, self.template_name, {'products': products})
    
    @transaction.atomic
    def post(self, request):
        try:
            # Parse JSON data from hidden input or raw post
            data = json.loads(request.POST.get('sale_data'))
            
            # 1. Create Transaction
            txn = SaleTransaction.objects.create(
                recorded_by=request.user,
                discount=data.get('discount', 0),
                notes=data.get('notes', ''),
                status='completed'
            )
            
            items = data.get('items', [])
            if not items:
                raise ValueError("No items in sale.")
                
            for item in items:
                product_id = item.get('product_id')
                quantity = int(item.get('quantity'))
                
                # Use select_for_update to prevent race conditions (Atomic stock deduction)
                product = Product.objects.select_for_update().get(id=product_id)
                
                if product.stock_quantity < quantity:
                    raise ValueError(f"Insufficient stock for {product.name}. Available: {product.stock_quantity}")
                
                # Record Sale Item
                SaleItem.objects.create(
                    transaction=txn,
                    product=product,
                    quantity=quantity,
                    unit_price=product.unit_price # Snapshot price
                )
                
                # Deduct Stock
                product.stock_quantity -= quantity
                product.save()
                
            messages.success(request, f"Sale recorded successfully! Transaction: {txn.transaction_id}")
            return JsonResponse({'success': True, 'redirect_url': reverse_lazy('sales:sale_detail', kwargs={'pk': txn.id})})
            
        except Exception as e:
            # Atomic transaction will rollback on exception
            return JsonResponse({'success': False, 'message': str(e)})

@method_decorator(role_required('admin'), name='dispatch')
class SaleRefundView(LoginRequiredMixin, View):
    @transaction.atomic
    def post(self, request, pk):
        txn = get_object_or_404(SaleTransaction, pk=pk)
        
        if txn.status == 'refunded':
            messages.warning(request, "This transaction is already refunded.")
            return redirect('sales:sale_detail', pk=pk)
            
        # Restore stock
        for item in txn.items.all():
            product = item.product
            product.stock_quantity += item.quantity
            product.save()
            
        txn.status = 'refunded'
        txn.save()
        
        messages.success(request, f"Transaction {txn.transaction_id} has been refunded and stock restored.")
        return redirect('sales:sale_detail', pk=pk)

class ReceiptView(LoginRequiredMixin, DetailView):
    model = SaleTransaction
    template_name = 'sales/receipt.html'
    context_object_name = 'sale'
