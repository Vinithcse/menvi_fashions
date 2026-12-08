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
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import IntegrityError, transaction, connection
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.http import JsonResponse, HttpResponse, HttpResponseBadRequest
from django.core.paginator import Paginator
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Q, Sum, Count, Prefetch
from django.utils import timezone
from django.utils.timezone import timedelta
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Category, Product, ProductSizeStock, ProductImage, ProductReview, CustomerProfile, OTPVerification, Offer, Order, OrderItem, InventoryLog, ShippingDetail
from .forms import ProductForm, OfferForm, CheckoutForm, ProductReviewForm, NewsletterSubscriptionForm, OrderManagementForm, PhoneRegistrationForm, PhoneLoginForm, CustomerSetupForm, OTPVerifyForm, CustomerAuthenticationForm
from .cart import Cart, get_delivery_policy, valid_indian_pincode
from .services.notifications import send_whatsapp_otp

logger = logging.getLogger(__name__)


def remember_guest_order(request, order_id):
    order_ids = request.session.get('confirmed_order_ids', [])
    if order_id not in order_ids:
        order_ids.append(order_id)
    request.session['confirmed_order_ids'] = order_ids[-20:]
    request.session['confirmed_order_id'] = order_id


def normalize_phone(value):
    digits = ''.join(ch for ch in (value or '') if ch.isdigit())
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    return digits if len(digits) == 10 else ''


def robots(request):
    sitemap_url = request.build_absolute_uri(reverse('sitemap'))
    return HttpResponse(f'User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n', content_type='text/plain; charset=utf-8')


def _otp_request_ip_hash(request):
    request_ip = ''
    if getattr(settings, 'SMS_TRUST_CF_CONNECTING_IP', False):
        request_ip = request.META.get('HTTP_CF_CONNECTING_IP', '').strip()
    if not request_ip:
        request_ip = request.META.get('REMOTE_ADDR', '').strip()
    if not request_ip:
        return ''
    return hmac.new(settings.SECRET_KEY.encode(), request_ip.encode(), hashlib.sha256).hexdigest()


def _customer_otp_limiter_key(scope, value):
    digest = hmac.new(
        settings.SECRET_KEY.encode(), f'{scope}:{value}'.encode(), hashlib.sha256,
    ).hexdigest()
    return f'menvi:customer-otp:{scope}:{digest}'


def _take_customer_otp_rate_slot(scope, value):
    key = _customer_otp_limiter_key(scope, value)
    if cache.add(key, 1, timeout=600):
        return True
    try:
        attempts = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=600)
        attempts = 1
    return attempts <= 3


def _customer_otp_send_is_allowed(phone, ip_hash):
    phone_allowed = _take_customer_otp_rate_slot('phone', phone)
    ip_fingerprint = ip_hash or hmac.new(
        settings.SECRET_KEY.encode(), b'unknown-request-ip', hashlib.sha256,
    ).hexdigest()
    ip_allowed = _take_customer_otp_rate_slot('ip', ip_fingerprint)
    return phone_allowed and ip_allowed


def _mask_customer_phone(phone):
    phone = str(phone or '')
    if len(phone) != 10 or not phone.isdigit():
        return '••••••••••'
    return f'+91 {phone[:2]}••••••{phone[-2:]}'


def _safe_customer_next(request, destination):
    destination = (destination or '').strip()
    if not destination or not url_has_allowed_host_and_scheme(
        destination,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return ''
    if destination.startswith(('/', 'http://', 'https://')):
        return destination
    if destination.startswith('?'):
        return f'{request.path}{destination}'
    return f'/{destination}'


def _customer_username_for_phone(phone):
    digest = hmac.new(settings.SECRET_KEY.encode(), phone.encode(), hashlib.sha256).hexdigest()[:32]
    return f'menvi_{digest}'


def _customer_for_verified_phone(phone):
    profile = CustomerProfile.objects.select_related('user').filter(phone=phone).first()
    if profile:
        return profile.user, profile

    usernames = [phone, _customer_username_for_phone(phone)]
    user = User.objects.filter(username__in=usernames).first()
    if not user:
        return None, None
    if user.is_staff:
        return user, getattr(user, 'customer_profile', None)
    try:
        profile, _created = CustomerProfile.objects.get_or_create(user=user, defaults={'phone': phone})
    except IntegrityError:
        profile = CustomerProfile.objects.select_related('user').filter(phone=phone).first()
        if profile:
            return profile.user, profile
        raise
    return user, profile


def _customer_login_response(request, user, destination=''):
    profile = getattr(user, 'customer_profile', None)
    if user.is_staff or not user.is_active or getattr(profile, 'is_blocked', False):
        messages.error(request, 'We could not sign you in. Check your details or contact MENVI Fashions support.')
        return redirect('customer_login')
    request.session.cycle_key()
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    return redirect(_safe_customer_next(request, destination) or 'account')


def _issue_customer_login_otp(request, phone, destination='', previous_challenge_id=None):
    ip_hash = _otp_request_ip_hash(request)
    if not _customer_otp_send_is_allowed(phone, ip_hash):
        return 'rate_limited'

    if previous_challenge_id:
        OTPVerification.objects.filter(
            pk=previous_challenge_id, phone=phone, is_verified=False,
        ).update(attempts=5)
    code = f'{secrets.randbelow(1000000):06d}'
    challenge = OTPVerification.objects.create(
        phone=phone,
        request_ip_hash=ip_hash,
        otp_hash=make_password(code),
    )
    request.session.pop('pending_customer_setup', None)
    pending_login = {
        'phone': phone,
        'challenge_id': challenge.pk,
        'next': _safe_customer_next(request, destination),
    }
    if settings.DEBUG:
        pending_login['debug_code'] = code
    request.session['pending_customer_login'] = pending_login
    delivered = send_whatsapp_otp(phone, code)
    if delivered:
        return 'sent'

    print('WhatsApp skipped: verification code delivery is unavailable.')
    if settings.DEBUG:
        print(f'[DEBUG ONLY] MENVI WhatsApp OTP for local testing: {code}')
        return 'debug'

    challenge.attempts = 5
    challenge.save(update_fields=['attempts'])
    request.session.pop('pending_customer_login', None)
    return 'unavailable'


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


def decrement_order_inventory(order):
    from store.services.inventory import deduct_order_stock
    return deduct_order_stock(order)


@transaction.atomic
def mark_order_paid(order, payment_id):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.payment_status == 'paid':
        return True
    if not decrement_order_inventory(order):
        return False
    order.payment_status = 'paid'
    order.payment_id = payment_id
    order.save(update_fields=['payment_status', 'payment_id', 'updated_at'])
    from store.services.status import change_status
    change_status(order, 'payment_confirmed', None, note='Payment verified by payment gateway.')
    from store.services.coupons import redeem_order_coupon
    redeem_order_coupon(order)
    return True


def save_gallery_images(product, uploaded_images):
    next_order = product.gallery_images.count()
    for index, image in enumerate(uploaded_images, start=next_order):
        # Name color-specific files like "Black-front.jpg"; other files join the shared gallery.
        stem = image.name.rsplit('.', 1)[0]
        color = next((value for value in product.color_list if stem.lower().startswith(value.lower() + '-')), '')
        ProductImage.objects.create(product=product, image=image, color=color, alt_text=f'{product.name} {color + " " if color else ""}view {index + 1}', order=index)


def is_admin(user):
    return user.is_authenticated and user.is_staff


# ==========================================
# PUBLIC / STOREFRONT VIEWS
# ==========================================

def home(request):
    back_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.filter(view_type='back', color='').order_by('order', 'id'),
        to_attr='home_back_images',
    )
    color_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.exclude(color='').order_by('color', 'order', 'id'),
        to_attr='home_color_images',
    )
    sales = Product.objects.filter(available=True).annotate(
        units_sold=Sum('orderitem__quantity', filter=Q(
            orderitem__order__payment_status='paid'
        ) & ~Q(orderitem__order__order_status__in=['cancelled', 'returned', 'refunded']))
    ).filter(units_sold__gt=0).order_by('-units_sold', '-created_at').select_related('category').prefetch_related('size_stocks', back_images, color_images)
    sales_based_featured = sales.exists()
    featured_products = sales[:8] if sales_based_featured else Product.objects.filter(available=True, is_featured=True).select_related('category').prefetch_related('size_stocks', back_images, color_images)[:8]
    if not featured_products.exists():
        featured_products = Product.objects.filter(available=True).select_related('category').prefetch_related('size_stocks', back_images, color_images)[:8]

    new_arrivals = Product.objects.filter(available=True).select_related('category').prefetch_related('size_stocks', back_images, color_images).order_by('-created_at')[:4]
    _attach_home_color_images(featured_products)
    _attach_home_color_images(new_arrivals)
    today = timezone.localdate()
    offer_queryset = Offer.objects.filter(active=True).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=today)
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=today)
    ).exclude(code__icontains='zenzee')
    active_offers = offer_queryset.order_by('valid_until', '-created_at')[:3]
    countdown_offer = offer_queryset.filter(valid_until__isnull=False).order_by('valid_until', '-created_at').first()
    categories = Category.objects.filter(products__available=True).distinct().prefetch_related(
        Prefetch(
            'products',
            queryset=Product.objects.filter(available=True).only('id', 'image', 'category_id').order_by('-created_at'),
            to_attr='home_products',
        )
    )
    for category in categories:
        category.home_tile_image = category.image or next(
            (product.image for product in category.home_products if product.image), None
        )
    customer_reviews = ProductReview.objects.filter(approved=True).filter(
        Q(order__payment_status='paid') |
        Q(order__payment_method='cod', order__order_status='delivered')
    ).exclude(order__order_status__in=['cancelled', 'returned', 'refunded']).select_related(
        'product'
    ).order_by('-created_at')[:3]

    return render(request, 'store/home.html', {
        'products': featured_products,
        'new_arrivals': new_arrivals,
        'active_offers': active_offers,
        'countdown_offer': countdown_offer,
        'categories': categories,
        'customer_reviews': customer_reviews,
        'sales_based_featured': sales_based_featured,
    })


