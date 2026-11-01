import uuid
import base64
import hashlib
import hmac
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
import secrets
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponseBadRequest
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Q, Sum, Count
from django.utils import timezone
from django.utils.timezone import timedelta
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Category, Product, ProductSizeStock, ProductImage, CustomerProfile, OTPVerification, Offer, Order, OrderItem
from .forms import ProductForm, OfferForm, CheckoutForm, PhoneRegistrationForm, OTPVerifyForm, CustomerAuthenticationForm
from .cart import Cart

logger = logging.getLogger(__name__)


def normalize_phone(value):
    digits = ''.join(ch for ch in (value or '') if ch.isdigit())
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    return digits if len(digits) == 10 else ''


def send_sms_otp(phone, code):
    sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    sender = getattr(settings, 'TWILIO_FROM_NUMBER', '')
    if not (sid and token and sender):
        if settings.DEBUG:
            logger.warning('Local OTP for +91%s: %s', phone, code)
            return True
        return False
    url = f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json'
    body = urllib.parse.urlencode({'To': f'+91{phone}', 'From': sender, 'Body': f'Your ZENZEE verification code is {code}. It expires in 5 minutes.'}).encode()
    auth = base64.b64encode(f'{sid}:{token}'.encode()).decode()
    req = urllib.request.Request(url, data=body, headers={'Authorization': f'Basic {auth}'})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, TimeoutError):
        logger.exception('Unable to deliver verification SMS')
        return False


def razorpay_request(path, payload=None):
    key_id = getattr(settings, 'RAZORPAY_KEY_ID', '')
    secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '')
    if not key_id or not secret or 'PLACEHOLDER' in key_id or 'PLACEHOLDER' in secret:
        raise RuntimeError('Razorpay API keys are not configured.')
    url = f'https://api.razorpay.com/v1/{path.lstrip("/")}'
    body = json.dumps(payload).encode() if payload is not None else None
    auth = base64.b64encode(f'{key_id}:{secret}'.encode()).decode()
    req = urllib.request.Request(url, data=body, headers={'Authorization': f'Basic {auth}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.loads(response.read().decode())
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as error:
        raise RuntimeError('Razorpay could not process the request. Please retry.') from error


def mark_order_paid(order, payment_id):
    if order.payment_status == 'paid':
        return
    order.payment_status = 'paid'
    order.order_status = 'processing'
    order.payment_id = payment_id
    order.save(update_fields=['payment_status', 'order_status', 'payment_id', 'updated_at'])
    for item in order.items.select_related('product').all():
        if not item.product:
            continue
        product = item.product
        product.stock = max(0, product.stock - item.quantity)
        product.save(update_fields=['stock', 'available', 'updated_at'])
        size_stock = ProductSizeStock.objects.filter(product=product, size=item.size).first()
        if size_stock:
            size_stock.stock = max(0, size_stock.stock - item.quantity)
            size_stock.save(update_fields=['stock'])


def save_gallery_images(product, uploaded_images):
    next_order = product.gallery_images.count()
    for index, image in enumerate(uploaded_images, start=next_order):
        ProductImage.objects.create(product=product, image=image, alt_text=f'{product.name} view {index + 1}', order=index)


def is_admin(user):
    return user.is_authenticated and user.is_staff


# ==========================================
# PUBLIC / STOREFRONT VIEWS
# ==========================================

def home(request):
    featured_products = Product.objects.filter(available=True, is_featured=True)[:8]
    if not featured_products.exists():
        featured_products = Product.objects.filter(available=True)[:8]
    
    new_arrivals = Product.objects.filter(available=True).order_by('-created_at')[:4]
    categories = Category.objects.all()
    active_offers = Offer.objects.filter(active=True)[:3]

    return render(request, 'store/home.html', {
        'products': featured_products,
        'new_arrivals': new_arrivals,
        'categories': categories,
        'active_offers': active_offers,
    })


def product_list(request):
    products = Product.objects.all()
    category_slug = request.GET.get('category')
    search_query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'newest')
    selected_category = None

    if category_slug:
        selected_category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=selected_category)

    if search_query:
        products = products.filter(
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query) |
            Q(badge__icontains=search_query)
        )

    # Sorting
    if sort == 'price_low':
        products = products.order_by('price')
    elif sort == 'price_high':
        products = products.order_by('-price')
    elif sort == 'popular':
        products = products.filter(is_featured=True).order_by('-created_at')
    else:  # newest
        products = products.order_by('-created_at')

    categories = Category.objects.all()

    return render(request, 'store/product_list.html', {
        'products': products,
        'categories': categories,
        'selected_category': selected_category,
        'search_query': search_query,
        'sort': sort,
    })


