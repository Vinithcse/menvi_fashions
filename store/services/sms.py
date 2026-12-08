"""Fast2SMS DLT adapter used by order notifications and provider checks."""
import logging
import re

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
FAST2SMS_DLT_URL = 'https://www.fast2sms.com/dev/bulkV2'

_TEMPLATE_VARIABLES = {
    'otp': ('code',),
    'order_confirmed': ('order_id',),
    'shipped': ('order_id', 'courier', 'awb'),
    'out_for_delivery': ('order_id',),
    'delivered': ('order_id',),
}


def _normalize_indian_phone(phone):
    """Return a Fast2SMS-compatible 10-digit mobile, or an empty string."""
    value = str(phone or '').strip()
    match = re.fullmatch(r'(?:\+91[\s-]?)?([6-9][0-9]{9})', value)
    return match.group(1) if match else ''


def send_sms(phone, template_key, variables):
    """Send one approved DLT template; return True only when the API accepts it."""
    number = _normalize_indian_phone(phone)
    if not number:
        logger.warning('SMS skipped: invalid Indian mobile number')
        return False

    expected_variables = _TEMPLATE_VARIABLES.get(template_key)
    if expected_variables is None:
        logger.warning('SMS skipped: unknown template')
        return False

    try:
        values = [str(variables[name]) for name in expected_variables]
    except (KeyError, TypeError):
        logger.warning('SMS skipped: template variables are incomplete')
        return False
    if any(not value or '|' in value for value in values):
        logger.warning('SMS skipped: template variables are invalid')
        return False

    if getattr(settings, 'SMS_TEST_MODE', False):
        print(f'[SMS TEST MODE] SMS skipped: no message sent (template={template_key})')
        return False

    template_id = getattr(settings, 'SMS_TEMPLATE_IDS', {}).get(template_key, '')
    # Fast2SMS route=dlt takes the approved sender and template Message ID.
    # The Principal Entity is linked to those approvals in Fast2SMS DLT Manager.
    if not all((
        getattr(settings, 'SMS_PROVIDER', '') == 'fast2sms',
        getattr(settings, 'SMS_API_KEY', ''),
        getattr(settings, 'SMS_SENDER_ID', ''),
        getattr(settings, 'SMS_ENTITY_ID', ''),
        template_id,
    )):
        logger.info('SMS skipped: Fast2SMS or approved DLT settings are not configured')
        return False

    payload = {
        'route': 'dlt',
        'sender_id': settings.SMS_SENDER_ID,
        'message': template_id,
        'variables_values': '|'.join(values),
        'numbers': number,
    }
    try:
        response = requests.post(
            FAST2SMS_DLT_URL,
            json=payload,
            headers={
                'Authorization': settings.SMS_API_KEY,
                'Accept': 'application/json',
                'Content-Type': 'application/json',
            },
            timeout=settings.SMS_TIMEOUT,
        )
        if not response.ok:
            logger.warning('Fast2SMS request failed with HTTP status %s', response.status_code)
            return False
        result = response.json()
        if result.get('return') is True:
            return True
        logger.warning('Fast2SMS did not accept the SMS request')
        return False
    except (requests.RequestException, ValueError):
        logger.warning('Fast2SMS request failed; response details omitted')
        return False