def _color_image_map(product, images=None):
    """Return saved gallery URLs keyed by normalized product colour."""
    if images is None:
        images = getattr(product, 'home_color_images', None)
    if images is None:
        images = product.gallery_images.all()
    result = {}
    for image in images:
        color = (image.color or '').strip().casefold()
        url = image.image.url if image.image else image.image_url
        if color and url:
            result.setdefault(color, []).append(url)
    return result


def _attach_home_color_images(products):
    for product in products:
        product.home_color_image_map = _color_image_map(product)
        product.home_color_images_json = json.dumps(product.home_color_image_map, ensure_ascii=False)
        product.home_default_image_url = product.image.url if product.image else next(
            (url for urls in product.home_color_image_map.values() for url in urls), ''
        )


def _home_product_payload(product):
    back_images = getattr(product, 'home_back_images', [])
    back_image = next((item for item in back_images if item.image or item.image_url), None)
    if back_image:
        back_image_url = back_image.image.url if back_image.image else back_image.image_url
    else:
        back_image_url = ''

    all_variants = list(product.size_stocks.all())
    variants = [variant for variant in all_variants if variant.stock > 0]
    sizes = [
        {'size': variant.size, 'color': variant.color}
        for variant in sorted(variants, key=lambda variant: (variant.size, variant.color))
    ]
    if not all_variants and product.stock > 0:
        sizes = [
            {'size': size, 'color': product.color_list[0]}
            for size, _label in ProductSizeStock.SIZE_CHOICES
        ]

    return {
        'id': product.pk,
        'name': product.name,
        'description': product.description,
        'price': str(product.price),
        'image': product.image.url if product.image else '',
        'back_image': back_image_url,
        'url': product.get_absolute_url(),
        'category': product.category.name if product.category else '',
        'colors': [
            {'name': color, 'hex': product.color_hexes.get(color, '')}
            for color in product.color_list
        ],
        'color_images': _color_image_map(product),
        'sizes': sizes,
    }


@require_GET
def home_quick_view(request, pk):
    back_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.filter(view_type='back', color='').order_by('order', 'id'),
        to_attr='home_back_images',
    )
    color_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.exclude(color='').order_by('color', 'order', 'id'),
        to_attr='home_color_images',
    )
    product = get_object_or_404(
        Product.objects.filter(available=True).select_related('category').prefetch_related('size_stocks', back_images, color_images),
        pk=pk,
    )
    return JsonResponse(_home_product_payload(product))


@require_GET
def home_recently_viewed(request):
    requested_ids = []
    for value in request.GET.get('ids', '').split(',')[-8:]:
        if value.isdigit() and int(value) not in requested_ids:
            requested_ids.append(int(value))
    if not requested_ids:
        return JsonResponse({'products': []})

    back_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.filter(view_type='back', color='').order_by('order', 'id'),
        to_attr='home_back_images',
    )
    color_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.exclude(color='').order_by('color', 'order', 'id'),
        to_attr='home_color_images',
    )
    active_products = Product.objects.filter(pk__in=requested_ids, available=True).select_related(
        'category'
    ).prefetch_related('size_stocks', back_images, color_images)
    products_by_id = {product.pk: product for product in active_products}
    return JsonResponse({
        'products': [
            _home_product_payload(products_by_id[product_id])
            for product_id in requested_ids if product_id in products_by_id
        ]
    })