def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    size_stocks = product.size_stocks.all()
    related_products = Product.objects.filter(available=True).exclude(pk=product.pk)
    if product.category:
        related_products = related_products.filter(category=product.category)
    related_products = related_products[:4]

    return render(request, 'store/product_detail.html', {
        'product': product,
        'size_stocks': size_stocks,
        'related_products': related_products,
    })


def customer_login(request):
    if request.user.is_authenticated:
        return redirect('manage_dashboard' if request.user.is_staff else 'account')
    form = CustomerAuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        if user.is_staff:
            form.add_error(None, 'Please use the administrator sign in.')
        else:
            login(request, user)
            destination = request.POST.get('next') or request.GET.get('next', '')
            if url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
                return redirect(destination)
            return redirect('account')
    return render(request, 'store/account_login.html', {'form': form, 'next': request.GET.get('next', '')})


def customer_register(request):
    if request.user.is_authenticated:
        return redirect('manage_dashboard' if request.user.is_staff else 'account')
    form = PhoneRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            validate_password(data['password'])
        except ValidationError as error:
            form.add_error('password', error)
        else:
            recently_sent = OTPVerification.objects.filter(phone=data['phone'], created_at__gte=timezone.now() - timedelta(seconds=60)).exists()
            if recently_sent:
                form.add_error('phone', 'Please wait one minute before requesting another code.')
            else:
                code = f'{secrets.randbelow(1000000):06d}'
                OTPVerification.objects.filter(phone=data['phone'], is_verified=False).delete()
                challenge = OTPVerification.objects.create(phone=data['phone'], otp_hash=make_password(code))
                request.session['pending_registration'] = {
                    'phone': data['phone'], 'first_name': data['first_name'],
                    'last_name': data['last_name'], 'email': data['email'],
                    'password_hash': make_password(data['password']), 'challenge_id': challenge.pk,
                }
                delivered = send_sms_otp(data['phone'], code)
                request.session['debug_registration_otp'] = code if settings.DEBUG and not getattr(settings, 'TWILIO_AUTH_TOKEN', '') else ''
                if delivered:
                    messages.success(request, f'We sent a verification code to +91 {data["phone"]}.')
                    return redirect('verify_registration_otp')
                challenge.delete()
                request.session.pop('pending_registration', None)
                form.add_error('phone', 'We could not send an SMS right now. Please try again later.')
    return render(request, 'store/account_register.html', {'form': form})


