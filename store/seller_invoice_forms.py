from django import forms

from store.models import BusinessSettings


class BusinessSettingsForm(forms.ModelForm):
    class Meta:
        model = BusinessSettings
        fields = (
            'legal_name', 'address', 'gstin', 'pan', 'state_name', 'state_code',
            'default_hsn_code', 'default_gst_rate', 'invoice_prefix', 'invoice_terms',
            'return_window_days', 'delivery_days_min', 'delivery_days_max',
            'free_delivery_all_pincodes',
        )
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3}),
            'invoice_terms': forms.Textarea(attrs={'rows': 3}),
            'default_gst_rate': forms.NumberInput(attrs={'min': '0', 'max': '100', 'step': '0.01'}),
            'delivery_days_min': forms.NumberInput(attrs={'min': '1', 'max': '60'}),
            'delivery_days_max': forms.NumberInput(attrs={'min': '1', 'max': '60'}),
        }
        labels = {
            'delivery_days_min': 'Minimum delivery days',
            'delivery_days_max': 'Maximum delivery days',
            'free_delivery_all_pincodes': 'Free delivery to all valid PIN codes',
        }

    def clean(self):
        cleaned_data = super().clean()
        minimum = cleaned_data.get('delivery_days_min')
        maximum = cleaned_data.get('delivery_days_max')
        for field_name, value in (('delivery_days_min', minimum), ('delivery_days_max', maximum)):
            if value is not None and not 1 <= value <= 60:
                self.add_error(field_name, 'Enter a delivery estimate between 1 and 60 days.')
        if minimum is not None and maximum is not None and minimum > maximum:
            self.add_error('delivery_days_max', 'Maximum delivery days must be at least the minimum.')
        return cleaned_data