def product_list(request, category_slug=None):
    color_images = Prefetch(
        'gallery_images',
        queryset=ProductImage.objects.exclude(color='').order_by('color', 'order', 'id'),
        to_attr='home_color_images',
    )
    products = Product.objects.filter(available=True).select_related('category').prefetch_related('size_stocks', color_images)
    category_slug = category_slug or request.GET.get('category')
    search_query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'newest')
    size = request.GET.get('size', '').upper()
    color = request.GET.get('color', '').strip()
    min_price = request.GET.get('min_price', '').strip()
    max_price = request.GET.get('max_price', '').strip()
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

    if size in {'S', 'M', 'L', 'XL', 'XXL'}:
        products = products.filter(
            Q(size_stocks__size=size, size_stocks__stock__gt=0) |
            Q(size_stocks__isnull=True)
        ).distinct()
    else:
        size = ''
    if color:
        products = products.filter(colors__icontains=color)

    try:
        if min_price:
            products = products.filter(price__gte=Decimal(min_price))
    except (InvalidOperation, ValueError):
        min_price = ''
    try:
        if max_price:
            products = products.filter(price__lte=Decimal(max_price))
    except (InvalidOperation, ValueError):
        max_price = ''

    # Sorting
    if sort == 'price_low':
        products = products.order_by('price')
    elif sort == 'price_high':
        products = products.order_by('-price')
    elif sort == 'popular':
        products = products.annotate(
            units_sold=Sum('orderitem__quantity', filter=Q(
                orderitem__order__payment_status='paid'
            ) & ~Q(orderitem__order__order_status__in=['cancelled', 'returned', 'refunded']))
        ).order_by('-units_sold', '-created_at')
    else:  # newest
        products = products.order_by('-created_at')

    categories = Category.objects.all()
    available_colors = sorted({
        color.strip()
        for value in Product.objects.filter(available=True).values_list('colors', flat=True)
        for color in (value or '').split(',') if color.strip()
    }, key=str.casefold)
    page_obj = Paginator(products, 12).get_page(request.GET.get('page'))
    _attach_home_color_images(page_obj.object_list)

    return render(request, 'store/product_list.html', {
        'products': page_obj.object_list,
        'page_obj': page_obj,
        'categories': categories,
        'selected_category': selected_category,
        'search_query': search_query,
        'sort': sort,
        'size_filter': size,
        'color_filter': color,
        'min_price': min_price,
        'max_price': max_price,
        'size_options': ['S', 'M', 'L', 'XL', 'XXL'],
        'available_colors': available_colors,
    })


def _search_suggestion_rate_allowed(request):
    ip = request.META.get('REMOTE_ADDR', '').strip() or 'unknown'
    digest = hmac.new(settings.SECRET_KEY.encode(), ip.encode(), hashlib.sha256).hexdigest()
    cache_prefix = f'menvi:search-suggest:{digest}'
    limit = max(1, int(getattr(settings, 'SEARCH_SUGGESTIONS_PER_MINUTE', 60)))
    for slot in range(limit):
        if cache.add(f'{cache_prefix}:{slot}', 1, timeout=60):
            return True
    return False


@require_GET
def search_suggestions(request):
    query = request.GET.get('q', '').strip()[:100]
    results_url = f"{reverse('product_list')}?{urllib.parse.urlencode({'q': query})}"
    if not _search_suggestion_rate_allowed(request):
        return JsonResponse({'results': [], 'results_url': results_url, 'message': 'Search is temporarily limited. Try again shortly.'}, status=429)
    if len(query) < 2:
        return JsonResponse({'results': [], 'results_url': results_url})

    results = []
    if connection.vendor == 'postgresql':
        tokens = re.findall(r'[\w]+', query, flags=re.UNICODE)
        if not tokens:
            return JsonResponse({'results': [], 'results_url': results_url})
        from django.contrib.postgres.search import SearchQuery, SearchVector
        prefix_query = ' & '.join(f'{token}:*' for token in tokens)
        search_query = SearchQuery(prefix_query, search_type='raw', config='simple')
        products = Product.objects.annotate(_suggest_search=SearchVector('name', config='simple')).filter(
            available=True, _suggest_search=search_query,
        ).select_related('category').order_by('name', 'pk')[:4]
        category_matches = Category.objects.annotate(_suggest_search=SearchVector('name', config='simple')).filter(
            _suggest_search=search_query, products__available=True,
        ).distinct().order_by('name', 'pk')[:max(0, 6)]
    else:
        products = Product.objects.filter(available=True, name__icontains=query).select_related('category').order_by('name', 'pk')[:4]
        category_matches = Category.objects.filter(name__icontains=query, products__available=True).distinct().order_by('name', 'pk')[:6]
    for product in products:
        results.append({
            'kind': 'Product',
            'label': product.name,
            'detail': product.category.name if product.category else '',
            'url': product.get_absolute_url(),
            'image': request.build_absolute_uri(product.image.url) if product.image else '',
        })

    remaining = max(0, 6 - len(results))
    for category in list(category_matches)[:remaining]:
        results.append({
            'kind': 'Category',
            'label': category.name,
            'detail': 'Shop this category',
            'url': reverse('category_products', args=[category.slug]),
            'image': request.build_absolute_uri(category.image.url) if category.image else '',
        })
    return JsonResponse({'results': results[:6], 'results_url': results_url})


@require_POST
def pincode_delivery_check(request):
    pincode = request.POST.get('pincode', '').strip()
    if not valid_indian_pincode(pincode):
        return JsonResponse({'status': 'error', 'message': 'Enter a valid 6-digit Indian PIN code.'}, status=400)

    request.session['delivery_pincode'] = pincode
    policy = get_delivery_policy()
    cart = Cart(request)
    shipping = cart.get_shipping_fee(pincode=pincode)
    discount = cart.get_discount()
    total = max(Decimal('0.00'), cart.get_subtotal() - discount + shipping)
    if shipping == 0:
        shipping_text = 'Free delivery'
    else:
        shipping_text = f'₹{shipping} delivery'
    cod_text = 'COD unavailable'
    return JsonResponse({
        'status': 'success',
        'serviceable': True,
        'pincode': pincode,
        'delivery_days_min': policy.delivery_days_min,
        'delivery_days_max': policy.delivery_days_max,
        'shipping_fee': str(shipping),
        'shipping_text': shipping_text,
        'total': str(total),
        'cod_available': False,
        'message': f'Estimated delivery in {policy.delivery_days_min}–{policy.delivery_days_max} days. {shipping_text}. {cod_text}.',
    })