def verify_registration_otp(request):
    pending = request.session.get('pending_registration')
    if not pending:
        messages.info(request, 'Start by entering your mobile number.')
        return redirect('customer_register')
    challenge = OTPVerification.objects.filter(pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=False).first()
    if not challenge or challenge.created_at < timezone.now() - timedelta(minutes=5) or challenge.attempts >= 5:
        request.session.pop('pending_registration', None)
        request.session.pop('debug_registration_otp', None)
        if challenge:
            challenge.delete()
        messages.error(request, 'That code expired. Please request a new one.')
        return redirect('customer_register')
    form = OTPVerifyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        challenge.attempts += 1
        challenge.save(update_fields=['attempts'])
        if check_password(form.cleaned_data['otp_code'], challenge.otp_hash):
            payload = pending
            with transaction.atomic():
                user = User.objects.create_user(
                    username=payload['phone'], password=None,
                    first_name=payload['first_name'], last_name=payload['last_name'],
                    email=payload.get('email', ''),
                )
                user.password = payload['password_hash']
                user.save(update_fields=['password'])
                CustomerProfile.objects.create(user=user, phone=payload['phone'])
                challenge.is_verified = True
                challenge.save(update_fields=['is_verified'])
            request.session.pop('pending_registration', None)
            request.session.pop('debug_registration_otp', None)
            login(request, user)
            messages.success(request, 'Mobile verified. Your ZENZEE account is ready.')
            return redirect('account')
        form.add_error('otp_code', 'That code does not match. Check the SMS and try again.')
        if challenge.attempts >= 5:
            challenge.delete()
            request.session.pop('pending_registration', None)
            request.session.pop('debug_registration_otp', None)
            messages.error(request, 'Too many incorrect codes. Please start again.')
            return redirect('customer_register')
    return render(request, 'store/account_verify_otp.html', {'form': form, 'phone': pending['phone'], 'debug_otp': request.session.get('debug_registration_otp')})


@login_required(login_url='customer_login')
def account(request):
    if request.user.is_staff:
        return redirect('manage_dashboard')
    profile = getattr(request.user, 'customer_profile', None)
    orders = Order.objects.filter(user=request.user)
    if profile and profile.phone:
        orders = (orders | Order.objects.filter(phone=profile.phone)).distinct()
    orders = orders.order_by('-created_at')
    return render(request, 'store/account.html', {'orders': orders})


@login_required(login_url='customer_login')
def customer_order_detail(request, order_id):
    order = get_object_or_404(Order, order_id=order_id)
    profile = getattr(request.user, 'customer_profile', None)
    is_owner = (order.user == request.user) or bool(profile and profile.phone and order.phone == profile.phone)
    if not is_owner and not request.user.is_staff:
        messages.error(request, "You do not have permission to view this order.")
        return redirect('account')
    return render(request, 'store/order_detail.html', {'order': order})


@require_POST
def customer_logout(request):
    logout(request)
    messages.info(request, 'You have been signed out.')
    return redirect('home')


# ==========================================
# CART VIEWS
# ==========================================

def cart_detail(request):
    cart = Cart(request)
    active_offers = Offer.objects.filter(active=True)

    return render(request, 'store/cart.html', {
        'cart': cart,
        'subtotal': cart.get_subtotal(),
        'discount': cart.get_discount(),
        'shipping': cart.get_shipping_fee(),
        'free_shipping_remaining': cart.get_free_shipping_remaining(),
        'total': cart.get_total(),
        'coupon': cart.get_coupon(),
        'active_offers': active_offers,
    })


@require_POST
def cart_add(request, pk):
    cart = Cart(request)
    product = get_object_or_404(Product, pk=pk)
    size = request.POST.get('size', 'M').upper()
    color = request.POST.get('color', product.color_list[0])
    if color not in product.color_list:
        messages.error(request, 'Please choose a color offered for this product.')
        return redirect('product_detail', pk=pk)
    try:
        quantity = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        quantity = 1

    # Check available stock
    size_variant = ProductSizeStock.objects.filter(product=product, size=size).first()
    max_stock = size_variant.stock if size_variant else product.stock
    if max_stock <= 0:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': f'Size {size} is out of stock!'}, status=400)
        messages.error(request, f'Size {size} is currently out of stock.')
        return redirect('product_detail', pk=pk)

    cart.add(product=product, size=size, color=color, quantity=quantity)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'status': 'success',
            'message': f'{product.name} ({color}, size {size}) added to your cart!',
            'cart_count': len(cart),
            'subtotal': str(cart.get_subtotal()),
        })

    messages.success(request, f'{product.name} ({color}, size {size}) added to your cart.')
    
    # If "buy_now" was clicked, go straight to checkout!
    if 'buy_now' in request.POST:
        return redirect('checkout')

    return redirect('cart_detail')


