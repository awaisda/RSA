from django import forms
from .models import Category, Product, StockAdjustment

class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'description']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            'name', 'category', 'sku', 'description', 
            'unit_price', 'cost_price', 'stock_quantity', 
            'low_stock_threshold', 'is_active'
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sku'].help_text = "Leave blank to auto-generate."

class StockAdjustmentForm(forms.ModelForm):
    class Meta:
        model = StockAdjustment
        fields = ['adjustment_type', 'quantity_change', 'note']
        widgets = {
            'note': forms.Textarea(attrs={'rows': 2}),
        }
