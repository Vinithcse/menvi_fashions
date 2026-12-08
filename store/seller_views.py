from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.contrib.auth.models import Group
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
import base64
import io
import secrets
import time
import qrcode
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import AuditLog, SellerSecurityProfile
from .seller_security import has_seller_role, seller_permission_required
from .services.audit import log_action

User = get_user_model()


def seller_login(request):
    if request.user.is_authenticated and has_seller_role(request.user):
        return redirect('seller_dashboard')
    error = ''
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('username', '').strip(), password=request.POST.get('password', ''))
        if user and user.is_staff and has_seller_role(user):
            login(request, user)
            log_action(user, 'seller_login', user, ip=get_client_ip(request))
            profile, _ = SellerSecurityProfile.objects.get_or_create(user=user)
            if profile.must_change_password:
                return redirect('seller_password_change')
            if (profile.require_totp or user.groups.filter(name__in=['Owner', 'Manager']).exists()) and not TOTPDevice.objects.filter(user=user, confirmed=True).exists():
                return redirect('seller_totp_setup')
            if (profile.require_totp or user.groups.filter(name__in=['Owner', 'Manager']).exists()) and not user.is_verified():
                return redirect('seller_totp_verify')
            request.session['seller_last_activity'] = __import__('time').time()
            request.session.set_expiry(1800)
            return redirect('seller_dashboard')
        error = 'Sign-in failed. Check your staff account and password.'
    return render(request, 'store/seller/login.html', {'error': error})


def get_client_ip(request):
    return request.META.get('REMOTE_ADDR')


def axes_lockout_response(request, response=None, credentials=None, *args, **kwargs):
    return HttpResponse('Too many sign-in attempts. Access is locked for 30 minutes; please try again later.', status=429)


@require_POST
def seller_logout(request):
    if not has_seller_role(request.user):
        raise PermissionDenied
    if request.user.is_authenticated:
        log_action(request.user, 'seller_logout', request.user, ip=get_client_ip(request))
    logout(request)
    return redirect('seller_login')


@seller_permission_required()
def seller_dashboard(request):
    return render(request, 'store/seller/dashboard.html')


@seller_permission_required('store.view_seller_auditlog', owner_only=True)
def seller_audit_log(request):
    logs = AuditLog.objects.select_related('actor')
    if request.GET.get('user'):
        logs = logs.filter(actor__username__icontains=request.GET['user'])
    if request.GET.get('action'):
        logs = logs.filter(action__icontains=request.GET['action'])
    if request.GET.get('date'):
        logs = logs.filter(created_at__date=request.GET['date'])
    return render(request, 'store/seller/audit.html', {'logs': Paginator(logs, 50).get_page(request.GET.get('page'))})


@seller_permission_required(owner_only=True)
def seller_staff(request):
    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        username = request.POST.get('username', '').strip()
        allowed = {'Owner', 'Manager', 'Order Processor', 'Inventory Staff', 'Accounts'}
        if action == 'create':
            email, role = request.POST.get('email', '').strip(), request.POST.get('role', '')
            if role not in allowed or not username or not email or User.objects.filter(username=username).exists():
                messages.error(request, 'Provide a unique username, email, and valid role.')
            else:
                password = secrets.token_urlsafe(18)
                user = User.objects.create_user(username=username, email=email, password=password, is_staff=True)
                user.groups.set([Group.objects.get(name=role)])
                SellerSecurityProfile.objects.create(user=user, must_change_password=True, require_totp=role in {'Owner', 'Manager'})
                log_action(request.user, 'seller_staff_created', user, after={'role': role}, ip=get_client_ip(request))
                request.session['new_staff_password'] = password
                return redirect('seller_staff')
        elif action in {'deactivate', 'reactivate', 'role', 'reset_password', 'force_2fa', 'reset_2fa'}:
            user = User.objects.filter(pk=request.POST.get('user_id'), is_staff=True).first()
            if not user:
                raise PermissionDenied
            before = {'is_active': user.is_active, 'groups': list(user.groups.values_list('name', flat=True))}
            if action in {'deactivate', 'reactivate'}:
                user.is_active = action == 'reactivate'
                user.save(update_fields=['is_active'])
            elif action == 'role':
                role = request.POST.get('role', '')
                if role not in allowed: raise PermissionDenied
                old_role = list(user.groups.values_list('name', flat=True))
                user.groups.set([Group.objects.get(name=role)])
                SellerSecurityProfile.objects.update_or_create(user=user, defaults={'require_totp': role in {'Owner', 'Manager'}})
            elif action == 'reset_password':
                password = secrets.token_urlsafe(18)
                user.set_password(password); user.save(update_fields=['password'])
                SellerSecurityProfile.objects.update_or_create(user=user, defaults={'must_change_password': True})
                request.session['new_staff_password'] = password
            elif action == 'force_2fa':
                TOTPDevice.objects.filter(user=user).delete()
                SellerSecurityProfile.objects.update_or_create(user=user, defaults={'require_totp': True})
            elif action == 'reset_2fa':
                TOTPDevice.objects.filter(user=user).delete(); StaticDevice.objects.filter(user=user).delete()
                SellerSecurityProfile.objects.update_or_create(user=user, defaults={'require_totp': True})
            log_action(request.user, f'seller_staff_{action}', user, before=before, after={'is_active': user.is_active, 'groups': list(user.groups.values_list('name', flat=True))}, ip=get_client_ip(request))
            messages.success(request, 'Staff account updated.')
            return redirect('seller_staff')
    return render(request, 'store/seller/staff.html', {'staff': User.objects.filter(is_staff=True).prefetch_related('groups'), 'new_password': request.session.pop('new_staff_password', '')})


