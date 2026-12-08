from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from store.models import BusinessSettings, CreditNote, Invoice, InvoiceItem, Order
from store.services.audit import log_action

CENT = Decimal('0.01')
INDIA = ZoneInfo('Asia/Kolkata')
INVOICE_STATUSES = {
    'payment_confirmed', 'processing', 'packed', 'shipped',
    'out_for_delivery', 'delivered', 'returned', 'refunded',
}


class InvoiceConfigurationError(ValidationError):
    """Raised when required business tax identity has not been configured."""


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def financial_year(value=None):
    local = timezone.localtime(value or timezone.now(), INDIA)
    start_year = local.year if local.month >= 4 else local.year - 1
    return f'{start_year}-{(start_year + 1) % 100:02d}'


def _business_settings_for_update():
    rows = list(BusinessSettings.objects.select_for_update().order_by('pk')[:2])
    if not rows:
        raise InvoiceConfigurationError(
            'Invoice settings are missing. An Owner must complete Business Settings first.'
        )
    if len(rows) != 1:
        raise InvoiceConfigurationError(
            'More than one Business Settings record exists. An Owner must keep one active record.'
        )
    return rows[0]


def _validate_business_settings(settings):
    required = {
        'legal name': settings.legal_name,
        'business address': settings.address,
        'GSTIN': settings.gstin,
        'PAN': settings.pan,
        'business state name': settings.state_name,
        'state code': settings.state_code,
        'default HSN code': settings.default_hsn_code,
        'invoice terms': settings.invoice_terms,
    }
    missing = [label for label, value in required.items() if not value or not str(value).strip()]
    if settings.default_gst_rate is None:
        missing.append('default GST rate')
    if missing:
        raise InvoiceConfigurationError(
            'Complete these fields in Business Settings before issuing invoices: '
            + ', '.join(missing)
            + '.'
        )
    if settings.default_gst_rate < 0 or settings.default_gst_rate > 100:
        raise InvoiceConfigurationError('Business Settings GST rate must be between 0 and 100 percent.')


