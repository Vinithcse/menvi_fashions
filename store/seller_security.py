from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.contrib.auth.mixins import AccessMixin


def has_seller_role(user):
    return user.is_authenticated and user.is_staff and user.groups.filter(name__in=(
        'Owner', 'Manager', 'Order Processor', 'Inventory Staff', 'Accounts'
    )).exists()


class SellerPermissionRequiredMixin(AccessMixin):
    permission_required = None
    owner_only = False
    login_url = 'seller_login'

    def check_seller_request(self, request, permission=None, owner_only=False):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()
        profile = getattr(user, 'seller_security', None)
        if profile and profile.must_change_password and request.resolver_match.url_name != 'seller_password_change':
            return redirect('seller_password_change')
        needs_2fa = user.groups.filter(name__in=('Owner', 'Manager')).exists() or bool(profile and profile.require_totp)
        if needs_2fa and request.resolver_match.url_name not in {'seller_totp_setup', 'seller_totp_verify', 'seller_password_change'}:
            from django_otp.plugins.otp_totp.models import TOTPDevice
            if not TOTPDevice.objects.filter(user=user, confirmed=True).exists():
                return redirect('seller_totp_setup')
            if not user.is_verified():
                return redirect('seller_totp_verify')
        if not has_seller_role(user):
            raise PermissionDenied
        if owner_only and not user.groups.filter(name='Owner').exists():
            raise PermissionDenied
        if permission and not user.has_perm(permission):
            raise PermissionDenied
        return None

    def dispatch(self, request, *args, **kwargs):
        denied = self.check_seller_request(request, self.permission_required, self.owner_only)
        if denied:
            return denied
        return super().dispatch(request, *args, **kwargs)


def seller_permission_required(permission=None, *, owner_only=False):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            denied = SellerPermissionRequiredMixin().check_seller_request(request, permission, owner_only)
            if denied:
                return denied
            return view(request, *args, **kwargs)
        return wrapped
    return decorate
