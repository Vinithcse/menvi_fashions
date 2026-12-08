from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm


class SellerPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        User = get_user_model()
        return User._default_manager.filter(email__iexact=email, is_active=True, is_staff=True,
            groups__name__in=('Owner', 'Manager', 'Order Processor', 'Inventory Staff', 'Accounts')).distinct()
