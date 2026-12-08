import json
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from store.models import Order, ReturnRequest


def _razorpay_api(method, path, payload=None):
    key_id = getattr(settings, 'RAZORPAY_KEY_ID', '')
    secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '')
    if not key_id or not secret:
        return None
    import base64
    idempotency_key = payload.pop('_idempotency_key', None) if payload else None
    body = json.dumps(payload).encode() if payload is not None else None
    auth = base64.b64encode(f'{key_id}:{secret}'.encode()).decode()
    headers = {'Authorization': f'Basic {auth}', 'Content-Type': 'application/json'}
    if idempotency_key:
        headers['X-Refund-Idempotency'] = idempotency_key
    req = urllib.request.Request(f'https://api.razorpay.com/v1/{path.lstrip("/")}', data=body,
        headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.loads(response.read().decode())
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
        raise ValidationError('Razorpay did not confirm the refund request. The refund remains pending for review.') from exc


@transaction.atomic
def prepare_refund(return_request):
    """Ask Razorpay for a refund when configured; never mark it refunded here."""
    rr = ReturnRequest.objects.select_for_update().select_related('order').get(pk=return_request.pk)
    order = Order.objects.select_for_update().get(pk=rr.order_id)
    if rr.gateway_refund_id:
        result = _razorpay_api('GET', f'refunds/{rr.gateway_refund_id}')
        return {'id': rr.gateway_refund_id, 'status': result.get('status') if result else None}
    if order.payment_method != 'online' or order.payment_status != 'paid' or not order.payment_id:
        rr.refund_amount = Decimal('0.00')
        rr.save(update_fields=['refund_amount'])
        return None
    previously_refunded = ReturnRequest.objects.filter(order=order, status__in=('refunded', 'refund_initiated')).exclude(pk=rr.pk).aggregate(total=Sum('refund_amount'))['total'] or Decimal('0.00')
    if rr.order_item_id:
        line_amount = rr.order_item.price * rr.order_item.quantity
        allocated_discount = (order.discount_amount * line_amount / order.subtotal) if order.subtotal else Decimal('0.00')
        request_amount = max(Decimal('0.00'), line_amount - allocated_discount)
    else:
        request_amount = order.total_amount
    amount = min(request_amount, order.total_amount - previously_refunded).quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValidationError('The order has no remaining paid balance to refund.')
    rr.refund_amount = amount
    if not getattr(settings, 'RAZORPAY_KEY_ID', '') or not getattr(settings, 'RAZORPAY_KEY_SECRET', ''):
        rr.save(update_fields=['refund_amount'])
        return None
    rr.refund_attempts += 1
    rr.save(update_fields=['refund_amount', 'refund_attempts'])
    result = _razorpay_api('POST', f'payments/{order.payment_id}/refund', {
        'amount': int(amount * 100),
        'notes': {'menvi_order_id': order.order_id, 'menvi_return_request_id': str(rr.pk)},
        '_idempotency_key': f'menvi-return-{rr.pk}-{rr.refund_attempts}',
    })
    if not result or not result.get('id'):
        # Raising rolls back refund_attempts in this transaction. A retry therefore
        # reuses the same Razorpay idempotency key if the first response was lost.
        raise ValidationError('Razorpay did not return a refund ID. The request remains pending; retry safely with the same idempotency key.')
    rr.gateway_refund_id = result['id']
    rr.save(update_fields=['gateway_refund_id'])
    return {'id': rr.gateway_refund_id, 'status': result.get('status')}


def verify_refund_status(refund_id):
    """Read a refund from Razorpay's API; only a processed API result is final."""
    result = _razorpay_api('GET', f'refunds/{refund_id}')
    return result.get('status') if result else None