def product_detail(request, pk, slug=None):
    product = get_object_or_404(Product.objects.select_related('category').prefetch_related('gallery_images', 'size_stocks'), pk=pk)
    if slug != product.slug:
        return redirect(product.get_absolute_url(), permanent=True)
    size_stocks = product.size_stocks.all()
    related_products = Product.objects.filter(available=True).exclude(pk=product.pk).select_related('category').prefetch_related('size_stocks')
    if product.category:
        related_products = related_products.filter(category=product.category)
    related_products = related_products[:4]
    gallery_images = list(product.gallery_images.all())
    color_images = {
        color: [img.image.url if img.image else img.image_url for img in gallery_images
                if img.color.casefold() == color.casefold() and (img.image or img.image_url)]
        for color in product.color_list
    }

    review_form = ProductReviewForm()
    eligible_order = None
    can_review = False
    if request.user.is_authenticated and not request.user.is_staff:
        reviewed_order_ids = ProductReview.objects.filter(product=product, user=request.user).values('order_id')
        eligible_order = Order.objects.filter(user=request.user, items__product=product,
            order_status='delivered').exclude(pk__in=reviewed_order_ids).order_by('-created_at').first()
        can_review = eligible_order is not None

    if request.method == 'POST' and 'submit_review' in request.POST:
        if not request.user.is_authenticated:
            return redirect(f"{reverse('customer_login')}?next={request.path}")
        review_form = ProductReviewForm(request.POST)
        if not eligible_order:
            review_form.add_error(None, 'A delivered order for this product is required to leave a review.')
        elif not can_review:
            review_form.add_error(None, 'A review has already been submitted for each delivered order containing this product.')
        elif review_form.is_valid():
            review = review_form.save(commit=False)
            review.product = product
            review.user = request.user
            review.order = eligible_order
            try:
                with transaction.atomic():
                    review.save()
            except IntegrityError:
                review_form.add_error(None, 'A review has already been submitted for this order.')
            else:
                messages.success(request, 'Thanks. Your verified purchase review is awaiting moderation.')
                return redirect(product.get_absolute_url())

    product_schema = {
        '@context': 'https://schema.org',
        '@type': 'Product',
        'name': product.name,
        'description': product.description or product.name,
        'sku': str(product.pk),
        'brand': {'@type': 'Brand', 'name': 'MENVI Fashions'},
        'image': [request.build_absolute_uri(url) for url in product.all_images],
        'offers': {
            '@type': 'Offer',
            'priceCurrency': 'INR',
            'price': str(product.price),
            'availability': 'https://schema.org/InStock' if product.is_in_stock else 'https://schema.org/OutOfStock',
            'url': request.build_absolute_uri(),
        },
    }
    product_schema_json = json.dumps(product_schema, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')

    delivery_options = get_delivery_policy()
    return render(request, 'store/product_detail.html', {
        'product': product,
        'size_stocks': size_stocks,
        'related_products': related_products,
        'color_images': json.dumps(color_images),
        'reviews': product.reviews.filter(approved=True).select_related('user')[:8],
        'review_form': review_form,
        'can_review': can_review,
        'size_options': ['S', 'M', 'L', 'XL', 'XXL'],
        'has_size_measurements': size_stocks.filter(chest_cm__isnull=False).exists() or size_stocks.filter(length_cm__isnull=False).exists() or size_stocks.filter(shoulder_cm__isnull=False).exists() or size_stocks.filter(sleeve_cm__isnull=False).exists(),
        'free_shipping_threshold': settings.FREE_SHIPPING_THRESHOLD,
        'standard_shipping_fee': settings.STANDARD_SHIPPING_FEE,
        'delivery_options': delivery_options,
        'delivery_pincode': request.session.get('delivery_pincode', ''),
        'contact_email': settings.STORE_CONTACT_EMAIL,
        'contact_phone': settings.STORE_CONTACT_PHONE,
        'delivery_policy': settings.STORE_DELIVERY_POLICY,
        'return_policy': settings.STORE_RETURN_POLICY,
        'product_schema_json': product_schema_json,
    })


def wishlist(request):
    product_ids = request.session.get('menvi_wishlist', [])
    products = Product.objects.filter(pk__in=product_ids, available=True).select_related('category').prefetch_related('size_stocks')
    return render(request, 'store/wishlist.html', {'products': products})


@require_POST
def wishlist_toggle(request, pk):
    product = get_object_or_404(Product, pk=pk)
    product_ids = request.session.get('menvi_wishlist', [])
    product_ids = [int(value) for value in product_ids if str(value).isdigit()]
    if product.pk in product_ids:
        product_ids.remove(product.pk)
        added = False
    else:
        product_ids.append(product.pk)
        added = True
    request.session['menvi_wishlist'] = product_ids[-100:]
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'status': 'success', 'added': added, 'wishlist_count': len(request.session['menvi_wishlist'])})
    messages.success(request, 'Saved to your wishlist.' if added else 'Removed from your wishlist.')
    destination = request.POST.get('next') or request.META.get('HTTP_REFERER', '')
    if url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
        return redirect(destination)
    return redirect('wishlist')


@require_POST
def newsletter_subscribe(request):
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
    ip_hash = _otp_request_ip_hash(request) or 'unavailable'
    rate_key = f'menvi:newsletter:subscribe:{ip_hash}'
    if not cache.add(rate_key, 1, timeout=600):
        try:
            attempts = cache.incr(rate_key)
        except ValueError:
            cache.set(rate_key, 1, timeout=600)
            attempts = 1
        if attempts > 5:
            message = 'Too many sign-up attempts. Please try again in a few minutes.'
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': message}, status=429)
            messages.error(request, message)
            destination = request.POST.get('next') or request.META.get('HTTP_REFERER', '')
            if url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
                return redirect(destination)
            return redirect('home')

    form = NewsletterSubscriptionForm(request.POST)
    if form.is_valid():
        _, created = form.save()
        if is_ajax:
            return JsonResponse({
                'status': 'success',
                'message': 'You are on the MENVI email list.' if created else 'This email is already on the MENVI email list.',
            })
        messages.success(request, 'You are on the MENVI email list.' if created else 'This email is already on the MENVI email list.')
    else:
        if is_ajax:
            return JsonResponse({
                'status': 'error',
                'message': 'Enter a valid email address and agree to receive email updates.',
            }, status=400)
        messages.error(request, 'Enter a valid email address and agree to receive email updates.')
    destination = request.POST.get('next') or request.META.get('HTTP_REFERER', '')
    if url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
        return redirect(destination)
    return redirect('home')


def information_page(request, slug):
    pages = {
        'about': ('About MENVI Fashions', [
            'MENVI Fashions is a men’s clothing shop. The collection is managed directly through the MENVI product catalogue.',
            'Product descriptions, fabric details, fit notes and size measurements are shown when those details have been supplied and verified.',
        ]),
        'contact': ('Contact MENVI Fashions', [
            'For product, delivery or order questions, contact the MENVI team using the details below.',
        ]),
        'faq': ('Frequently asked questions', [
            'How much is delivery? Delivery is ₹{} below ₹{} and free for orders of ₹{} or more.'.format(settings.STANDARD_SHIPPING_FEE, settings.FREE_SHIPPING_THRESHOLD, settings.FREE_SHIPPING_THRESHOLD),
            'Which payment methods are available? Online checkout is handled by Razorpay when merchant credentials are configured. Cash on delivery is available if selected at checkout.',
            'How do I check my order? Sign in to view orders on your account page. Guest order confirmations are available in the browser session used to place the order.',
            'What are the return and exchange terms? See the Returns & Exchanges page or contact MENVI before ordering for current eligibility.',
        ]),
        'shipping': ('Shipping information', [
            'Delivery is ₹{} for orders below ₹{} and free for orders of ₹{} or more.'.format(settings.STANDARD_SHIPPING_FEE, settings.FREE_SHIPPING_THRESHOLD, settings.FREE_SHIPPING_THRESHOLD),
            settings.STORE_DELIVERY_POLICY or 'Delivery timelines and serviceability are not currently published. Contact MENVI with your PIN code before ordering to confirm an estimate.',
        ]),
        'returns': ('Returns & exchanges', [
            settings.STORE_RETURN_POLICY or 'Return and exchange eligibility has not been published. Please contact MENVI before ordering to confirm the current terms.',
        ]),
        'cancellation': ('Cancellation policy', [
            'Cancellation and refund terms have not been published. Contact MENVI with your order ID as soon as possible to confirm whether cancellation is available.',
        ]),
        'privacy': ('Privacy notice', [
            'The shop stores customer contact and delivery details, account credentials, cart contents, newsletter consent and order records to provide shopping and order management features.',
            'Passwords are stored using Django’s password hashing. One-time verification codes are stored as hashes and expire after five minutes.',
            'Online payments are processed by Razorpay. MENVI does not store payment card numbers or security codes.',
            'Contact MENVI to ask about customer information associated with your account or order.',
        ]),
        'terms': ('Terms of sale', [
            'Prices are shown in Indian rupees. Product availability and stock can change until an order is accepted.',
            'Online payments are confirmed only after server-side verification with Razorpay. A payment screen alone does not confirm an order.',
            'Delivery charges are ₹{} below ₹{} and free for orders of ₹{} or more.'.format(settings.STANDARD_SHIPPING_FEE, settings.FREE_SHIPPING_THRESHOLD, settings.FREE_SHIPPING_THRESHOLD),
            'Return, exchange, cancellation and refund eligibility must be confirmed with MENVI before ordering until full terms are published.',
        ]),
    }
    page = pages.get(slug)
    if not page:
        return get_object_or_404(Product, pk=-1)
    return render(request, 'store/information_page.html', {
        'page_title': page[0],
        'paragraphs': page[1],
        'contact_email': settings.STORE_CONTACT_EMAIL,
        'contact_phone': settings.STORE_CONTACT_PHONE,
        'business_address': settings.STORE_BUSINESS_ADDRESS,
    })