@seller_permission_required()
def seller_password_change(request):
    from django.contrib.auth.forms import PasswordChangeForm
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        SellerSecurityProfile.objects.filter(user=user).update(must_change_password=False)
        login(request, user)
        return redirect('seller_totp_setup' if request.user.groups.filter(name__in=['Owner', 'Manager']).exists() and not TOTPDevice.objects.filter(user=user, confirmed=True).exists() else 'seller_dashboard')
    return render(request, 'store/seller/password_change.html', {'form': form})


@seller_permission_required()
def seller_totp_setup(request):
    device, _ = TOTPDevice.objects.get_or_create(user=request.user, name='MENVI Seller Hub', confirmed=False)
    qr = qrcode.make(device.config_url)
    stream = io.BytesIO()
    qr.save(stream, format='PNG')
    qr_data = 'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode('ascii')
    if request.method == 'POST':
        if not _allow_2fa_attempt(request):
            return HttpResponse('Too many code attempts. Try again in 30 minutes.', status=429)
        token = request.POST.get('token', '')
        if len(token) == 6 and token.isdigit():
            device.confirmed = True
            device.save(update_fields=['confirmed'])
            if device.verify_token(token):
                cache.delete(_2fa_key(request))
                codes = _replace_backup_codes(request.user)
                otp_login(request, device)
                profile = SellerSecurityProfile.objects.get(user=request.user)
                profile.require_totp = True
                profile.save(update_fields=['require_totp', 'updated_at'])
                return render(request, 'store/seller/backup_codes.html', {'codes': codes})
            device.confirmed = False
            device.save(update_fields=['confirmed'])
        messages.error(request, 'Enter the current six-digit code from your authenticator app.')
    return render(request, 'store/seller/totp.html', {'device': device, 'qr_uri': device.config_url, 'qr_data': qr_data, 'secret': 
base64.b32encode(device.bin_key).decode().rstrip('=')})


@seller_permission_required()
def seller_totp_verify(request):
    if request.method == 'POST':
        if not _allow_2fa_attempt(request):
            return HttpResponse('Too many code attempts. Try again in 30 minutes.', status=429)
        token = request.POST.get('token', '').strip()
        device = TOTPDevice.objects.filter(user=request.user, confirmed=True).first()
        static = StaticDevice.objects.filter(user=request.user, name='MENVI recovery codes').first()
        if device and token.isdigit() and device.verify_token(token):
            otp_login(request, device)
            cache.delete(_2fa_key(request))
            return redirect('seller_dashboard')
        if static and static.verify_token(token):
            otp_login(request, static)
            cache.delete(_2fa_key(request))
            log_action(request.user, 'seller_backup_code_used', static, ip=get_client_ip(request))
            return redirect('seller_dashboard')
        messages.error(request, 'That authentication code was not accepted.')
    return render(request, 'store/seller/totp_verify.html')


def _2fa_key(request):
    return f"seller-2fa:{request.user.pk}:{get_client_ip(request)}"


def _allow_2fa_attempt(request):
    key = _2fa_key(request)
    attempts = cache.get(key, 0)
    if attempts >= 5:
        return False
    cache.set(key, attempts + 1, timeout=1800)
    return True


def _replace_backup_codes(user):
    StaticDevice.objects.filter(user=user, name='MENVI recovery codes').delete()
    device = StaticDevice.objects.create(user=user, name='MENVI recovery codes')
    codes = [secrets.token_urlsafe(9) for _ in range(10)]
    for code in codes:
        StaticToken.objects.create(device=device, token=code)
    return codes


@seller_permission_required()
def seller_regenerate_backup_codes(request):
    if request.method != 'POST':
        return HttpResponse(status=405)
    if not _allow_2fa_attempt(request):
        return HttpResponse('Too many code attempts. Try again in 30 minutes.', status=429)
    device = TOTPDevice.objects.filter(user=request.user, confirmed=True).first()
    if not device or not device.verify_token(request.POST.get('token', '')):
        messages.error(request, 'A valid current authenticator code is required.')
        return redirect('seller_totp_verify')
    codes = _replace_backup_codes(request.user)
    log_action(request.user, 'seller_backup_codes_regenerated', request.user, ip=get_client_ip(request))
    return render(request, 'store/seller/backup_codes.html', {'codes': codes})
