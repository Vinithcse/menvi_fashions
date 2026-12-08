"""Order transition rules, transactional stock restoration, history and audit."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from store.models import Order, OrderStatusHistory, InventoryLog, Product, ProductSizeStock
from store.services.audit import log_action


# `placed` is the existing database value displayed as Pending.
ALLOWED_TRANSITIONS = {
    'placed': {'payment_confirmed', 'payment_failed', 'cancelled'},
    'payment_failed': {'cancelled'},
    'payment_confirmed': {'processing', 'cancelled', 'refunded'},
    'processing': {'packed', 'cancelled', 'returned', 'refunded'},
    'packed': {'shipped', 'cancelled', 'returned', 'refunded'},
    'shipped': {'out_for_delivery', 'returned', 'refunded'},
    'out_for_delivery': {'delivered', 'returned', 'refunded'},
    'delivered': {'returned', 'refunded'},
    'cancelled': {'refunded'},
    'returned': {'refunded'},
    'refunded': set(),
}


def _restore_cancelled_order_stock(order, user):
    if order.inventory_deducted:
        from store.services.inventory import restore_order_stock
        restore_order_stock(order, reason='cancelled_order', changed_by=user, note='Stock restored after order cancellation.')
        return
    sales = list(InventoryLog.objects.select_for_update().filter(order=order, reason='sale').select_related('product', 'size_stock'))
    restored = InventoryLog.objects.filter(order=order, reason='cancelled_order')
    if restored.exists():
        return
    for sale in sales:
        if sale.size_stock_id:
            variant = ProductSizeStock.objects.select_for_update().get(pk=sale.size_stock_id)
            variant.stock += abs(sale.quantity_delta)
            variant.save(update_fields=['stock'])
        if sale.product_id:
            product = Product.objects.select_for_update().get(pk=sale.product_id)
            product.stock += abs(sale.quantity_delta)
            product.available = product.stock > 0
            product.save(update_fields=['stock', 'available', 'updated_at'])
        InventoryLog.objects.create(
            order=order, product_id=sale.product_id, size_stock_id=sale.size_stock_id,
            quantity_delta=abs(sale.quantity_delta), reason='cancelled_order',
            note='Stock restored after order cancellation.', changed_by=user,
        )
    if sales:
        order.inventory_deducted = True
        order.inventory_restored = True
        order.save(update_fields=['inventory_deducted', 'inventory_restored', 'updated_at'])


@transaction.atomic
def change_status(order, new_status, user, note=''):
    """Lock and transition one order; side effects roll back together."""
    locked = Order.objects.select_for_update().get(pk=order.pk if isinstance(order, Order) else order)
    if new_status not in dict(Order.ORDER_STATUS_CHOICES):
        raise ValidationError({'order_status': 'Unknown order status.'})
    old_status = locked.order_status
    if new_status == old_status:
        return locked
    if new_status not in ALLOWED_TRANSITIONS.get(old_status, set()):
        raise ValidationError({'order_status': f'Cannot move order {locked.order_id} from {old_status} to {new_status}.'})
    if new_status == 'payment_failed' and locked.payment_status != 'failed':
        raise ValidationError({'order_status': 'Payment failure must be confirmed by the payment gateway first.'})
    if new_status == 'refunded' and locked.payment_status != 'refunded':
        raise ValidationError({'order_status': 'Refund status must be verified by the payment gateway first.'})
    if new_status == 'shipped':
        shipping = getattr(locked, 'shipping_detail', None)
        if not shipping or not shipping.courier_name.strip() or not shipping.awb_number.strip() or not shipping.expected_delivery_date:
            raise ValidationError({'shipping': 'Save courier, AWB and expected delivery date before shipping.'})

    if new_status == 'cancelled':
        _restore_cancelled_order_stock(locked, user)
    locked.order_status = new_status
    locked.save(update_fields=['order_status', 'updated_at'])
    OrderStatusHistory.objects.create(order=locked, from_status=old_status, to_status=new_status, changed_by=user, note=note)
    log_action(user, 'order_status_changed', locked, before={'status': old_status}, after={'status': new_status, 'note': note})
    from store.services.notifications import notify_order_status
    transaction.on_commit(lambda order_pk=locked.pk, old=old_status, new=new_status: notify_order_status(order_pk, old, new))
    return locked