def _customer_login_page(request, *, step='phone', mode='phone', phone_form=None,
                         otp_form=None, setup_form=None, email_form=None,
                         pending=None, otp_locked=False):
    next_url = _safe_customer_next(
        request,
        request.POST.get('next') or request.GET.get('next') or (pending or {}).get('next', ''),
    )
    resend_wait = 0
    masked_phone = ''
    debug_login_otp = ''
    if pending:
        masked_phone = _mask_customer_phone(pending.get('phone'))
        if step == 'otp':
            challenge = OTPVerification.objects.filter(
                pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=False,
            ).first()
            if challenge:
                otp_locked = otp_locked or challenge.attempts >= 5
                elapsed = int((timezone.now() - challenge.created_at).total_seconds())
                resend_wait = max(0, 30 - elapsed)
                if settings.DEBUG and challenge.attempts < 5 and elapsed < 5 * 60:
                    debug_login_otp = pending.get('debug_code', '')
    return render(request, 'store/account_login.html', {
        'step': step,
        'mode': mode,
        'next': next_url,
        'masked_phone': masked_phone,
        'debug_login_otp': debug_login_otp,
        'resend_wait': resend_wait,
        'otp_locked': otp_locked,
        'phone_form': phone_form or PhoneLoginForm(),
        'otp_form': otp_form or OTPVerifyForm(),
        'setup_form': setup_form or CustomerSetupForm(),
        'email_form': email_form or CustomerAuthenticationForm(request),
    })


def _customer_login_url(request, destination=''):
    safe_destination = _safe_customer_next(request, destination)
    if not safe_destination:
        return reverse('customer_login')
    return f"{reverse('customer_login')}?{urllib.parse.urlencode({'next': safe_destination})}"


