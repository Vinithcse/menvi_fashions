from .cart import Cart
from .models import Category


def store_context(request):
    cart = Cart(request)
    return {
        'cart': cart,
        'cart_item_count': len(cart),
        'categories': Category.objects.all(),
    }
