from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from store.models import AuditLog, BusinessSettings, CreditNote, Invoice, InventoryLog, Order, ReturnRequest
from store.services.audit import log_action
from store.services.inventory import restore_order_stock

RETURN_TRANSITIONS = {
    'requested': {'approved', 'rejected'},
    'approved': {'pickup_scheduled'},
    'pickup_scheduled': {'received'},
    'received': {'refund_initiated', 'exchanged'},
    'refund_initiated': {'refunded'},
    'rejected': set(), 'refunded': set(), 'exchanged': set(),
}


def request_return(*, order, customer, order_item, request_type, reason, photo=None, exchange_size='', exchange_color=''):
    if order.user_id != customer.pk:
        raise ValidationError('Only the customer who placed this order can request a return or exchange.')
    if order.order_status != 'delivered':
        raise ValidationError('Returns and exchanges are available after delivery.')
    delivered = order.status_history.filter(to_status='delivered').order_by('-created_at').first()
    delivered_at = delivered.created_at if delivered else order.updated_at
    days = BusinessSettings.objects.values_list('return_window_days', flat=True).first() or 7
    if timezone.now() > delivered_at + timedelta(days=days):
        raise ValidationError(f'The return window of {days} days has closed.')
    if not order.items.filter(pk=order_item.pk).exists():
        raise ValidationError('Choose an item from this order.')
    if request_type not in {'return', 'exchange'} or not 10 <= len((reason or '').strip()) <= 4000:
        raise ValidationError('Choose a valid request type and provide a reason of 10 to 4,000 characters.')
    if request_type == 'exchange' and not exchange_size:
        raise ValidationError('Choose the requested exchange size.')
    if request_type == 'exchange' and order_item.product_id:
        product = order_item.product
        exchange_color = exchange_color or order_item.color
        if exchange_size.upper() not in {'S', 'M', 'L', 'XL', 'XXL'} or exchange_color not in product.color_list:
            raise ValidationError('Choose a valid exchange size and colour for this product.')
    existing = ReturnRequest.objects.filter(order=order, order_item=order_item)
    if existing.exclude(status='rejected').exists():
        raise ValidationError('A return or exchange request has already been accepted for processing on this item.')
    return ReturnRequest.objects.create(order=order, order_item=order_item, customer=customer,
        request_type=request_type, reason=reason.strip(), evidence_photo=photo,
        exchange_size=exchange_size, exchange_color=exchange_color)