def customer_login(request):
    if request.user.is_authenticated:
        return redirect('manage_dashboard' if request.user.is_staff else 'account')

    mode = 'email' if (request.POST.get('mode') or request.GET.get('mode')) == 'email' else 'phone'
    next_url = _safe_customer_next(request, request.POST.get('next') or request.GET.get('next', ''))

    if request.method == 'POST':
        action = request.POST.get('action', '')

        if action == 'change_number':
            pending = request.session.get('pending_customer_login') or {}
            if pending.get('challenge_id'):
                OTPVerification.objects.filter(
                    pk=pending['challenge_id'], is_verified=False,
                ).update(attempts=5)
            request.session.pop('pending_customer_login', None)
            request.session.pop('pending_customer_setup', None)
            request.session.pop('pending_registration', None)
            return redirect(_customer_login_url(request, pending.get('next', '')))

        if mode == 'email' and action == 'email_login':
            form = CustomerAuthenticationForm(request, data=request.POST)
            if form.is_valid():
                request.session.pop('pending_customer_login', None)
                request.session.pop('pending_customer_setup', None)
                return _customer_login_response(request, form.get_user(), next_url)
            return _customer_login_page(request, step='email', mode='email', email_form=form)

        if action == 'request_otp':
            form = PhoneLoginForm(request.POST)
            if form.is_valid():
                pending = request.session.get('pending_customer_login') or {}
                state = _issue_customer_login_otp(
                    request, form.cleaned_data['phone'], next_url,
                    previous_challenge_id=pending.get('challenge_id'),
                )
                if state in {'sent', 'debug'}:
                    messages.info(
                        request,
                        'A WhatsApp verification code was requested.' if state == 'sent'
                        else 'WhatsApp skipped in development. Check the server console for the test code.',
                    )
                    return redirect(_customer_login_url(request, next_url))
                if state == 'rate_limited':
                    form.add_error(None, 'Too many code requests. Please wait a few minutes and try again.')
                else:
                    form.add_error(None, 'We could not send a verification code right now. Please try again later.')
            return _customer_login_page(request, phone_form=form)

        if action == 'resend_otp':
            pending = request.session.get('pending_customer_login') or {}
            challenge = OTPVerification.objects.filter(
                pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=False,
            ).first()
            if not challenge or challenge.created_at < timezone.now() - timedelta(minutes=5):
                destination = pending.get('next', '')
                request.session.pop('pending_customer_login', None)
                messages.error(request, 'That verification request has expired. Start again.')
                return redirect(_customer_login_url(request, destination))
            elapsed = int((timezone.now() - challenge.created_at).total_seconds())
            if elapsed < 30:
                messages.info(request, 'Please wait before requesting another code.')
                return redirect('customer_login')
            state = _issue_customer_login_otp(
                request, pending['phone'], pending.get('next', ''), previous_challenge_id=challenge.pk,
            )
            if state in {'sent', 'debug'}:
                messages.info(
                    request,
                    'A new WhatsApp verification code was requested.' if state == 'sent'
                    else 'WhatsApp skipped in development. Check the server console for the test code.',
                )
            elif state == 'rate_limited':
                messages.error(request, 'Too many code requests. Please wait a few minutes and try again.')
            else:
                messages.error(request, 'We could not send a verification code right now. Please try again later.')
            return redirect('customer_login')

        if action == 'verify_otp':
            pending = request.session.get('pending_customer_login') or {}
            challenge = OTPVerification.objects.filter(
                pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=False,
            ).first()
            if not pending or not challenge:
                destination = pending.get('next', '')
                request.session.pop('pending_customer_login', None)
                messages.error(request, 'That verification request is no longer available. Start again.')
                return redirect(_customer_login_url(request, destination))
            if challenge.created_at < timezone.now() - timedelta(minutes=5):
                destination = pending.get('next', '')
                request.session.pop('pending_customer_login', None)
                messages.error(request, 'That verification request has expired. Start again.')
                return redirect(_customer_login_url(request, destination))

            form = OTPVerifyForm(request.POST)
            if not form.is_valid():
                return _customer_login_page(request, step='otp', pending=pending, otp_form=form)

            verified = False
            locked = False
            with transaction.atomic():
                challenge = OTPVerification.objects.select_for_update().filter(
                    pk=pending['challenge_id'], phone=pending['phone'], is_verified=False,
                ).first()
                if not challenge or challenge.created_at < timezone.now() - timedelta(minutes=5):
                    locked = True
                elif challenge.attempts >= 5:
                    locked = True
                elif check_password(form.cleaned_data['otp_code'], challenge.otp_hash):
                    challenge.is_verified = True
                    challenge.save(update_fields=['is_verified'])
                    verified = True
                else:
                    challenge.attempts += 1
                    challenge.save(update_fields=['attempts'])

            if locked:
                request.session.pop('pending_customer_login', None)
                messages.error(request, 'This code can no longer be used. Request a new one.')
                return redirect(_customer_login_url(request, pending.get('next', '')))
            if not verified:
                form.add_error(None, 'That code could not be verified. Check it or request a new one.')
                return _customer_login_page(
                    request, step='otp', pending=pending, otp_form=form,
                    otp_locked=challenge.attempts >= 5,
                )

            user, _profile = _customer_for_verified_phone(pending['phone'])
            if user:
                request.session.pop('pending_customer_login', None)
                return _customer_login_response(request, user, pending.get('next', ''))

            request.session.pop('pending_customer_login', None)
            request.session['pending_customer_setup'] = {
                'phone': pending['phone'],
                'challenge_id': pending['challenge_id'],
                'next': pending.get('next', ''),
            }
            return redirect('customer_login')

        if action == 'complete_profile':
            pending = request.session.get('pending_customer_setup') or {}
            challenge = OTPVerification.objects.filter(
                pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=True,
            ).first()
            if not pending or not challenge or challenge.created_at < timezone.now() - timedelta(minutes=5):
                destination = pending.get('next', '')
                request.session.pop('pending_customer_setup', None)
                messages.error(request, 'Your verification has expired. Start again.')
                return redirect(_customer_login_url(request, destination))

            form = CustomerSetupForm(request.POST)
            if not form.is_valid():
                return _customer_login_page(request, step='profile', pending=pending, setup_form=form)

            parts = form.cleaned_data['name'].strip().split()
            first_name, last_name = parts[0], ' '.join(parts[1:])
            try:
                with transaction.atomic():
                    user, profile = _customer_for_verified_phone(pending['phone'])
                    if user is None:
                        user = User.objects.create_user(
                            username=_customer_username_for_phone(pending['phone']),
                            password=None,
                            first_name=first_name,
                            last_name=last_name,
                            email=form.cleaned_data['email'],
                        )
                        profile = CustomerProfile.objects.create(user=user, phone=pending['phone'])
            except IntegrityError:
                user, profile = _customer_for_verified_phone(pending['phone'])
                if user is None or profile is None:
                    form.add_error(None, 'We could not finish setting up your account. Please try again.')
                    return _customer_login_page(request, step='profile', pending=pending, setup_form=form)

            request.session.pop('pending_customer_setup', None)
            if user and profile:
                messages.success(request, 'Your MENVI account is ready.')
                return _customer_login_response(request, user, pending.get('next', ''))
            form.add_error(None, 'We could not finish setting up your account. Please try again.')
            return _customer_login_page(request, step='profile', pending=pending, setup_form=form)

    pending_setup = request.session.get('pending_customer_setup')
    if pending_setup:
        challenge = OTPVerification.objects.filter(
            pk=pending_setup.get('challenge_id'), phone=pending_setup.get('phone'), is_verified=True,
        ).first()
        if challenge and challenge.created_at >= timezone.now() - timedelta(minutes=5):
            return _customer_login_page(request, step='profile', pending=pending_setup)
        request.session.pop('pending_customer_setup', None)
        messages.error(request, 'Your verification has expired. Start again.')

    pending = request.session.get('pending_customer_login')
    if pending:
        challenge = OTPVerification.objects.filter(
            pk=pending.get('challenge_id'), phone=pending.get('phone'), is_verified=False,
        ).first()
        if challenge and challenge.created_at >= timezone.now() - timedelta(minutes=5):
            return _customer_login_page(
                request, step='otp', pending=pending, otp_locked=challenge.attempts >= 5,
            )
        request.session.pop('pending_customer_login', None)
        messages.error(request, 'That verification request has expired. Start again.')

    if mode == 'email':
        return _customer_login_page(request, step='email', mode='email', email_form=CustomerAuthenticationForm(request))
    return _customer_login_page(request)


def customer_register(request):
    """Keep the legacy register URL as an alias for the unified phone-first entry."""
    request.session.pop('pending_registration', None)
    return redirect(_customer_login_url(request, request.GET.get('next') or request.POST.get('next', '')))


def verify_registration_otp(request):
    """Legacy OTP URL now returns to the unified customer login flow."""
    pending = request.session.pop('pending_registration', {})
    return redirect(_customer_login_url(request, pending.get('next', '')))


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
    order = get_object_or_404(Order.objects.select_related('shipping_detail').prefetch_related('status_history', 'items'), order_id=order_id)
    profile = getattr(request.user, 'customer_profile', None)
    is_owner = (order.user == request.user) or bool(profile and profile.phone and order.phone == profile.phone)
    if not is_owner and not request.user.is_staff:
        messages.error(request, "You do not have permission to view this order.")
        return redirect('account')
    return render(request, 'store/order_detail.html', {'order': order, 'shipping': getattr(order, 'shipping_detail', None), 'status_timeline': order.status_history.all(),
        'return_requests': order.return_requests.filter(customer=request.user).select_related('order_item'),
        'exchange_colors': sorted({color for item in order.items.select_related('product') if item.product_id for color in item.product.color_list})})


@login_required(login_url='customer_login')
@require_POST
def customer_return_request(request, order_id):
    order = get_object_or_404(Order.objects.prefetch_related('items', 'status_history'), order_id=order_id, user=request.user)
    photo = request.FILES.get('evidence_photo')
    try:
        from store.services.uploads import to_webp
        from store.services.returns import request_return
        item = get_object_or_404(order.items, pk=request.POST.get('order_item_id'))
        request_return(order=order, customer=request.user, order_item=item,
            request_type=request.POST.get('request_type'), reason=request.POST.get('reason', ''),
            photo=to_webp(photo) if photo else None, exchange_size=request.POST.get('exchange_size', '').upper(),
            exchange_color=request.POST.get('exchange_color', '').strip())
        messages.success(request, 'Your request has been sent to MENVI Fashions for review.')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('customer_order_detail', order_id=order.order_id)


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
    cart_items = list(cart)
    active_offers = Offer.objects.filter(active=True).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.localdate())
    ).exclude(code__icontains='zenzee')

    return render(request, 'store/cart.html', {
        'cart': cart,
        'can_checkout': bool(cart_items) and all(item['is_available'] for item in cart_items),
        'subtotal': cart.get_subtotal(),
        'discount': cart.get_discount(),
        'shipping': cart.get_shipping_fee(),
        'free_shipping_remaining': cart.get_free_shipping_remaining(),
        'total': cart.get_total(),
        'coupon': cart.get_coupon(),
        'active_offers': active_offers,
        'delivery_options': get_delivery_policy(),
        'delivery_pincode': request.session.get('delivery_pincode', ''),
    })


