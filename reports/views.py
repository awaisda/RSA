import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from django.shortcuts import render
from django.views.generic import ListView, View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, HttpResponseServerError
from django.template.loader import render_to_string
from django.utils import timezone
from django.db.models import Sum, F
from inventory.models import Product, StockAdjustment, Category
from sales.models import SaleTransaction, SaleItem
from django.conf import settings

class SalesReportView(LoginRequiredMixin, ListView):
    model = SaleTransaction
    template_name = 'reports/sales_report.html'
    context_object_name = 'sales'

    def get_queryset(self):
        queryset = SaleTransaction.objects.filter(status='completed').prefetch_related('items').order_by('-sale_date')

        # Manager: only their own sales (Requirement §12)
        from accounts.models import is_admin
        if not is_admin(self.request.user):
            queryset = queryset.filter(recorded_by=self.request.user)

        # Filtering
        start_date = self.request.GET.get('start_date')
        end_date = self.request.GET.get('end_date')
        if start_date:
            queryset = queryset.filter(sale_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(sale_date__lte=end_date)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        sales = self.get_queryset()
        context['total_revenue'] = sum(s.final_payable for s in sales)
        context['total_items'] = SaleItem.objects.filter(transaction__in=sales).aggregate(Sum('quantity'))['quantity__sum'] or 0
        context['total_discount'] = sum(s.total_discount for s in sales)
        return context

class ExportSalesReportView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        export_type = request.GET.get('format', 'excel')
        queryset = SaleTransaction.objects.filter(status='completed').order_by('-sale_date')

        # Manager: only their own sales
        from accounts.models import is_admin
        if not is_admin(request.user):
            queryset = queryset.filter(recorded_by=request.user)

        # Re-apply filters
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        if start_date: queryset = queryset.filter(sale_date__gte=start_date)
        if end_date: queryset = queryset.filter(sale_date__lte=end_date)
        
        if export_type == 'excel':
            return self.export_excel(queryset)
        else:
            return self.export_pdf(queryset)

    def export_excel(self, queryset):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sales Report"

        # Headers
        headers = ['Transaction ID', 'Date', 'Recorded By', 'Discount', 'Total Revenue']
        ws.append(headers)
        
        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center')

        total_rev = 0
        for sale in queryset:
            ws.append([sale.transaction_id, sale.sale_date.strftime('%Y-%m-%d'), sale.recorded_by.username, sale.discount, sale.total_revenue])
            total_rev += sale.total_revenue

        # Summary Row
        ws.append(['', '', 'TOTALS', '', total_rev])
        last_row = ws.max_row
        ws.cell(row=last_row, column=3).font = Font(bold=True)
        ws.cell(row=last_row, column=5).font = Font(bold=True, color="FF0000")

        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename=Sales_Report_{timezone.now().strftime("%Y%m%d")}.xlsx'
        wb.save(response)
        return response

    def export_pdf(self, queryset):
        try:
            from weasyprint import HTML
        except ImportError:
            return HttpResponseServerError("PDF generation requires GTK+ libraries (WeasyPrint) which are not installed on this system. Please contact the administrator.")
            
        total_revenue = sum(s.total_revenue for s in queryset)
        html_string = render_to_string('reports/pdf_sales.html', {
            'sales': queryset,
            'total_revenue': total_revenue,
            'currency': settings.CURRENCY_SYMBOL,
            'generated_at': timezone.now()
        })
        html = HTML(string=html_string)
        pdf = html.write_pdf()
        
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = f'inline; filename=Sales_Report_{timezone.now().strftime("%Y%m%d")}.pdf'
        return response

class InventoryReportView(LoginRequiredMixin, ListView):
    model = Product
    template_name = 'reports/inventory_report.html'
    context_object_name = 'products'
    
    def get_queryset(self):
        queryset = Product.objects.all().select_related('category')
        cat_id = self.request.GET.get('category')
        if cat_id:
            queryset = queryset.filter(category_id=cat_id)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        products = self.get_queryset()
        context['categories'] = Category.objects.all()
        context['total_stock_value'] = sum(p.stock_quantity * p.cost_price for p in products)
        context['total_products'] = products.count()
        return context

class StockMovementReportView(LoginRequiredMixin, ListView):
    model = StockAdjustment
    template_name = 'reports/stock_movement_report.html'
    context_object_name = 'adjustments'
    
    def get_queryset(self):
        queryset = StockAdjustment.objects.all().select_related('product', 'adjusted_by').order_by('-adjusted_at')
        return queryset