@require_POST
def cart_update_quantity(request):
    cart = Cart(request)
    product_id = request.POST.get('product_id')
    size = request.POST.get('size', 'M')
    color = request.POST.get('color', '')
    action = request.POST.get('action')  # 'inc', 'dec', or 'set'

    product = get_object_or_404(Product, pk=product_id)
    if action == 'inc':
        cart.add(product=product, size=size, color=color, quantity=1)
    elif action == 'dec':
        cart.decrement(product_id=product_id, size=size, color=color)
    elif action == 'set':
        qty = int(request.POST.get('quantity', 1))
        cart.add(product=product, size=size, color=color, quantity=qty, override_quantity=True)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'status': 'success',
            'cart_count': len(cart),
            'subtotal': str(cart.get_subtotal()),
            'discount': str(cart.get_discount()),
            'shipping': str(cart.get_shipping_fee()),
            'total': str(cart.get_total()),
        })

    return redirect('cart_detail')


def cart_remove(request, pk, size):
    cart = Cart(request)
    cart.remove(product_id=str(pk), size=size, color=request.GET.get('color', ''))
    messages.info(request, "Item removed from cart.")
    return redirect('cart_detail')


@require_POST
def apply_coupon_view(request):
    cart = Cart(request)
    code = request.POST.get('code', '').strip()
    if not code:
        messages.error(request, "Please enter a promo code.")
        return redirect('cart_detail')

    success, msg = cart.apply_coupon(code)
    if success:
        messages.success(request, msg)
    else:
        messages.error(request, msg)

    return redirect('cart_detail')


def remove_coupon_view(request):
    cart = Cart(request)
    cart.remove_coupon()
    messages.info(request, "Promo code removed.")
    return redirect('cart_detail')


# ==========================================
# CHECKOUT & PAYMENT INTEGRATION
# ==========================================

def checkout(request):
    cart = Cart(request)
    if len(cart) == 0:
        messages.warning(request, "Your cart is empty. Add products to proceed.")
        return redirect('product_list')

    subtotal = cart.get_subtotal()
    discount = cart.get_discount()
    shipping = cart.get_shipping_fee()
    total = cart.get_total()

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            order = form.save(commit=False)
            order.order_id = f"ZEN-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
            if request.user.is_authenticated:
                order.user = request.user
                profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
                profile.default_address = form.cleaned_data['address']
                profile.default_landmark = form.cleaned_data['landmark']
                profile.default_city = form.cleaned_data['city']
                profile.default_state = form.cleaned_data['state']
                profile.default_pincode = form.cleaned_data['pincode']
                profile.address_type = form.cleaned_data['address_type']
                profile.save(update_fields=['default_address', 'default_landmark', 'default_city', 'default_state', 'default_pincode', 'address_type'])
            order.subtotal = subtotal
            order.discount_amount = discount
            coupon = cart.get_coupon()
            if coupon:
                order.coupon_code = coupon.code
            order.shipping_fee = shipping
            order.total_amount = total

            # Payment handling
            payment_method = form.cleaned_data['payment_method']
            order.payment_method = payment_method

            if payment_method == 'cod':
                order.payment_status = 'pending'
                order.order_status = 'placed'
                order.save()

                # Create order items & deduct stock
                for item in cart:
                    OrderItem.objects.create(
                        order=order,
                        product=item['product'],
                        product_name=item['product'].name,
                        product_image=item['product'].image.url if item['product'].image else '',
                        size=item['size'],
                        color=item['color'],
                        price=item['price'],
                        quantity=item['quantity']
                    )
                    # Deduct stock
                    p = item['product']
                    p.stock = max(0, p.stock - item['quantity'])
                    p.save()
                    size_stock = ProductSizeStock.objects.filter(product=p, size=item['size']).first()
                    if size_stock:
                        size_stock.stock = max(0, size_stock.stock - item['quantity'])
                        size_stock.save()

                cart.clear()
                return redirect('order_success', order_id=order.order_id)

            else:  # Online payment
                try:
                    gateway_order = razorpay_request('orders', {
                        'amount': int(total * 100), 'currency': 'INR',
                        'receipt': order.order_id,
                        'notes': {'store_order_id': order.order_id},
                    })
                except RuntimeError as error:
                    messages.error(request, str(error))
                    return render(request, 'store/checkout.html', {
                        'form': form, 'cart': cart, 'subtotal': subtotal,
                        'discount': discount, 'shipping': shipping, 'total': total,
                    })
                order.gateway_order_id = gateway_order['id']
                order.payment_status = 'pending'
                order.order_status = 'placed'
                order.save()

                # Create Order Items
                for item in cart:
                    OrderItem.objects.create(
                        order=order,
                        product=item['product'],
                        product_name=item['product'].name,
                        product_image=item['product'].image.url if item['product'].image else '',
                        size=item['size'],
                        color=item['color'],
                        price=item['price'],
                        quantity=item['quantity']
                    )

                request.session['pending_razorpay_order'] = order.order_id
                return render(request, 'store/payment_gateway.html', {
                    'order': order,
                    'cart': cart,
                    'total': total,
                    'razorpay_key_id': settings.RAZORPAY_KEY_ID,
                    'razorpay_order_id': order.gateway_order_id,
                    'razorpay_amount': int(total * 100),
                })
    else:
        initial_data = {}
        if request.user.is_authenticated:
            initial_data = {
                'full_name': f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                'email': request.user.email,
            }
            profile = getattr(request.user, 'customer_profile', None)
            if profile:
                initial_data.update({
                    'phone': profile.phone or '', 'address': profile.default_address,
                    'landmark': profile.default_landmark, 'city': profile.default_city,
                    'state': profile.default_state, 'pincode': profile.default_pincode,
                    'address_type': profile.address_type,
                })
        elif request.session.get('customer_phone'):
            initial_data = {'phone': request.session['customer_phone']}
        form = CheckoutForm(initial=initial_data)

    return render(request, 'store/checkout.html', {
        'form': form,
        'cart': cart,
        'subtotal': subtotal,
        'discount': discount,
        'shipping': shipping,
        'total': total,
    })