def _amount_in_words_under_1000(number):
    units = [
        'Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
        'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
        'Seventeen', 'Eighteen', 'Nineteen',
    ]
    tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']
    words = []
    if number >= 100:
        words.extend((units[number // 100], 'Hundred'))
        number %= 100
    if number >= 20:
        words.append(tens[number // 10])
        number %= 10
    if number:
        words.append(units[number])
    return ' '.join(words)


def amount_in_words(value):
    amount = money(value)
    if amount < 0:
        return 'Minus ' + amount_in_words(-amount)
    rupees = int(amount)
    paise = int((amount - Decimal(rupees)) * 100)
    parts = []
    if rupees == 0:
        parts.append('Zero')
    else:
        first = rupees % 1000
        rupees //= 1000
        if first:
            parts.append(_amount_in_words_under_1000(first))
        labels = ('Thousand', 'Lakh', 'Crore', 'Arab', 'Kharab')
        index = 0
        while rupees and index < len(labels):
            group = rupees % 100
            rupees //= 100
            if group:
                parts.insert(0, f'{_amount_in_words_under_1000(group)} {labels[index]}')
            index += 1
        if rupees:
            raise ValueError('Amount is above the supported Indian number-word range.')
    phrase = ' '.join(parts) + ' Rupees'
    if paise:
        phrase += f' and {_amount_in_words_under_1000(paise)} Paise'
    return phrase + ' Only'


def _tax_components(gross, gst_rate, same_state):
    gross = money(gross)
    rate = Decimal(gst_rate)
    taxable = money(gross / (Decimal('1') + rate / Decimal('100')))
    tax = gross - taxable
    if same_state:
        cgst = money(tax / 2)
        sgst = tax - cgst
        return taxable, cgst, sgst, Decimal('0.00')
    return taxable, Decimal('0.00'), Decimal('0.00'), tax


def _json_money(value):
    return format(money(value), '.2f')


@transaction.atomic
def generate_invoice(order, user, *, ip=None, now=None):
    """Create one immutable invoice per paid order, with a locked FY counter."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    existing = Invoice.objects.filter(order=order).first()
    if existing:
        return existing
    if order.payment_status not in {'paid', 'refunded'} or order.order_status not in INVOICE_STATUSES:
        raise ValidationError('An invoice can only be issued after payment is confirmed.')

    settings = _business_settings_for_update()
    _validate_business_settings(settings)
    local_now = timezone.localtime(now or timezone.now(), INDIA)
    year = financial_year(local_now)
    if settings.financial_year != year:
        settings.financial_year = year
        settings.next_invoice_sequence = 1
    last_sequence = Invoice.objects.filter(financial_year=year).aggregate(value=Max('sequence_number'))['value'] or 0
    sequence = max(settings.next_invoice_sequence, last_sequence + 1)
    settings.next_invoice_sequence = sequence + 1
    settings.save(update_fields=['financial_year', 'next_invoice_sequence', 'updated_at'])

    items = list(order.items.select_related('product').order_by('pk'))
    if not items:
        raise ValidationError('This order has no items and cannot be invoiced.')
    raw_lines = [money(item.price * item.quantity) for item in items]
    goods_gross = sum(raw_lines, Decimal('0.00'))
    if goods_gross <= 0:
        raise ValidationError('Order item totals must be positive before invoicing.')
    discount = min(money(order.discount_amount), goods_gross)
    shipping_gross = money(order.shipping_fee)
    expected_total = money(goods_gross - discount + shipping_gross)
    if expected_total != money(order.total_amount):
        raise ValidationError(
            'The stored order total does not match its item, coupon, and shipping amounts. '
            'Review the order before issuing an invoice.'
        )

    same_state = order.state.strip().casefold() == settings.state_name.strip().casefold()
    rate = Decimal(settings.default_gst_rate)
    allocations = []
    discount_assigned = Decimal('0.00')
    for index, (item, gross) in enumerate(zip(items, raw_lines)):
        if index == len(items) - 1:
            line_discount = discount - discount_assigned
        else:
            line_discount = (discount * gross / goods_gross).quantize(CENT, rounding=ROUND_DOWN)
            line_discount = min(line_discount, gross)
            discount_assigned += line_discount
        net_gross = gross - line_discount
        taxable, cgst, sgst, igst = _tax_components(net_gross, rate, same_state)
        allocations.append((item, gross, line_discount, taxable, cgst, sgst, igst))

    shipping_taxable, shipping_cgst, shipping_sgst, shipping_igst = _tax_components(
        shipping_gross, rate, same_state
    )
    taxable_total = sum((row[3] for row in allocations), shipping_taxable)
    goods_taxable_total = sum((row[3] for row in allocations), Decimal('0.00'))
    cgst_total = sum((row[4] for row in allocations), shipping_cgst)
    sgst_total = sum((row[5] for row in allocations), shipping_sgst)
    igst_total = sum((row[6] for row in allocations), shipping_igst)

    invoice_number = f'{settings.invoice_prefix}/{year}/{sequence:06d}'
    seller_snapshot = {
        'legal_name': settings.legal_name,
        'address': settings.address,
        'gstin': settings.gstin,
        'pan': settings.pan,
        'state_name': settings.state_name,
        'state_code': settings.state_code,
        'invoice_terms': settings.invoice_terms,
    }
    customer_snapshot = {
        'name': order.full_name,
        'email': order.email,
        'phone': order.phone,
        'billing_address': order.address,
        'shipping_address': order.address,
        'landmark': order.landmark,
        'city': order.city,
        'state': order.state,
        'pincode': order.pincode,
    }
    line_snapshots = []
    for item, gross, line_discount, taxable, cgst, sgst, igst in allocations:
        line_snapshots.append({
            'product_name': item.product_name,
            'sku': item.sku,
            'size': item.size,
            'color': item.color,
            'hsn_code': settings.default_hsn_code,
            'quantity': item.quantity,
            'unit_price': _json_money(item.price),
            'gross_amount': _json_money(gross),
            'discount_amount': _json_money(line_discount),
            'taxable_value': _json_money(taxable),
            'gst_rate': _json_money(rate),
            'cgst_amount': _json_money(cgst),
            'sgst_amount': _json_money(sgst),
            'igst_amount': _json_money(igst),
        })
    order_snapshot = {
        'order_id': order.order_id,
        'order_date': timezone.localtime(order.created_at, INDIA).isoformat(),
        'coupon_code': order.coupon_code,
        'payment_method': order.get_payment_method_display(),
        'payment_status': order.get_payment_status_display(),
        'gateway_payment_id': order.payment_id,
        'tracking_url': order.tracking_url,
        'items': line_snapshots,
        'shipping': {
            'gross_amount': _json_money(shipping_gross),
            'taxable_value': _json_money(shipping_taxable),
            'gst_rate': _json_money(rate),
            'cgst_amount': _json_money(shipping_cgst),
            'sgst_amount': _json_money(shipping_sgst),
            'igst_amount': _json_money(shipping_igst),
            'tax_treatment': 'Shipping is treated as a taxable ancillary supply at the configured default GST rate; its stored customer charge is GST-inclusive.',
        },
        'coupon_discount': _json_money(discount),
        'goods_gross_amount': _json_money(goods_gross),
        'goods_taxable_value': _json_money(goods_taxable_total),
        'grand_total': _json_money(order.total_amount),
        'amount_in_words': amount_in_words(order.total_amount),
        'gst_pricing': 'Product and shipping prices are treated as GST-inclusive; coupon discount is allocated proportionally across goods before GST is derived.',
    }
    invoice = Invoice.objects.create(
        order=order,
        invoice_number=invoice_number,
        financial_year=year,
        sequence_number=sequence,
        invoice_date=local_now,
        seller_snapshot=seller_snapshot,
        customer_snapshot=customer_snapshot,
        order_snapshot=order_snapshot,
        place_of_supply=f'{order.state} ({settings.state_code})',
        taxable_value=taxable_total,
        cgst_amount=cgst_total,
        sgst_amount=sgst_total,
        igst_amount=igst_total,
        shipping_amount=shipping_gross,
        discount_amount=discount,
        grand_total=money(order.total_amount),
    )
    InvoiceItem.objects.bulk_create([
        InvoiceItem(
            invoice=invoice,
            product_name=item.product_name,
            sku=item.sku,
            hsn_code=settings.default_hsn_code,
            size=item.size,
            color=item.color,
            quantity=item.quantity,
            unit_price=money(item.price),
            discount_amount=line_discount,
            taxable_value=taxable,
            gst_rate=rate,
            cgst_amount=cgst,
            sgst_amount=sgst,
            igst_amount=igst,
        )
        for item, gross, line_discount, taxable, cgst, sgst, igst in allocations
    ])
    log_action(user, 'invoice_generated', invoice, after={
        'invoice_number': invoice.invoice_number,
        'order_id': order.order_id,
        'grand_total': _json_money(invoice.grand_total),
    }, ip=ip)
    return invoice


@transaction.atomic
def generate_credit_note(invoice, user, *, reason='', return_request=None, amount=None, ip=None, now=None):
    """Issue a frozen credit note in its own annual sequence."""
    invoice = Invoice.objects.select_for_update().select_related('order').get(pk=invoice.pk)
    if return_request and return_request.order_id != invoice.order_id:
        raise ValidationError('The return request does not belong to this invoice order.')
    if return_request and return_request.status not in {'received', 'refund_initiated', 'refunded'}:
        raise ValidationError('A credit note can only be issued after the returned item is received for refund.')
    if not return_request and invoice.order.payment_status != 'refunded' and invoice.order.order_status != 'refunded':
        raise ValidationError('A credit note requires a completed refund or an eligible return request.')
    if return_request:
        existing = CreditNote.objects.filter(return_request=return_request).first()
        if existing:
            return existing

    if amount is None and return_request and return_request.refund_amount is not None:
        amount = return_request.refund_amount
    credit_total = money(amount if amount is not None else invoice.grand_total)
    already_credited = sum(
        CreditNote.objects.filter(invoice=invoice).values_list('total_amount', flat=True),
        Decimal('0.00'),
    )
    if credit_total <= 0 or money(already_credited + credit_total) > invoice.grand_total:
        raise ValidationError('The credit note amount must be positive and cannot exceed the remaining invoice balance.')

    settings = _business_settings_for_update()
    local_now = timezone.localtime(now or timezone.now(), INDIA)
    year = financial_year(local_now)
    if settings.credit_note_financial_year != year:
        settings.credit_note_financial_year = year
        settings.next_credit_note_sequence = 1
    last_sequence = CreditNote.objects.filter(financial_year=year).aggregate(value=Max('sequence_number'))['value'] or 0
    sequence = max(settings.next_credit_note_sequence, last_sequence + 1)
    settings.next_credit_note_sequence = sequence + 1
    settings.save(update_fields=['credit_note_financial_year', 'next_credit_note_sequence', 'updated_at'])

    ratio = credit_total / invoice.grand_total
    taxable = money(invoice.taxable_value * ratio)
    cgst = money(invoice.cgst_amount * ratio)
    sgst = money(invoice.sgst_amount * ratio)
    igst = money(invoice.igst_amount * ratio)
    residual = credit_total - taxable - cgst - sgst - igst
    if invoice.igst_amount:
        igst += residual
    else:
        sgst += residual
    note_number = f'{settings.invoice_prefix}/CN/{year}/{sequence:06d}'
    snapshot = {
        'invoice_number': invoice.invoice_number,
        'order_id': invoice.order.order_id,
        'seller': invoice.seller_snapshot,
        'customer': invoice.customer_snapshot,
        'original_invoice_snapshot': invoice.order_snapshot,
        'reason': reason,
        'issued_at': local_now.isoformat(),
        'financial_year': year,
        'sequence_number': sequence,
        'taxable_value': _json_money(taxable),
        'cgst_amount': _json_money(cgst),
        'sgst_amount': _json_money(sgst),
        'igst_amount': _json_money(igst),
        'total_amount': _json_money(credit_total),
        'amount_in_words': amount_in_words(credit_total),
    }
    note = CreditNote.objects.create(
        invoice=invoice,
        return_request=return_request,
        credit_note_number=note_number,
        financial_year=year,
        sequence_number=sequence,
        issued_at=local_now,
        reason=reason,
        taxable_value=taxable,
        cgst_amount=cgst,
        sgst_amount=sgst,
        igst_amount=igst,
        total_amount=credit_total,
        snapshot=snapshot,
    )
    log_action(user, 'credit_note_generated', note, after={
        'credit_note_number': note.credit_note_number,
        'invoice_number': invoice.invoice_number,
        'total_amount': _json_money(note.total_amount),
    }, ip=ip)
    return note
