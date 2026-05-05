from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.contrib import messages
from django.db.models import Q
from .models import Category, Product, StockAdjustment
from .forms import CategoryForm, ProductForm, StockAdjustmentForm
from accounts.decorators import role_required
from django.utils.decorators import method_decorator

# --- Category Views ---

class CategoryListView(LoginRequiredMixin, ListView):
    model = Category
    template_name = 'inventory/category_list.html'
    context_object_name = 'categories'
    paginate_by = 10

class CategoryCreateView(LoginRequiredMixin, CreateView):
    model = Category
    form_class = CategoryForm
    template_name = 'inventory/category_form.html'
    success_url = reverse_lazy('inventory:category_list')

    def form_valid(self, form):
        messages.success(self.request, "Category created successfully.")
        return super().form_valid(form)

class CategoryUpdateView(LoginRequiredMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'inventory/category_form.html'
    success_url = reverse_lazy('inventory:category_list')

    def form_valid(self, form):
        messages.success(self.request, "Category updated successfully.")
        return super().form_valid(form)

class CategoryDeleteView(LoginRequiredMixin, DeleteView):
    model = Category
    template_name = 'inventory/category_confirm_delete.html'
    success_url = reverse_lazy('inventory:category_list')

    def delete(self, request, *args, **kwargs):
        category = self.get_object()
        if category.products.exists():
            messages.error(request, "Cannot delete category with associated products.")
            return redirect('inventory:category_list')
        messages.success(request, "Category deleted successfully.")
        return super().delete(request, *args, **kwargs)

# --- Product Views ---

class ProductListView(LoginRequiredMixin, ListView):
    model = Product
    template_name = 'inventory/product_list.html'
    context_object_name = 'products'
    paginate_by = 25

    def get_queryset(self):
        from django.db.models import F
        queryset = Product.objects.all().select_related('category')

        # Smart Search: name, SKU, category name, or description
        search = self.request.GET.get('search', '').strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) |
                Q(sku__icontains=search) |
                Q(category__name__icontains=search) |
                Q(description__icontains=search)
            )
        
        # Category Filter
        category_id = self.request.GET.get('category')
        if category_id:
            queryset = queryset.filter(category_id=category_id)
            
        # Stock Status Filter
        status = self.request.GET.get('status')
        if status == 'low':
            queryset = queryset.filter(stock_quantity__lte=F('low_stock_threshold'), stock_quantity__gt=0)
        elif status == 'out':
            queryset = queryset.filter(stock_quantity=0)
            
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categories'] = Category.objects.all()
        context['search_query'] = self.request.GET.get('search', '')
        return context

class ProductDetailView(LoginRequiredMixin, DetailView):
    model = Product
    template_name = 'inventory/product_detail.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['adjustment_form'] = StockAdjustmentForm()
        context['adjustments'] = self.object.adjustments.all().order_by('-adjusted_at')[:10]
        return context

class ProductCreateView(LoginRequiredMixin, CreateView):
    model = Product
    form_class = ProductForm
    template_name = 'inventory/product_form.html'
    success_url = reverse_lazy('inventory:product_list')

    def form_valid(self, form):
        messages.success(self.request, f"Product {form.instance.name} created successfully.")
        return super().form_valid(form)

class ProductUpdateView(LoginRequiredMixin, UpdateView):
    model = Product
    form_class = ProductForm
    template_name = 'inventory/product_form.html'
    success_url = reverse_lazy('inventory:product_list')

    def form_valid(self, form):
        messages.success(self.request, f"Product {form.instance.name} updated successfully.")
        return super().form_valid(form)

@method_decorator(role_required('admin'), name='dispatch')
class ProductDeleteView(LoginRequiredMixin, DeleteView):
    model = Product
    template_name = 'inventory/product_confirm_delete.html'
    success_url = reverse_lazy('inventory:product_list')

    def delete(self, request, *args, **kwargs):
        product = self.get_object()
        product.is_active = False
        product.save()
        messages.success(request, f"Product {product.name} deactivated successfully.")
        return redirect(self.success_url)

# --- Stock Adjustments ---

@role_required('admin')
def adjust_stock(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            adjustment = form.save(commit=False)
            adjustment.product = product
            adjustment.adjusted_by = request.user
            adjustment.save()
            
            # Update product stock
            product.stock_quantity += adjustment.quantity_change
            product.save()
            
            messages.success(request, f"Stock adjusted for {product.name}.")
        else:
            messages.error(request, "Invalid adjustment data.")
    return redirect('inventory:product_detail', pk=pk)

class StockAdjustmentListView(LoginRequiredMixin, ListView):
    model = StockAdjustment
    template_name = 'inventory/adjustment_list.html'
    context_object_name = 'adjustments'
    paginate_by = 20
    queryset = StockAdjustment.objects.all().select_related('product', 'adjusted_by').order_by('-adjusted_at')

class LowStockListView(LoginRequiredMixin, ListView):
    model = Product
    template_name = 'inventory/low_stock.html'
    context_object_name = 'products'
    
    def get_queryset(self):
        from django.db.models import F
        return Product.objects.filter(stock_quantity__lte=F('low_stock_threshold'), is_active=True)

# --- AI Restock Engine ---

class RestockEngineView(LoginRequiredMixin, ListView):
    model = Product
    template_name = 'inventory/restock_engine.html'
    context_object_name = 'restock_report'

    def get_queryset(self):
        return []  # overridden via get_context_data

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .ai_engine import get_restock_report
        report = get_restock_report(days=30)
        context['restock_report'] = report
        context['critical_count'] = sum(1 for r in report if r['urgency'] == 'critical')
        context['low_count'] = sum(1 for r in report if r['urgency'] == 'low')
        context['ok_count'] = sum(1 for r in report if r['urgency'] == 'ok')
        return context