@require_POST
def verify_payment(request):
    gateway_order_id = request.POST.get('razorpay_order_id', '')
    payment_id = request.POST.get('razorpay_payment_id', '')
    signature = request.POST.get('razorpay_signature', '')
    order = get_object_or_404(Order, gateway_order_id=gateway_order_id, order_id=request.session.get('pending_razorpay_order'))
    expected = hmac.new(settings.RAZORPAY_KEY_SECRET.encode(), f'{gateway_order_id}|{payment_id}'.encode(), hashlib.sha256).hexdigest()
    if not (payment_id and signature and hmac.compare_digest(expected, signature)):
        return JsonResponse({'status': 'failed', 'message': 'Payment signature could not be verified.'}, status=400)
    try:
        payment = razorpay_request(f'payments/{payment_id}')
    except RuntimeError as error:
        return JsonResponse({'status': 'failed', 'message': str(error)}, status=502)
    if payment.get('order_id') != gateway_order_id or payment.get('status') != 'captured' or payment.get('amount') != int(order.total_amount * 100):
        return JsonResponse({'status': 'failed', 'message': 'Payment is not captured for this order yet.'}, status=400)
    mark_order_paid(order, payment_id)
    request.session.pop('pending_razorpay_order', None)
    request.session['confirmed_order_id'] = order.order_id
    cart = Cart(request)
    cart.clear()

    return JsonResponse({'status': 'success', 'redirect_url': f"/order/{order.order_id}/success/"})


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    secret = getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '')
    signature = request.headers.get('X-Razorpay-Signature', '')
    expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest() if secret else ''
    if not (secret and signature and hmac.compare_digest(expected, signature)):
        return JsonResponse({'status': 'invalid signature'}, status=400)
    try:
        event = json.loads(request.body.decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'status': 'invalid payload'}, status=400)
    if event.get('event') == 'payment.captured':
        payment = event.get('payload', {}).get('payment', {}).get('entity', {})
        order = Order.objects.filter(gateway_order_id=payment.get('order_id', '')).first()
        if order and payment.get('amount') == int(order.total_amount * 100):
            mark_order_paid(order, payment.get('id', ''))
    elif event.get('event') == 'payment.failed':
        payment = event.get('payload', {}).get('payment', {}).get('entity', {})
        order = Order.objects.filter(gateway_order_id=payment.get('order_id', '')).first()
        if order and order.payment_status == 'pending':
            order.payment_status = 'failed'
            order.save(update_fields=['payment_status', 'updated_at'])
    return JsonResponse({'status': 'ok'})