@require_POST
def cart_add(request, pk):
    cart = Cart(request)
    product = get_object_or_404(Product, pk=pk)
    if not product.available or product.stock <= 0:
        messages.error(request, 'This item is currently unavailable.')
        return redirect('product_detail', pk=pk)
    size = request.POST.get('size', 'M').upper()
    color = request.POST.get('color', product.color_list[0])
    matching_color = next((value for value in product.color_list if value.casefold() == color.casefold()), None)
    if not matching_color or size not in {'S', 'M', 'L', 'XL', 'XXL'}:
        messages.error(request, 'Please choose a color offered for this product.')
        return redirect('product_detail', pk=pk)
    color = matching_color
    try:
        quantity = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        quantity = 1

    # Check available stock
    size_variant = ProductSizeStock.objects.filter(product=product, size=size, color__iexact=color).first() or ProductSizeStock.objects.filter(product=product, size=size, color='').first()
    has_size_variants = product.size_stocks.exists()
    max_stock = size_variant.stock if size_variant else (0 if has_size_variants else product.stock)
    current_quantity = cart.cart.get(cart._item_key(product.pk, size, color), {}).get('quantity', 0)
    try:
        quantity = max(1, min(quantity, 99))
        current_quantity = int(current_quantity)
    except (TypeError, ValueError):
        quantity, current_quantity = 1, 0
    if max_stock <= 0 or current_quantity + quantity > max_stock:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': f'Only {max(0, max_stock - current_quantity)} available in size {size}.'}, status=400)
        messages.error(request, f'Only {max(0, max_stock - current_quantity)} available in size {size}.')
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

    product = get_object_or_404(Product, pk=product_id, available=True)
    size = str(size).upper()
    if size not in {'S', 'M', 'L', 'XL', 'XXL'}:
        return HttpResponseBadRequest('Invalid size.')
    if color not in product.color_list:
        return HttpResponseBadRequest('Invalid colour.')
    size_stock = ProductSizeStock.objects.filter(product=product, size=size, color__iexact=color).first() or ProductSizeStock.objects.filter(product=product, size=size, color='').first()
    has_size_variants = product.size_stocks.exists()
    max_stock = size_stock.stock if size_stock else (0 if has_size_variants else product.stock)
    key = cart._item_key(product.pk, size, color)
    try:
        current_quantity = int(cart.cart.get(key, {}).get('quantity', 0))
        if action == 'inc':
            target_quantity = current_quantity + 1
        elif action == 'dec':
            target_quantity = current_quantity - 1
        elif action == 'set':
            target_quantity = int(request.POST.get('quantity', 1))
        else:
            return HttpResponseBadRequest('Invalid cart action.')
    except (TypeError, ValueError):
        return HttpResponseBadRequest('Invalid quantity.')
    if action != 'dec' and (target_quantity < 1 or target_quantity > max_stock or target_quantity > 99):
        messages.error(request, f'Only {max_stock} available in size {size}.')
        return redirect('cart_detail')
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


@require_POST
def cart_remove(request, pk, size):
    cart = Cart(request)
    cart.remove(product_id=str(pk), size=size, color=request.POST.get('color', ''))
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


@require_POST
def remove_coupon_view(request):
    cart = Cart(request)
    cart.remove_coupon()
    messages.info(request, "Promo code removed.")
    return redirect('cart_detail')


# ==========================================
# CHECKOUT & PAYMENT INTEGRATION
# ==========================================

def checkout(request):
    if request.user.is_authenticated and getattr(getattr(request.user, 'customer_profile', None), 'is_blocked', False):
        logout(request)
        messages.error(request, 'This customer account cannot place orders. Please contact MENVI Fashions support.')
        return redirect('customer_login')
    cart = Cart(request)
    if len(cart) == 0:
        messages.warning(request, "Your cart is empty. Add products to proceed.")
        return redirect('product_list')
    if any(not item['is_available'] for item in cart):
        messages.error(request, 'One or more items in your bag are no longer available. Update your bag before checkout.')
        return redirect('cart_detail')

    subtotal = cart.get_subtotal()
    discount = cart.get_discount()
    shipping = cart.get_shipping_fee()
    total = cart.get_total()

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            from store.services.coupons import usable_offer
            submitted_phone = form.cleaned_data['phone']
            coupon = usable_offer(cart.coupon_code, subtotal, request.user if request.user.is_authenticated else None, submitted_phone) if cart.coupon_code else None
            if cart.coupon_code and not coupon:
                cart.remove_coupon()
                messages.error(request, 'This promo code is no longer valid for this order or customer.')
                return redirect('cart_detail')
            discount = coupon.calculate_discount(subtotal) if coupon else Decimal('0.00')
            shipping = cart.get_shipping_fee(pincode=form.cleaned_data['pincode'])
            total = subtotal - discount + shipping
            blocked_phone = CustomerProfile.objects.filter(phone=form.cleaned_data['phone'], is_blocked=True).exists()
            if blocked_phone:
                messages.error(request, 'This customer account cannot place orders. Please contact MENVI Fashions support.')
                return redirect('cart_detail')
            order = form.save(commit=False)
            order.order_id = f"MENVI-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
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
            if coupon:
                order.coupon_code = coupon.code
                order.coupon_offer = coupon
            order.shipping_fee = shipping
            order.total_amount = total

            # Payment handling
            payment_method = form.cleaned_data['payment_method']
            order.payment_method = payment_method

            if payment_method == 'cod':
                order.payment_status = 'pending'
                order.order_status = 'placed'
                try:
                    with transaction.atomic():
                        order.save()
                        for item in cart:
                            OrderItem.objects.create(
                                order=order,
                                product=item['product'],
                                product_name=item['product'].name,
                                product_image=item['product'].image.url if item['product'].image else '',
                                size=item['size'], color=item['color'], price=item['price'], quantity=item['quantity']
                            )
                        if not decrement_order_inventory(order):
                            raise ValidationError('Stock changed while placing your order. Please check your bag and try again.')
                except ValidationError as error:
                    messages.error(request, error.messages[0])
                    return redirect('cart_detail')

                cart.clear()
                remember_guest_order(request, order.order_id)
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
    if not mark_order_paid(order, payment_id):
        logger.error('Captured payment %s could not be matched to available inventory for order %s', payment_id, order.order_id)
        return JsonResponse({'status': 'failed', 'message': 'Payment was received, but the order needs support review. Please contact MENVI Fashions.'}, status=409)
    request.session.pop('pending_razorpay_order', None)
    remember_guest_order(request, order.order_id)
    cart = Cart(request)
    cart.clear()

    return JsonResponse({'status': 'success', 'redirect_url': f"/order/{order.order_id}/success/"})


