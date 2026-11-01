from decimal import Decimal
from django.conf import settings
from django.utils.text import slugify
from .models import Product, Offer


CART_SESSION_ID = 'menvi_cart'
COUPON_SESSION_ID = 'menvi_coupon'


class Cart:
    def __init__(self, request):
        self.session = request.session
        cart = self.session.get(CART_SESSION_ID)
        if not cart:
            cart = self.session[CART_SESSION_ID] = {}
        self.cart = cart
        self.coupon_code = self.session.get(COUPON_SESSION_ID)

    def _item_key(self, product_id, size, color=''):
        return f"{product_id}_{size}_{slugify(color) or 'default'}"

    def add(self, product, size='M', color='', quantity=1, override_quantity=False):
        product_id = str(product.id)
        size = str(size).upper()
        color = str(color or product.color_list[0])[:50]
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
            self.remove(product_id, size)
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
        self.session.modified = True

    def clear(self):
        self.session[CART_SESSION_ID] = {}
        if COUPON_SESSION_ID in self.session:
            del self.session[COUPON_SESSION_ID]
        self.save()

    def __iter__(self):
        product_ids = [item['product_id'] for item in self.cart.values()]
        products = Product.objects.filter(id__in=product_ids)
        product_map = {str(p.id): p for p in products}

        for key, item in list(self.cart.items()):
            p = product_map.get(str(item['product_id']))
            if not p:
                continue
            item_copy = item.copy()
            item_copy['product'] = p
            item_copy.setdefault('color', p.color_list[0])
            item_copy['price'] = Decimal(item['price'])
            item_copy['total_price'] = item_copy['price'] * item_copy['quantity']
            item_copy['key'] = key
            yield item_copy

    def __len__(self):
        return sum(item['quantity'] for item in self.cart.values())

    def get_subtotal(self):
        return sum(Decimal(item['price']) * item['quantity'] for item in self.cart.values())

    def apply_coupon(self, code):
        code = code.strip().upper()
        try:
            offer = Offer.objects.get(code__iexact=code, active=True)
            subtotal = self.get_subtotal()
            if subtotal < offer.min_order_amount:
                return False, f"Minimum order of ₹{offer.min_order_amount} required for code {code}."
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
            return Offer.objects.get(code__iexact=self.coupon_code, active=True)
        except Offer.DoesNotExist:
            return None

    def get_discount(self):
        coupon = self.get_coupon()
        if not coupon:
            return Decimal('0.00')
        subtotal = self.get_subtotal()
        return coupon.calculate_discount(subtotal)

    def get_shipping_fee(self):
        subtotal = self.get_subtotal()
        if subtotal == 0 or subtotal >= Decimal('999.00'):
            return Decimal('0.00')
        return Decimal('99.00')

    def get_free_shipping_remaining(self):
        subtotal = self.get_subtotal()
        threshold = Decimal('999.00')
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