def order_success(request, order_id):
    order = get_object_or_404(Order, order_id=order_id)
    return render(request, 'store/order_success.html', {'order': order})


# ==========================================
# ADMIN DASHBOARD & MANAGEMENT
# ==========================================

def manage_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('manage_dashboard')

    if request.method == 'POST':
        u = request.POST.get('username')
        p = request.POST.get('password')
        user = authenticate(request, username=u, password=p)
        if user is not None and user.is_staff:
            login(request, user)
            messages.success(request, f"Welcome back, {user.username}!")
            return redirect('manage_dashboard')
        else:
            messages.error(request, "Invalid admin credentials or unauthorized account.")

    return render(request, 'store/manage_login.html')


def manage_logout(request):
    logout(request)
    messages.info(request, "Logged out successfully.")
    return redirect('manage_login')


@login_required
@user_passes_test(is_admin)
def manage_dashboard(request):
    total_products = Product.objects.count()
    low_stock_products = Product.objects.filter(stock__lte=5, stock__gt=0).count()
    out_of_stock = Product.objects.filter(stock=0).count()
    total_orders = Order.objects.count()
    recent_orders = Order.objects.all().order_by('-created_at')[:8]
    total_revenue = Order.objects.filter(payment_status='paid').aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    active_offers = Offer.objects.filter(active=True).count()

    return render(request, 'store/manage_dashboard.html', {
        'total_products': total_products,
        'low_stock_products': low_stock_products,
        'out_of_stock': out_of_stock,
        'total_orders': total_orders,
        'recent_orders': recent_orders,
        'total_revenue': total_revenue,
        'active_offers': active_offers,
    })


@login_required
@user_passes_test(is_admin)
def manage_products(request):
    products = Product.objects.all().order_by('-id')
    category_id = request.GET.get('category')
    search = request.GET.get('q', '').strip()

    if category_id:
        products = products.filter(category_id=category_id)
    if search:
        products = products.filter(name__icontains=search)

    categories = Category.objects.all()

    return render(request, 'store/manage_products.html', {
        'products': products,
        'categories': categories,
        'search': search,
    })


@login_required
@user_passes_test(is_admin)
def add_product(request):
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save()
            save_gallery_images(product, form.cleaned_data.get('gallery_uploads', []))
            # Save size stocks
            sizes_data = {
                'S': form.cleaned_data.get('stock_s', 10) or 0,
                'M': form.cleaned_data.get('stock_m', 15) or 0,
                'L': form.cleaned_data.get('stock_l', 15) or 0,
                'XL': form.cleaned_data.get('stock_xl', 10) or 0,
                'XXL': form.cleaned_data.get('stock_xxl', 5) or 0,
            }
            total_stock = 0
            for sz, qty in sizes_data.items():
                ProductSizeStock.objects.update_or_create(
                    product=product,
                    size=sz,
                    defaults={'stock': qty}
                )
                total_stock += qty

            # Update product total stock if not provided or sync it
            if not form.cleaned_data.get('stock'):
                product.stock = total_stock
                product.save()

            messages.success(request, f"Product '{product.name}' created successfully!")
            return redirect('manage_products')
    else:
        form = ProductForm()

    return render(request, 'store/product_form.html', {
        'form': form,
        'title': 'Add New Product',
        'is_edit': False,
    })