@transaction.atomic
def transition_return(return_request, *, target, user, note='', restock=False, ip=None, gateway_verified=False):
    rr = ReturnRequest.objects.select_for_update().select_related('order', 'order_item').get(pk=return_request.pk)
    if target not in RETURN_TRANSITIONS.get(rr.status, set()):
        raise ValidationError(f'Invalid return transition: {rr.status} → {target}.')
    if target == 'refunded' and not gateway_verified:
        raise ValidationError('A refund can be marked complete only after verified gateway confirmation.')
    if target == 'rejected' and len((note or '').strip()) < 5:
        raise ValidationError('Enter a reason of at least 5 characters when rejecting a request.')
    if target == 'refund_initiated' and (rr.order.payment_method != 'online' or rr.order.payment_status != 'paid' or not rr.order.payment_id):
        raise ValidationError('A Razorpay refund requires a captured online payment with a payment ID.')
    before = {'status': rr.status, 'restock': rr.restock, 'seller_note': rr.seller_note}
    rr.status = target
    refund_result = None
    if note:
        rr.seller_note = note.strip()[:4000]
    if target == 'received':
        rr.restock = bool(restock)
        if rr.restock and rr.order_item_id and rr.order_item.product_id:
            # Returned goods are added back one item at a time, separate from a
            # full-order cancellation restore.
            item = rr.order_item
            product = item.product.__class__.objects.select_for_update().get(pk=item.product_id)
            product.stock += item.quantity
            product.available = product.stock > 0
            product.save(update_fields=['stock', 'available', 'updated_at'])
            from store.models import ProductSizeStock
            variant = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color__iexact=item.color).first()
            if variant is None:
                variant = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color='').first()
            if variant:
                variant.stock += item.quantity
                variant.save(update_fields=['stock'])
            InventoryLog.objects.create(order=rr.order, product=product, size_stock=variant,
                quantity_delta=item.quantity, reason='return', note=f'Restocked return request #{rr.pk}.', changed_by=user)
    if target == 'exchanged':
        if not rr.order_item_id or not rr.order_item.product_id:
            raise ValidationError('The original item is no longer available for exchange processing.')
        from store.models import Product, ProductSizeStock
        product = Product.objects.select_for_update().get(pk=rr.order_item.product_id)
        variant = ProductSizeStock.objects.select_for_update().filter(product=product,
            size=rr.exchange_size, color__iexact=rr.exchange_color).first()
        if variant is None:
            variant = ProductSizeStock.objects.select_for_update().filter(product=product,
                size=rr.exchange_size, color='').first()
        if not variant or variant.stock < rr.order_item.quantity or product.stock < rr.order_item.quantity:
            raise ValidationError('The requested replacement size/colour is currently out of stock.')
        variant.stock -= rr.order_item.quantity
        variant.save(update_fields=['stock'])
        product.stock -= rr.order_item.quantity
        product.available = product.stock > 0
        product.save(update_fields=['stock', 'available', 'updated_at'])
        InventoryLog.objects.create(order=rr.order, product=product, size_stock=variant,
            quantity_delta=-rr.order_item.quantity, reason='sale',
            note=f'Replacement stock reserved for exchange request #{rr.pk} ({rr.exchange_size}/{rr.exchange_color}).', changed_by=user)
    if target == 'refund_initiated':
        from store.services.refunds import prepare_refund
        refund_result = prepare_refund(rr)
        rr.refresh_from_db(fields=['refund_amount', 'refund_attempts', 'gateway_refund_id'])
    if target == 'refunded':
        try:
            invoice = rr.order.invoice
        except Invoice.DoesNotExist:
            invoice = None
        if invoice:
            from store.services.invoices import generate_credit_note
            generate_credit_note(invoice, user, reason=note or rr.reason, return_request=rr, ip=ip)
    rr.save(update_fields=['status', 'seller_note', 'restock', 'updated_at'])
    if target == 'refund_initiated' and refund_result and refund_result.get('status') == 'processed':
        log_action(user, 'return_status_changed', rr, before=before,
            after={'status': rr.status, 'restock': rr.restock, 'seller_note': rr.seller_note,
                'refund_amount': str(rr.refund_amount) if rr.refund_amount is not None else None,
                'gateway_refund_id': rr.gateway_refund_id}, ip=ip)
        return transition_return(rr, target='refunded', user=user,
            note='Razorpay refund API confirmed processing.', ip=ip, gateway_verified=True)
    if target == 'refund_initiated' and refund_result and refund_result.get('status') == 'failed':
        rr.gateway_refund_id = ''
        rr.refund_amount = None
        rr.seller_note = 'Razorpay reported refund failure; owner/manager can retry after checking the gateway.'
        rr.save(update_fields=['gateway_refund_id', 'refund_amount', 'seller_note', 'updated_at'])
    if target == 'refunded':
        total_refunded = ReturnRequest.objects.filter(order=rr.order, status='refunded').exclude(refund_amount__isnull=True).aggregate(total=Sum('refund_amount'))['total'] or 0
        if total_refunded >= rr.order.total_amount:
            rr.order.payment_status = 'refunded'
            rr.order.order_status = 'refunded'
            rr.order.save(update_fields=['payment_status', 'order_status', 'updated_at'])
    log_action(user, 'return_status_changed', rr, before=before,
        after={'status': rr.status, 'restock': rr.restock, 'seller_note': rr.seller_note,
            'refund_amount': str(rr.refund_amount) if rr.refund_amount is not None else None,
            'gateway_refund_id': rr.gateway_refund_id}, ip=ip)
    return rr
