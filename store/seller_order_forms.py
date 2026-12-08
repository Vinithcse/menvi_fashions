from django import forms
from .models import ShippingDetail, InternalOrderNote


class ShippingDetailForm(forms.ModelForm):
    class Meta:
        model = ShippingDetail
        fields = ['courier_name', 'awb_number', 'tracking_url', 'expected_delivery_date']
        widgets = {'expected_delivery_date': forms.DateInput(attrs={'type': 'date'})}


class InternalOrderNoteForm(forms.ModelForm):
    class Meta:
        model = InternalOrderNote
        fields = ['body']
        widgets = {'body': forms.Textarea(attrs={'rows': 3, 'maxlength': 4000})}


class OrderStatusForm(forms.Form):
    new_status = forms.ChoiceField(choices=())
    note = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_status'].choices = choices