@login_required
@user_passes_test(is_admin)
def edit_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    
    # Get existing sizes
    size_stocks = {s.size: s.stock for s in product.size_stocks.all()}

    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            product = form.save()
            save_gallery_images(product, form.cleaned_data.get('gallery_uploads', []))

            # Update size variants
            for sz in ['S', 'M', 'L', 'XL', 'XXL']:
                qty = form.cleaned_data.get(f'stock_{sz.lower()}', 0) or 0
                ProductSizeStock.objects.update_or_create(
                    product=product,
                    size=sz,
                    defaults={'stock': qty}
                )

            messages.success(request, f"Product '{product.name}' updated successfully!")
            return redirect('manage_products')
    else:
        initial = {
            'stock_s': size_stocks.get('S', 0),
            'stock_m': size_stocks.get('M', 0),
            'stock_l': size_stocks.get('L', 0),
            'stock_xl': size_stocks.get('XL', 0),
            'stock_xxl': size_stocks.get('XXL', 0),
        }
        form = ProductForm(instance=product, initial=initial)

    return render(request, 'store/product_form.html', {
        'form': form,
        'product': product,
        'title': f"Edit Product: {product.name}",
        'is_edit': True,
    })


@login_required
@user_passes_test(is_admin)
def delete_product(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == 'POST':
        name = product.name
        product.delete()
        messages.success(request, f"Product '{name}' was deleted.")
        return redirect('manage_products')

    return render(request, 'store/confirm_delete.html', {'product': product})


@login_required
@user_passes_test(is_admin)
def manage_stock(request):
    products = Product.objects.all().prefetch_related('size_stocks').order_by('-stock')
    
    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        product = get_object_or_404(Product, pk=product_id)
        
        # Update total stock
        new_total_stock = 0
        for sz in ['S', 'M', 'L', 'XL', 'XXL']:
            field_name = f"stock_{product_id}_{sz}"
            if field_name in request.POST:
                qty = int(request.POST.get(field_name, 0))
                ProductSizeStock.objects.update_or_create(
                    product=product,
                    size=sz,
                    defaults={'stock': qty}
                )
                new_total_stock += qty

        product.stock = new_total_stock
        product.available = new_total_stock > 0
        product.save()

        messages.success(request, f"Inventory updated for '{product.name}' (Total: {new_total_stock}).")
        return redirect('manage_stock')

    return render(request, 'store/manage_stock.html', {'products': products})


@login_required
@user_passes_test(is_admin)
def manage_offers(request):
    offers = Offer.objects.all().order_by('-created_at')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            form = OfferForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "New offer created successfully!")
                return redirect('manage_offers')
            else:
                messages.error(request, "Error creating offer. Please check form fields.")
        elif action == 'toggle':
            offer_id = request.POST.get('offer_id')
            offer = get_object_or_404(Offer, id=offer_id)
            offer.active = not offer.active
            offer.save()
            status_text = "activated" if offer.active else "deactivated"
            messages.info(request, f"Offer '{offer.code}' {status_text}.")
            return redirect('manage_offers')
        elif action == 'delete':
            offer_id = request.POST.get('offer_id')
            offer = get_object_or_404(Offer, id=offer_id)
            code = offer.code
            offer.delete()
            messages.success(request, f"Offer '{code}' deleted.")
            return redirect('manage_offers')
    else:
        form = OfferForm()

    return render(request, 'store/manage_offers.html', {
        'offers': offers,
        'form': form,
    })


@login_required
@user_passes_test(is_admin)
def manage_orders(request):
    orders = Order.objects.all().prefetch_related('items').order_by('-created_at')
    status_filter = request.GET.get('status')
    if status_filter:
        orders = orders.filter(order_status=status_filter)

    if request.method == 'POST':
        order_id = request.POST.get('order_id')
        new_status = request.POST.get('order_status')
        order = get_object_or_404(Order, order_id=order_id)
        order.order_status = new_status
        order.save()
        messages.success(request, f"Order #{order.order_id} status updated to {new_status}.")
        return redirect('manage_orders')

    return render(request, 'store/manage_orders.html', {
        'orders': orders,
        'status_filter': status_filter,
    })
