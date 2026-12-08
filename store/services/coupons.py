from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from store.models import CouponRedemption, Offer, Order
from store.services.audit import log_action


def usable_offer(code, subtotal, user=None, phone=''):
    offer = Offer.objects.filter(code__iexact=(code or '').strip(), active=True).first()
    today = timezone.localdate()
    if not offer or (offer.starts_at and offer.starts_at > today) or (offer.valid_until and offer.valid_until < today):
        return None
    if subtotal < offer.min_order_amount:
        return None
    if offer.usage_limit is not None and offer.redemptions.count() >= offer.usage_limit:
        return None
    if offer.per_user_limit is not None:
        identity = Q(user=user) if user and user.is_authenticated else Q()
        if phone:
            identity |= Q(order__phone=phone)
        if (user and user.is_authenticated) or phone:
            if offer.redemptions.filter(identity).distinct().count() >= offer.per_user_limit:
                return None
    return offer


@transaction.atomic
def redeem_order_coupon(order):
    """Record a coupon exactly once after server-side payment confirmation."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.payment_status != 'paid' or not order.coupon_code or hasattr(order, 'coupon_redemption'):
        return None
    offer = Offer.objects.select_for_update().filter(pk=order.coupon_offer_id).first() if order.coupon_offer_id else Offer.objects.select_for_update().filter(code__iexact=order.coupon_code).first()
    if not offer:
        return None
    # The price and discount were frozen on the order before payment; this record is
    # an accounting entry, not a source of customer-submitted pricing.
    redemption = CouponRedemption.objects.create(offer=offer, order=order, user=order.user,
        discount_amount=order.discount_amount)
    log_action(None, 'coupon_redeemed', redemption, after={'code': offer.code, 'order_id': order.order_id, 'discount': str(order.discount_amount)})
    return redemption