@csrf_exempt
@require_POST
@transaction.atomic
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
    from .models import RazorpayWebhookEvent, ReturnRequest
    event_type = str(event.get('event', 'unknown'))[:100]
    # Razorpay signs the body. Hashing that signed body makes the idempotency
    # key tamper-proof even if a replay changes an unsigned transport header.
    event_id = hashlib.sha256(request.body).hexdigest()
    webhook_event, created = RazorpayWebhookEvent.objects.get_or_create(event_id=event_id, defaults={'event_type': event_type})
    if not created and webhook_event.is_processed:
        return JsonResponse({'status': 'already processed'})
    if event_type == 'payment.captured':
        payment = event.get('payload', {}).get('payment', {}).get('entity', {})
        order = Order.objects.filter(gateway_order_id=payment.get('order_id', '')).first()
        if order and payment.get('status') == 'captured' and payment.get('amount') == int(order.total_amount * 100):
            if not mark_order_paid(order, payment.get('id', '')):
                logger.error('Captured payment webhook could not reserve inventory for order %s', order.order_id)
                return JsonResponse({'status': 'payment captured but inventory is unavailable'}, status=500)
    elif event_type == 'payment.failed':
        payment = event.get('payload', {}).get('payment', {}).get('entity', {})
        order = Order.objects.filter(gateway_order_id=payment.get('order_id', '')).first()
        if order and order.payment_status == 'pending':
            with transaction.atomic():
                order = Order.objects.select_for_update().get(pk=order.pk)
                order.payment_status = 'failed'
                order.save(update_fields=['payment_status', 'updated_at'])
                from store.services.status import change_status
                change_status(order, 'payment_failed', None, note='Payment gateway reported failure.')
    elif event_type == 'refund.processed':
        refund = event.get('payload', {}).get('refund', {}).get('entity', {})
        rr = ReturnRequest.objects.filter(gateway_refund_id=refund.get('id', ''), status='refund_initiated').first()
        if (rr and refund.get('status') == 'processed'
                and refund.get('payment_id') == rr.order.payment_id
                and int(refund.get('amount', 0)) == int((rr.refund_amount or Decimal('0.00')) * 100)):
            from store.services.returns import transition_return
            transition_return(rr, target='refunded', user=None, note='Razorpay confirmed refund via signed webhook.', gateway_verified=True)
    elif event_type == 'refund.failed':
        refund = event.get('payload', {}).get('refund', {}).get('entity', {})
        rr = ReturnRequest.objects.filter(gateway_refund_id=refund.get('id', ''), status='refund_initiated').first()
        if (rr and refund.get('payment_id') == rr.order.payment_id
                and int(refund.get('amount', 0)) == int((rr.refund_amount or Decimal('0.00')) * 100)):
            before = {'gateway_refund_id': rr.gateway_refund_id, 'status': rr.status}
            rr.gateway_refund_id = ''
            rr.refund_amount = None
            rr.seller_note = 'Razorpay reported refund failure; owner/manager can retry after checking the gateway.'
            rr.save(update_fields=['gateway_refund_id', 'refund_amount', 'seller_note', 'updated_at'])
            from store.services.audit import log_action
            log_action(None, 'razorpay_refund_failed', rr, before=before,
                after={'status': rr.status, 'gateway_refund_id': ''})
    webhook_event.is_processed = True
    webhook_event.save(update_fields=['is_processed'])
    return JsonResponse({'status': 'ok'})


def order_success(request, order_id):
    order = get_object_or_404(Order, order_id=order_id)
    is_owner = request.user.is_authenticated and order.user_id == request.user.pk
    has_guest_confirmation = order.order_id in request.session.get('confirmed_order_ids', []) or request.session.get('confirmed_order_id') == order.order_id
    if not (is_owner or has_guest_confirmation or request.user.is_staff):
        return get_object_or_404(Order, pk=-1)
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


@require_POST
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

            product.stock = total_stock
            product.available = total_stock > 0 and product.available
            product.save(update_fields=['stock', 'available', 'updated_at'])

            messages.success(request, f"Product '{product.name}' created successfully!")
            return redirect('manage_products')
    else:
        form = ProductForm(initial={'stock': 45})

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
            total_stock = 0
            for sz in ['S', 'M', 'L', 'XL', 'XXL']:
                qty = form.cleaned_data.get(f'stock_{sz.lower()}', 0) or 0
                ProductSizeStock.objects.update_or_create(
                    product=product,
                    size=sz,
                    defaults={'stock': qty}
                )
                total_stock += qty

            product.stock = total_stock
            product.save(update_fields=['stock', 'available', 'updated_at'])

            messages.success(request, f"Product '{product.name}' updated successfully!")
            return redirect('manage_products')
    else:
        initial = {
            'stock': product.stock,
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
        sizes_data = {}
        for sz in ['S', 'M', 'L', 'XL', 'XXL']:
            field_name = f"stock_{product_id}_{sz}"
            try:
                qty = int(request.POST.get(field_name, 0))
            except (TypeError, ValueError):
                messages.error(request, f'Enter a whole number for size {sz}.')
                return redirect('manage_stock')
            if qty < 0 or qty > 100000:
                messages.error(request, f'Stock for size {sz} must be between 0 and 100,000.')
                return redirect('manage_stock')
            sizes_data[sz] = qty

        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=product.pk)
            new_total_stock = sum(sizes_data.values())
            for sz, qty in sizes_data.items():
                ProductSizeStock.objects.update_or_create(
                    product=product,
                    size=sz,
                    defaults={'stock': qty}
                )
            product.stock = new_total_stock
            product.available = new_total_stock > 0
            product.save(update_fields=['stock', 'available', 'updated_at'])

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
@user_passes_test(lambda user: user.is_authenticated and user.is_staff and user.has_perm('store.view_order'))
def manage_orders(request):
    orders = Order.objects.all().prefetch_related('items').order_by('-created_at')
    status_filter = request.GET.get('status')
    if status_filter:
        orders = orders.filter(order_status=status_filter)

    if request.method == 'POST':
        if not request.user.has_perm('store.change_order'):
            raise PermissionDenied
        order_id = request.POST.get('order_id')
        order = get_object_or_404(Order, order_id=order_id)
        form = OrderManagementForm(request.POST, instance=order)
        if form.is_valid():
            try:
                with transaction.atomic():
                    order.tracking_number = form.cleaned_data['tracking_number']
                    order.tracking_url = form.cleaned_data['tracking_url']
                    order.save(update_fields=['tracking_number', 'tracking_url', 'updated_at'])
                    if form.cleaned_data['order_status'] != order.order_status:
                        from store.services.status import change_status
                        change_status(order, form.cleaned_data['order_status'], request.user, note='Updated via legacy order manager.')
                messages.success(request, f"Order #{order.order_id} fulfillment details updated.")
            except ValidationError as error:
                messages.error(request, '; '.join(error.messages))
        else:
            messages.error(request, form.errors.as_text())
        return redirect('manage_orders')

    return render(request, 'store/manage_orders.html', {
        'orders': orders,
        'status_filter': status_filter,
        'order_status_choices': Order.ORDER_STATUS_CHOICES,
    })
