import json
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import ListView, DetailView, View, CreateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.urls import reverse_lazy
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, F
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.template.loader import render_to_string
from django.conf import settings

from accounts.decorators import admin_required
from accounts.models import is_admin
from inventory.models import Product
from .models import SaleTransaction, SaleItem, Customer
from .services import (create_sale, approve_sale, reject_sale, refund_sale,
                       SaleValidationError, _manager_limits)


def _scoped_sales(user):
    """Managers see ONLY their own transactions; admins see everything."""
    qs = SaleTransaction.objects.select_related('customer', 'recorded_by') \
        .prefetch_related('items__product')
    if not is_admin(user):
        qs = qs.filter(recorded_by=user)
    return qs


class SaleListView(LoginRequiredMixin, ListView):
    model = SaleTransaction
    template_name = 'sales/sale_list.html'
    context_object_name = 'sales'
    paginate_by = 25

    def get_queryset(self):
        queryset = _scoped_sales(self.request.user).order_by('-created_at')

        # Smart Search: transaction ID, product name, customer, or recorded-by username
        search = self.request.GET.get('search', '').strip()
        if search:
            queryset = queryset.filter(
                Q(transaction_id__icontains=search) |
                Q(invoice_number__icontains=search) |
                Q(items__product__name__icontains=search) |
                Q(items__product__sku__icontains=search) |
                Q(customer__name__icontains=search) |
                Q(recorded_by__username__icontains=search)
            ).distinct()

        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)

        if is_admin(self.request.user):
            by = self.request.GET.get('manager')
            if by:
                queryset = queryset.filter(recorded_by__username=by)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['pending_count'] = SaleTransaction.objects.filter(status='pending').count() \
            if is_admin(self.request.user) else 0
        return context


class SaleDetailView(LoginRequiredMixin, DetailView):
    model = SaleTransaction
    template_name = 'sales/sale_detail.html'
    context_object_name = 'sale'

    def get_queryset(self):
        return _scoped_sales(self.request.user)


class SaleCreateView(LoginRequiredMixin, View):
    template_name = 'sales/sale_form.html'

    def get(self, request):
        profile = getattr(request.user, 'profile', None)
        import json
        limits = json.dumps(_manager_limits(profile), default=str) if profile and not is_admin(request.user) else None
        return render(request, self.template_name, {
            'products': Product.objects.filter(is_active=True),
            'customers': Customer.objects.all()[:500],
            'limits_json': limits,
            'is_admin_user': is_admin(request.user),
        })

    def post(self, request):
        try:
            data = json.loads(request.POST.get('sale_data') or '{}')
            customer_id = data.get('customer_id') or None
            txn, plan = create_sale(
                user=request.user,
                items_data=data.get('items', []),
                txn_discount=data.get('discount', Decimal('0')),
                notes=data.get('notes', ''),
                customer_id=customer_id,
                transaction_date=data.get('sale_date'),
            )
            if txn.status == 'pending':
                return JsonResponse({
                    'success': True,
                    'pending': True,
                    'message': 'Sale submitted for admin approval (limits exceeded). '
                               'Stock will be deducted only after approval.',
                    'redirect_url': reverse_lazy('sales:sale_detail', kwargs={'pk': txn.id}),
                })
            messages.success(request, f"Sale recorded! Invoice: {txn.invoice_number}")
            return JsonResponse({
                'success': True,
                'redirect_url': reverse_lazy('sales:sale_detail', kwargs={'pk': txn.id}),
            })
        except SaleValidationError as exc:
            return JsonResponse({'success': False, 'message': str(exc)})
        except Exception as exc:
            return JsonResponse({'success': False, 'message': f'Unexpected error: {exc}'})


@method_decorator(admin_required, name='dispatch')
class ApprovalListView(LoginRequiredMixin, ListView):
    model = SaleTransaction
    template_name = 'sales/approval_list.html'
    context_object_name = 'pending_sales'
    paginate_by = 25

    def get_queryset(self):
        return SaleTransaction.objects.filter(
            Q(status='pending') | Q(status='rejected')
        ).select_related('recorded_by', 'customer').prefetch_related('items__product') \
            .order_by('-created_at')


