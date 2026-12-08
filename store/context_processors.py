from .cart import Cart
from .models import Category
from django.conf import settings


def store_context(request):
    cart = Cart(request)
    wishlist_product_ids = [
        int(value) for value in request.session.get('menvi_wishlist', [])
        if str(value).isdigit()
    ]
    return {
        'cart': cart,
        'cart_item_count': len(cart),
        'wishlist_product_ids': wishlist_product_ids,
        'wishlist_item_count': len(wishlist_product_ids),
        'categories': Category.objects.all(),
        'store_contact_email': settings.STORE_CONTACT_EMAIL,
        'store_contact_phone': settings.STORE_CONTACT_PHONE,
        'store_business_address': settings.STORE_BUSINESS_ADDRESS,
        'free_shipping_threshold': settings.FREE_SHIPPING_THRESHOLD,
        'standard_shipping_fee': settings.STANDARD_SHIPPING_FEE,
        'canonical_url': request.build_absolute_uri(request.path),
    }
