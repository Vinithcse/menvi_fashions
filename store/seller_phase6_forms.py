from decimal import Decimal
import re

from django import forms

from store.models import Offer, Product, ProductImage, ProductSizeStock, ReturnRequest


class VariantForm(forms.ModelForm):
    color = forms.CharField(max_length=50, required=True)
    sku = forms.CharField(max_length=100, required=True)
    class Meta:
        model = ProductSizeStock
        fields = ('size', 'color', 'sku', 'stock', 'price_override')
        widgets = {'price_override': forms.NumberInput(attrs={'step': '0.01', 'min': '0'})}

    def clean_sku(self):
        sku = self.cleaned_data['sku'].strip().upper()
        if sku and ProductSizeStock.objects.exclude(pk=self.instance.pk).filter(sku__iexact=sku).exists():
            raise forms.ValidationError('This SKU is already assigned to another variant.')
        return sku


class InventoryAdjustmentForm(forms.Form):
    variant_id = forms.IntegerField(min_value=1)
    quantity_delta = forms.IntegerField()
    reason = forms.ChoiceField(choices=(('damaged', 'Damaged'), ('restock', 'Restock'), ('correction', 'Correction')))
    note = forms.CharField(max_length=1000, required=False)

    def clean_quantity_delta(self):
        value = self.cleaned_data['quantity_delta']
        if value == 0:
            raise forms.ValidationError('Quantity change cannot be zero.')
        reason = self.data.get('reason')
        if reason == 'restock' and value < 0:
            raise forms.ValidationError('Restock quantities must be positive.')
        if reason == 'damaged' and value > 0:
            raise forms.ValidationError('Damaged quantities must be negative.')
        return value


class OfferSellerForm(forms.ModelForm):
    class Meta:
        model = Offer
        fields = ('code', 'title', 'description', 'discount_type', 'discount_value', 'min_order_amount', 'max_discount', 'usage_limit', 'per_user_limit', 'starts_at', 'valid_until', 'active')

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()

    def clean_discount_value(self):
        value = self.cleaned_data['discount_value']
        if value <= Decimal('0'):
            raise forms.ValidationError('Discount must be greater than zero.')
        if self.cleaned_data.get('discount_type') == 'percent' and value > 100:
            raise forms.ValidationError('Percentage discounts cannot exceed 100%.')
        return value

    def clean(self):
        cleaned = super().clean()
        minimum = cleaned.get('min_order_amount')
        cap = cleaned.get('max_discount')
        starts = cleaned.get('starts_at')
        ends = cleaned.get('valid_until')
        if minimum is not None and minimum < Decimal('0.00'):
            self.add_error('min_order_amount', 'Minimum order amount cannot be negative.')
        if cap is not None and cap <= Decimal('0.00'):
            self.add_error('max_discount', 'Enter a positive maximum discount or leave it blank.')
        if starts and ends and ends < starts:
            self.add_error('valid_until', 'End date must be on or after the start date.')
        return cleaned


class ReturnSellerForm(forms.Form):
    status = forms.ChoiceField(choices=ReturnRequest.STATUS_CHOICES)
    seller_note = forms.CharField(max_length=4000, required=False)
    restock = forms.BooleanField(required=False)


class ProductSellerForm(forms.ModelForm):
    color_options = forms.CharField(
        label='Colours and hex values',
        help_text='One per line, for example: Obsidian Black, #0B0B0B',
        widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Obsidian Black, #0B0B0B'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['available'].label = 'Active on storefront'
        if self.instance and self.instance.pk and not self.is_bound:
            hexes = self.instance.color_hexes or {}
            self.fields['color_options'].initial = '\n'.join(
                f'{name}, {hexes.get(name, "")}' for name in self.instance.color_list
            )

    class Meta:
        model = Product
        fields = ('category', 'name', 'description', 'price', 'original_price', 'image', 'fit_type', 'fabric_details', 'gsm', 'available', 'is_featured')

    def clean_color_options(self):
        lines = [line.strip() for line in self.cleaned_data['color_options'].splitlines() if line.strip()]
        parsed = {}
        existing_names = {name.casefold() for name in self.instance.color_list} if self.instance and self.instance.pk else set()
        for line in lines:
            if ',' in line:
                name, hex_value = (part.strip() for part in line.rsplit(',', 1))
            else:
                name, hex_value = line, ''
            if not name or len(name) > 50:
                raise forms.ValidationError('Use a colour name of 50 characters or fewer.')
            if hex_value and not re.fullmatch(r'#[0-9a-fA-F]{6}', hex_value):
                raise forms.ValidationError('Colour values must use a six-digit hex value such as #0B0B0B.')
            if not hex_value and name.casefold() not in existing_names:
                raise forms.ValidationError('New colours need a six-digit hex value such as #0B0B0B.')
            key = name.casefold()
            if key in {saved.casefold() for saved in parsed}:
                raise forms.ValidationError(f'The colour “{name}” is listed more than once.')
            parsed[name] = hex_value.upper()
        if not parsed:
            raise forms.ValidationError('Add at least one colour and its hex value.')
        self._parsed_color_hexes = parsed
        return '\n'.join(f'{name}, {value}' for name, value in parsed.items())

    def save(self, commit=True):
        product = super().save(commit=False)
        colors = getattr(self, '_parsed_color_hexes', {})
        product.colors = ', '.join(colors)
        product.color_hexes = colors
        if commit:
            product.save()
            self.save_m2m()
        return product

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image and getattr(image, 'size', 0) > 8 * 1024 * 1024:
            raise forms.ValidationError('Image files must be 8 MB or smaller.')
        return image


class ProductImageSellerForm(forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ('view_type', 'color', 'order', 'is_primary')

    def clean_order(self):
        value = self.cleaned_data['order']
        if value > 100000:
            raise forms.ValidationError('Image order must be 100,000 or less.')
        return value