@method_decorator(admin_required, name='dispatch')
class SaleApproveView(LoginRequiredMixin, View):

    def post(self, request, pk):
        txn = get_object_or_404(SaleTransaction, pk=pk)
        note = request.POST.get('note', '')
        try:
            approve_sale(txn, request.user, note=note)
            messages.success(request, f"Sale {txn.transaction_id} approved — stock deducted.")
        except SaleValidationError as exc:
            messages.error(request, str(exc))
        return redirect('sales:approval_list')


@method_decorator(admin_required, name='dispatch')
class SaleRejectView(LoginRequiredMixin, View):

    def post(self, request, pk):
        txn = get_object_or_404(SaleTransaction, pk=pk)
        note = request.POST.get('note', '')
        try:
            reject_sale(txn, request.user, note=note)
            messages.success(request, f"Sale {txn.transaction_id} rejected. No stock was touched.")
        except SaleValidationError as exc:
            messages.error(request, str(exc))
        return redirect('sales:approval_list')


@method_decorator(admin_required, name='dispatch')
class SaleRefundView(LoginRequiredMixin, View):
    def post(self, request, pk):
        txn = get_object_or_404(SaleTransaction, pk=pk)
        try:
            refund_sale(txn, request.user)
            messages.success(request,
                             f"Transaction {txn.transaction_id} refunded — stock restored.")
        except SaleValidationError as exc:
            messages.warning(request, str(exc))
        return redirect('sales:sale_detail', pk=pk)


class ReceiptView(LoginRequiredMixin, DetailView):
    """Printable receipt (browser print)."""
    model = SaleTransaction
    template_name = 'sales/receipt.html'
    context_object_name = 'sale'

    def get_queryset(self):
        return _scoped_sales(self.request.user)


class InvoicePdfView(LoginRequiredMixin, DetailView):
    """Professional PDF invoice via WeasyPrint."""
    model = SaleTransaction
    template_name = 'sales/invoice_pdf.html'
    context_object_name = 'sale'

    def get_queryset(self):
        return _scoped_sales(self.request.user)

    def get(self, request, *args, **kwargs):
        sale = self.get_object()
        try:
            from weasyprint import HTML
        except Exception as exc:
            return HttpResponse(
                f"PDF engine unavailable on this server ({exc.__class__.__name__}). "
                f"Use the printable receipt page and print to PDF instead.", status=503)
        html_string = render_to_string('sales/invoice_pdf.html', {
            'sale': sale,
            'currency': settings.CURRENCY_SYMBOL,
            'generated_at': timezone.now(),
        })
        pdf = HTML(string=html_string).write_pdf()
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = \
            f'inline; filename="{sale.invoice_number}.pdf"'
        return response


# ─── Customer management ─────────────────────────────────────────────────────

class CustomerListView(LoginRequiredMixin, ListView):
    model = Customer
    template_name = 'sales/customer_list.html'
    context_object_name = 'customers'
    paginate_by = 25

    def get_queryset(self):
        qs = Customer.objects.all()
        search = self.request.GET.get('search', '').strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(phone__icontains=search) |
                           Q(email__icontains=search))
        return qs


class CustomerCreateView(LoginRequiredMixin, CreateView):
    model = Customer
    fields = ['name', 'phone', 'email', 'address']
    template_name = 'sales/customer_form.html'
    success_url = reverse_lazy('sales:customer_list')

    def form_valid(self, form):
        resp = super().form_valid(form)
        from accounts.models import log_action
        log_action(self.request.user, 'customer_created', self.object)
        messages.success(self.request, f"Customer '{self.object.name}' created.")
        return resp


class CustomerUpdateView(LoginRequiredMixin, UpdateView):
    model = Customer
    fields = ['name', 'phone', 'email', 'address']
    template_name = 'sales/customer_form.html'
    success_url = reverse_lazy('sales:customer_list')

    def form_valid(self, form):
        resp = super().form_valid(form)
        from accounts.models import log_action
        log_action(self.request.user, 'customer_updated', self.object)
        messages.success(self.request, f"Customer '{self.object.name}' updated.")
        return resp
