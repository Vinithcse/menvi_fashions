"""Order notifications and login WhatsApp OTP delivery adapters."""
import base64
import json
import logging
import os
import re
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail import send_mail
from store.models import Order
from store.services.sms import _normalize_indian_phone, send_sms

logger = logging.getLogger(__name__)

STATUS_COPY = {
    'payment_confirmed': 'Your payment has been confirmed.', 'processing': 'Your order is being prepared.',
    'packed': 'Your order has been packed.', 'shipped': 'Your order has shipped.',
    'out_for_delivery': 'Your order is out for delivery.', 'delivered': 'Your order was delivered.',
    'cancelled': 'Your order has been cancelled.', 'returned': 'Your order return has been recorded.',
    'refunded': 'Your order refund has been recorded.', 'payment_failed': 'Your payment did not complete.',
}


def _twilio_send(to, body, sender, *, content_sid='', content_variables=None):
    sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    if not (sid and token and sender):
        return False
    payload_fields = {'To': to, 'From': sender}
    if content_sid:
        payload_fields['ContentSid'] = content_sid
        payload_fields['ContentVariables'] = json.dumps(content_variables or {}, separators=(',', ':'))
    else:
        payload_fields['Body'] = body
    payload = urllib.parse.urlencode(payload_fields).encode()
    auth = base64.b64encode(f'{sid}:{token}'.encode()).decode()
    request = urllib.request.Request(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json', data=payload, headers={'Authorization': f'Basic {auth}'})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return 200 <= response.status < 300
    except Exception:
        logger.warning('Twilio notification provider call failed; response details omitted')
        return False


def send_whatsapp_otp(phone, code):
    """Send a login code using an approved WhatsApp authentication template."""
    number = _normalize_indian_phone(phone)
    code = str(code or '')
    if not number or not code.isascii() or not code.isdigit() or len(code) != 6:
        logger.warning('WhatsApp OTP skipped: invalid destination or code format')
        return False

    sender = getattr(settings, 'TWILIO_WHATSAPP_FROM', '').strip()
    if sender.lower().startswith('whatsapp:'):
        sender = sender.split(':', 1)[1].strip()
    content_sid = getattr(settings, 'TWILIO_WHATSAPP_OTP_CONTENT_SID', '').strip()
    if not (sender and content_sid and getattr(settings, 'TWILIO_ACCOUNT_SID', '') and getattr(settings, 'TWILIO_AUTH_TOKEN', '')):
        logger.info('WhatsApp OTP skipped: provider, sender, or approved template is not configured')
        return False
    if not re.fullmatch(r'\+[1-9][0-9]{7,14}', sender) or not re.fullmatch(r'HX[0-9a-fA-F]{32}', content_sid):
        logger.warning('WhatsApp OTP skipped: sender or approved template configuration is invalid')
        return False

    return _twilio_send(
        f'whatsapp:+91{number}', '', f'whatsapp:{sender}',
        content_sid=content_sid,
        content_variables={'1': code},
    )


def notify_order_status(order_id, old_status, new_status):
    order = Order.objects.filter(pk=order_id).first()
    if not order:
        return
    copy = STATUS_COPY.get(new_status, f'Your order status is now {new_status}.')
    if order.email:
        sent = send_mail(f'MENVI order {order.order_id} update', f'Hello {order.full_name},\n\n{copy}', settings.DEFAULT_FROM_EMAIL, [order.email], fail_silently=True)
        if not sent:
            logger.warning('Order status email skipped or failed for order %s', order.order_id)
    else:
        logger.info('Order status email skipped: no customer email for order %s', order.order_id)
    sms_template = {
        'payment_confirmed': ('order_confirmed', {'order_id': order.order_id}),
        'shipped': ('shipped', {
            'order_id': order.order_id,
            'courier': getattr(getattr(order, 'shipping_detail', None), 'courier_name', ''),
            'awb': getattr(getattr(order, 'shipping_detail', None), 'awb_number', ''),
        }),
        'out_for_delivery': ('out_for_delivery', {'order_id': order.order_id}),
        'delivered': ('delivered', {'order_id': order.order_id}),
    }.get(new_status)
    if sms_template:
        template_key, variables = sms_template
        if not send_sms(order.phone, template_key, variables):
            logger.warning('Order SMS was not sent for order %s', order.order_id)
    whatsapp_sender = os.environ.get('TWILIO_WHATSAPP_FROM', '')
    if whatsapp_sender and order.phone:
        number = order.phone if order.phone.startswith('+') else '+91' + order.phone.lstrip('0')
        if not _twilio_send(f'whatsapp:{number}', f'MENVI order {order.order_id}: {copy}', f'whatsapp:{whatsapp_sender}'):
            logger.warning('WhatsApp was not sent for order %s', order.order_id)
    else:
        logger.info('WhatsApp skipped: provider credentials or sender not configured for order %s', order.order_id)
