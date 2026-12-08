from decimal import Decimal
from django.conf import settings
from django.utils.text import slugify
from django.utils import timezone
from .models import Product, Offer, ProductSizeStock, BusinessSettings
from .services.coupons import usable_offer


CART_SESSION_ID = 'menvi_cart'
COUPON_SESSION_ID = 'menvi_coupon'


def valid_indian_pincode(value):
    value = str(value or '')
    return len(value) == 6 and value.isascii() and value.isdigit() and value[0] != '0'


def get_delivery_policy():
    return BusinessSettings.objects.order_by('pk').first() or BusinessSettings()


def shipping_fee_for(subtotal, *, pincode=None, policy=None):
    if pincode is not None and not valid_indian_pincode(pincode):
        raise ValueError('A valid Indian PIN code is required to calculate delivery.')
    policy = policy or get_delivery_policy()
    if policy.free_delivery_all_pincodes:
        return Decimal('0.00')
    subtotal = Decimal(str(subtotal))
    threshold = Decimal(str(settings.FREE_SHIPPING_THRESHOLD))
    if subtotal == 0 or subtotal >= threshold:
        return Decimal('0.00')
    return Decimal(str(settings.STANDARD_SHIPPING_FEE)).quantize(Decimal('0.01'))


class Cart:
    def __init__(self, request):
        self.session = request.session
        self.user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
        profile = getattr(self.user, 'customer_profile', None) if self.user else None
        self.phone = (getattr(profile, 'phone', '') if profile else '') or self.session.get('customer_phone', '')
        cart = self.session.get(CART_SESSION_ID, {})
        self.cart = cart
        self.coupon_code = self.session.get(COUPON_SESSION_ID)

    def _item_key(self, product_id, size, color=''):
        return f"{product_id}_{size}_{slugify(color) or 'default'}"

    def add(self, product, size='M', color='', quantity=1, override_quantity=False):
        product_id = str(product.id)
        size = str(size).upper()
        color = str(color or product.color_list[0])[:50]
        quantity = max(1, min(int(quantity), 99))
        key = self._item_key(product_id, size, color)

        if key not in self.cart:
            self.cart[key] = {
                'product_id': product_id,
                'size': size,
                'color': color,
                'quantity': 0,
                'price': str(product.price),
            }

        if override_quantity:
            self.cart[key]['quantity'] = int(quantity)
        else:
            self.cart[key]['quantity'] += int(quantity)

        # Ensure not <= 0
        if self.cart[key]['quantity'] <= 0:
            self.remove(product_id, size, color)
        else:
            self.save()

    def decrement(self, product_id, size, color=''):
        key = self._item_key(product_id, size, color)
        if key not in self.cart:
            key = next((candidate for candidate, item in self.cart.items() if item.get('product_id') == str(product_id) and item.get('size') == str(size).upper() and item.get('color', color) == color), key)
        if key in self.cart:
            self.cart[key]['quantity'] -= 1
            if self.cart[key]['quantity'] <= 0:
                del self.cart[key]
            self.save()

    def remove(self, product_id, size, color=''):
        key = self._item_key(product_id, size, color)
        if key not in self.cart:
            key = next((candidate for candidate, item in self.cart.items() if item.get('product_id') == str(product_id) and item.get('size') == str(size).upper() and item.get('color', color) == color), key)
        if key in self.cart:
            del self.cart[key]
            self.save()

    def save(self):
        self.session[CART_SESSION_ID] = self.cart
        self.session.modified = True

    def clear(self):
        self.cart = {}
        self.session[CART_SESSION_ID] = self.cart
        if COUPON_SESSION_ID in self.session:
            del self.session[COUPON_SESSION_ID]
        self.save()

    def __iter__(self):
        product_ids = [item.get('product_id') for item in self.cart.values() if isinstance(item, dict)]
        products = Product.objects.filter(id__in=product_ids).prefetch_related('size_stocks')
        product_map = {str(p.id): p for p in products}

        for key, item in list(self.cart.items()):
            if not isinstance(item, dict):
                continue
            p = product_map.get(str(item.get('product_id')))
            if not p:
                continue
            try:
                quantity = max(1, min(int(item.get('quantity', 1)), 99))
            except (TypeError, ValueError):
                continue
            item_copy = item.copy()
            item_copy['product'] = p
            item_copy.setdefault('color', p.color_list[0])
            variants = list(p.size_stocks.all())
            variant = next((v for v in variants if v.size == item_copy['size'] and (v.color.casefold() == item_copy['color'].casefold() or not v.color)), None)
            price = variant.price_override if variant and variant.price_override is not None else p.price
            item_copy['variant'] = variant
            item_copy['price'] = price
            item_copy['quantity'] = quantity
            item_copy['total_price'] = price * quantity
            size_stock_variant = next((v for v in variants if v.size == item_copy['size'] and (v.color.casefold() == item_copy['color'].casefold() or not v.color)), None)
            size_stock = size_stock_variant.stock if size_stock_variant else None
            item_copy['available_stock'] = size_stock if size_stock is not None else (p.stock if not variants else 0)
            item_copy['is_available'] = p.available and p.stock > 0 and item_copy['available_stock'] > 0
            item_copy['key'] = key
            yield item_copy

    def __len__(self):
        return sum(
            min(99, max(0, int(item.get('quantity', 0))))
            for item in self.cart.values() if isinstance(item, dict)
            and str(item.get('quantity', '')).isdigit()
        )

    def get_subtotal(self):
        products = {str(p.pk): p for p in Product.objects.filter(
            pk__in=[item.get('product_id') for item in self.cart.values() if isinstance(item, dict)]
        ).prefetch_related('size_stocks')}
        subtotal = Decimal('0.00')
        for item in self.cart.values():
            if not isinstance(item, dict):
                continue
            try:
                quantity = int(item.get('quantity', 0))
                product = products.get(str(item.get('product_id')))
            except (TypeError, ValueError):
                continue
            if product and quantity > 0:
                size, color = str(item.get('size', '')).upper(), str(item.get('color', ''))
                variant = next((v for v in product.size_stocks.all() if v.size == size and (v.color.casefold() == color.casefold() or not v.color)), None)
                price = variant.price_override if variant and variant.price_override is not None else product.price
                subtotal += price * quantity
        return subtotal

    def apply_coupon(self, code):
        code = code.strip().upper()
        try:
            subtotal = self.get_subtotal()
            offer = usable_offer(code, subtotal, self.user, self.phone)
            if not offer:
                return False, "This promo code is invalid, expired, not yet active, below its minimum, or its use limit has been reached."
            self.session[COUPON_SESSION_ID] = offer.code
            self.coupon_code = offer.code
            self.save()
            return True, f"Promo code '{offer.code}' applied successfully!"
        except Offer.DoesNotExist:
            return False, "Invalid promo code."

    def remove_coupon(self):
        if COUPON_SESSION_ID in self.session:
            del self.session[COUPON_SESSION_ID]
            self.coupon_code = None
            self.save()

    def get_coupon(self):
        if not self.coupon_code:
            return None
        try:
            return usable_offer(self.coupon_code, self.get_subtotal(), self.user, self.phone)
        except Offer.DoesNotExist:
            return None

    def get_discount(self):
        coupon = self.get_coupon()
        if not coupon:
            return Decimal('0.00')
        subtotal = self.get_subtotal()
        return coupon.calculate_discount(subtotal)

    def get_shipping_fee(self, pincode=None):
        subtotal = self.get_subtotal()
        pincode = pincode if pincode is not None else self.session.get('delivery_pincode')
        if pincode and not valid_indian_pincode(pincode):
            pincode = None
        return shipping_fee_for(subtotal, pincode=pincode)

    def get_free_shipping_remaining(self):
        if get_delivery_policy().free_delivery_all_pincodes:
            return Decimal('0.00')
        subtotal = self.get_subtotal()
        threshold = Decimal(str(settings.FREE_SHIPPING_THRESHOLD))
        if subtotal >= threshold or subtotal == 0:
            return Decimal('0.00')
        return threshold - subtotal

    def get_total(self):
        subtotal = self.get_subtotal()
        if subtotal == 0:
            return Decimal('0.00')
        discount = self.get_discount()
        shipping = self.get_shipping_fee()
        total = (subtotal - discount) + shipping
        return max(Decimal('0.00'), total)
