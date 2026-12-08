from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils import timezone
from django.conf import settings
from .seller_security import has_seller_role


class SellerSessionMiddleware:
    """Apply 30-minute idle expiry only to seller-role sessions."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if has_seller_role(request.user):
            now = timezone.now().timestamp()
            last = request.session.get('seller_last_activity', now)
            if now - last > settings.SELLER_SESSION_IDLE_SECONDS:
                logout(request)
                request.session.flush()
                return redirect('seller_login')
            request.session['seller_last_activity'] = now
            request.session.set_expiry(settings.SELLER_SESSION_IDLE_SECONDS)
        return self.get_response(request)
