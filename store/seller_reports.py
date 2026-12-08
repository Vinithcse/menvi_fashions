import csv
from datetime import date, datetime, time, timedelta
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from itertools import islice
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import render
from django.utils import timezone

from store.models import (
    CreditNote, InventoryLog, Invoice, InvoiceItem, Order, OrderItem,
    ProductSizeStock, ReturnRequest,
)
from store.seller_security import seller_permission_required
from store.services.audit import log_action
from store.services.documents import render_pdf

INDIA = ZoneInfo('Asia/Kolkata')
REPORT_ROLES = {'Owner', 'Manager', 'Accounts'}
STOCK_ROLES = REPORT_ROLES | {'Order Processor', 'Inventory Staff'}
REPORTS = {
    'sales_daily': ('Daily sales', REPORT_ROLES),
    'sales_monthly': ('Monthly sales', REPORT_ROLES),
    'gst_invoices': ('GST invoices', REPORT_ROLES),
    'gst_rates': ('GST summary by rate', REPORT_ROLES),
    'products': ('Product-wise sales', REPORT_ROLES),
    'reconciliation': ('Payment reconciliation', REPORT_ROLES),
    'refunds': ('Refunds', REPORT_ROLES),
    'returns': ('Returns', REPORT_ROLES),
    'stock': ('Stock and inventory movements', STOCK_ROLES),
}
CONFIRMED_ORDER_STATUSES = (
    'payment_confirmed', 'processing', 'packed', 'shipped', 'out_for_delivery',
    'delivered', 'returned', 'refunded',
)


def _allowed(user, report):
    return bool(user.is_staff and user.groups.filter(name__in=REPORTS[report][1]).exists())


def _dates(request):
    today = timezone.now().astimezone(INDIA).date()
    try:
        end = date.fromisoformat(request.GET.get('end', '')) if request.GET.get('end') else today
        start = date.fromisoformat(request.GET.get('start', '')) if request.GET.get('start') else end - timedelta(days=29)
        if start > end or (end - start).days > 3660:
            raise ValueError
    except (TypeError, ValueError):
        start, end = today - timedelta(days=29), today
    return start, end


def _bounds(start, end):
    return (
        timezone.make_aware(datetime.combine(start, time.min), INDIA),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), INDIA),
    )


def _money(value):
    return value or Decimal('0.00')


def _sales_rows(start, end, monthly=False):
    begin, finish = _bounds(start, end)
    paid = Order.objects.filter(
        created_at__gte=begin, created_at__lt=finish,
        order_status__in=CONFIRMED_ORDER_STATUSES,
    ).exclude(payment_status='failed')
    trunc = TruncMonth('created_at', tzinfo=INDIA) if monthly else TruncDate('created_at', tzinfo=INDIA)
    groups = list(paid.annotate(period=trunc).values('period').annotate(
        orders=Count('pk'), gross=Sum('subtotal'), discounts=Sum('discount_amount'),
        shipping=Sum('shipping_fee'), order_total=Sum('total_amount'),
    ).order_by('period'))
    # Aggregate refunds separately to avoid multiplying order sums through a join.
    refund_qs = ReturnRequest.objects.filter(
        created_at__gte=begin, created_at__lt=finish, status='refunded',
    ).annotate(period=trunc).values('period').annotate(refunds=Sum('refund_amount'))
    refunds = {row['period']: _money(row['refunds']) for row in refund_qs}
    rows = []
    for row in groups:
        gross = _money(row['gross'])
        discounts = _money(row['discounts'])
        shipping = _money(row['shipping'])
        refunded = refunds.get(row['period'], Decimal('0.00'))
        rows.append({
            'period': row['period'].strftime('%Y-%m' if monthly else '%Y-%m-%d'),
            'orders': row['orders'], 'gross_sales': gross, 'discounts': discounts,
            'shipping': shipping, 'refunds': refunded,
            'net_sales': gross - discounts + shipping - refunded,
        })
    return rows


def _fy_month(value):
    value = value.astimezone(INDIA) if timezone.is_aware(value) else value.replace(tzinfo=INDIA)
    fy_start = value.year if value.month >= 4 else value.year - 1
    return f'{fy_start}-{(fy_start + 1) % 100:02d}', value.strftime('%Y-%m')


def _gst_invoice_rows(start, end):
    begin, finish = _bounds(start, end)
    invoices = Invoice.objects.filter(invoice_date__gte=begin, invoice_date__lt=finish).select_related('order').order_by('invoice_date', 'pk')
    for invoice in invoices.iterator(chunk_size=500):
        fy, month = _fy_month(invoice.invoice_date)
        yield {'financial_year': fy, 'month': month, 'document_type': 'Invoice',
            'document_number': invoice.invoice_number, 'invoice_reference': '', 'order_id': invoice.order.order_id,
            'taxable_value': invoice.taxable_value, 'cgst': invoice.cgst_amount,
            'sgst': invoice.sgst_amount, 'igst': invoice.igst_amount, 'document_total': invoice.grand_total}
    credits = CreditNote.objects.filter(issued_at__gte=begin, issued_at__lt=finish).select_related('invoice', 'invoice__order').order_by('issued_at', 'pk')
    for note in credits.iterator(chunk_size=500):
        fy, month = _fy_month(note.issued_at)
        yield {'financial_year': fy, 'month': month, 'document_type': 'Credit note',
            'document_number': note.credit_note_number, 'invoice_reference': note.invoice.invoice_number,
            'order_id': note.invoice.order.order_id, 'taxable_value': -note.taxable_value,
            'cgst': -note.cgst_amount, 'sgst': -note.sgst_amount, 'igst': -note.igst_amount,
            'document_total': -note.total_amount}


def _gst_rate_rows(start, end):
    begin, finish = _bounds(start, end)
    invoice_items = InvoiceItem.objects.filter(invoice__invoice_date__gte=begin, invoice__invoice_date__lt=finish).annotate(
        report_month=TruncMonth('invoice__invoice_date', tzinfo=INDIA)).values('report_month', 'gst_rate').annotate(
        taxable=Sum('taxable_value'), cgst=Sum('cgst_amount'), sgst=Sum('sgst_amount'), igst=Sum('igst_amount'),
    ).order_by('report_month', 'gst_rate')
    grouped = {}
    for row in invoice_items.iterator(chunk_size=500):
        fy, month = _fy_month(row['report_month'])
        key = (fy, month, str(row['gst_rate']))
        grouped[key] = {'financial_year': fy, 'month': month, 'gst_rate': row['gst_rate'],
            'taxable_value': _money(row['taxable']), 'cgst': _money(row['cgst']),
            'sgst': _money(row['sgst']), 'igst': _money(row['igst'])}
    # Invoice-level totals include shipping. Add shipping at its snapshotted tax rate.
    for invoice in Invoice.objects.filter(invoice_date__gte=begin, invoice_date__lt=finish).only('pk', 'invoice_date', 'order_snapshot').iterator(chunk_size=500):
        shipping = invoice.order_snapshot.get('shipping') or {}
        if not any(Decimal(str(shipping.get(field, '0.00'))) for field in ('taxable_value', 'cgst_amount', 'sgst_amount', 'igst_amount')):
            continue
        fy, month = _fy_month(invoice.invoice_date)
        rate = str(shipping.get('gst_rate', '0.00'))
        key = (fy, month, rate)
        group = grouped.setdefault(key, {'financial_year': fy, 'month': month, 'gst_rate': Decimal(rate), 'taxable_value': Decimal('0.00'), 'cgst': Decimal('0.00'), 'sgst': Decimal('0.00'), 'igst': Decimal('0.00')})
        for key in ('taxable_value', 'cgst', 'sgst', 'igst'):
            group[key] += Decimal(str(shipping.get(key, '0.00')))
    # Credit note tax is stored invoice-wise, not at rate level. Allocate at each
    # invoice's frozen item rates proportionally and put rounding residue in the last rate.
    invoice_rates = defaultdict(list)
    credits = CreditNote.objects.filter(issued_at__gte=begin, issued_at__lt=finish).only('invoice_id', 'issued_at', 'taxable_value', 'cgst_amount', 'sgst_amount', 'igst_amount')
    rate_query = InvoiceItem.objects.filter(invoice_id__in=credits.values_list('invoice_id', flat=True)).values('invoice_id', 'gst_rate').annotate(taxable=Sum('taxable_value')).order_by('invoice_id', 'gst_rate')
    for rate_row in rate_query.iterator(chunk_size=500):
        invoice_rates[rate_row['invoice_id']].append(rate_row)
    for note in credits.iterator(chunk_size=500):
        rate_rows = invoice_rates.get(note.invoice_id, [])
        if not rate_rows:
            continue
        base_total = sum((_money(row['taxable']) for row in rate_rows), Decimal('0.00'))
        remaining = {key: getattr(note, field) for key, field in [('taxable_value', 'taxable_value'), ('cgst', 'cgst_amount'), ('sgst', 'sgst_amount'), ('igst', 'igst_amount')]}
        for index, rate_row in enumerate(rate_rows):
            rate = rate_row['gst_rate']; fy, month = _fy_month(note.issued_at)
            key = (fy, month, str(rate))
            group = grouped.setdefault(key, {'financial_year': fy, 'month': month, 'gst_rate': rate, 'taxable_value': Decimal('0.00'), 'cgst': Decimal('0.00'), 'sgst': Decimal('0.00'), 'igst': Decimal('0.00')})
            weight = _money(rate_row['taxable']) / base_total if base_total else Decimal('0')
            for field in remaining:
                part = remaining[field] if index == len(rate_rows) - 1 else (getattr(note, {'taxable_value':'taxable_value','cgst':'cgst_amount','sgst':'sgst_amount','igst':'igst_amount'}[field]) * weight).quantize(Decimal('0.01'))
                remaining[field] -= part
                group[field] -= part
    return sorted(grouped.values(), key=lambda row: (row['financial_year'], row['month'], row['gst_rate']))


def _product_rows(start, end):
    begin, finish = _bounds(start, end)
    sold = OrderItem.objects.filter(order__created_at__gte=begin, order__created_at__lt=finish,
        order__order_status__in=CONFIRMED_ORDER_STATUSES).exclude(order__payment_status='failed')
    groups = sold.values('product_id', 'product_name', 'size', 'color').annotate(
        units=Sum('quantity'), revenue=Sum(F('price') * F('quantity')),
    ).order_by('product_name', 'size', 'color').iterator(chunk_size=500)
    returned = ReturnRequest.objects.filter(created_at__gte=begin, created_at__lt=finish,
        status__in=('received', 'refund_initiated', 'refunded', 'exchanged'), order_item__isnull=False).values(
        'order_item__product_id', 'order_item__product_name', 'order_item__size', 'order_item__color'
    ).annotate(returns=Sum('order_item__quantity'), refund=Sum('refund_amount'))
    return_index = {(r['order_item__product_id'], r['order_item__product_name'], r['order_item__size'], r['order_item__color']): r for r in returned}
    for row in groups:
        key = (row['product_id'], row['product_name'], row['size'], row['color'])
        back = return_index.get(key, {})
        revenue = _money(row['revenue']); refund = _money(back.get('refund'))
        yield {'product': row['product_name'], 'size': row['size'], 'colour': row['color'],
            'units_sold': row['units'], 'revenue': revenue, 'returned_units': back.get('returns', 0) or 0,
            'refunds': refund, 'net': revenue - refund}


def _reconciliation_rows(start, end):
    begin, finish = _bounds(start, end)
    qs = Order.objects.filter(created_at__gte=begin, created_at__lt=finish).order_by('created_at', 'pk')
    for order in qs.only('order_id', 'created_at', 'payment_status', 'order_status', 'payment_id', 'gateway_order_id', 'subtotal', 'discount_amount', 'shipping_fee', 'total_amount').iterator(chunk_size=500):
        flags = []
        if order.payment_status == 'paid' and order.order_status in ('placed', 'payment_failed'):
            flags.append('paid_not_confirmed')
        confirmed = order.payment_status == 'paid' and order.order_status in CONFIRMED_ORDER_STATUSES
        if confirmed and not order.payment_id:
            flags.append('confirmed_without_gateway_record')
        expected = order.subtotal - order.discount_amount + order.shipping_fee
        if order.total_amount != expected:
            flags.append('stored_order_total_mismatch')
        if flags:
            yield {'order_id': order.order_id, 'created': order.created_at.astimezone(INDIA).strftime('%Y-%m-%d %H:%M'),
                'payment_status': order.payment_status, 'order_status': order.order_status,
                'gateway_order_id': order.gateway_order_id, 'payment_id': order.payment_id,
                'expected_order_total': expected, 'stored_order_total': order.total_amount,
                'flags': ', '.join(flags), 'gateway_amount_check': 'Unavailable: no stored gateway amount'}


def _return_rows(start, end, report):
    begin, finish = _bounds(start, end)
    qs = ReturnRequest.objects.filter(created_at__gte=begin, created_at__lt=finish)
    if report == 'refunds':
        qs = qs.filter(status__in=('refund_initiated', 'refunded'))
    else:
        qs = qs.exclude(status='refunded')
    rows = qs.annotate(period=TruncDate('created_at', tzinfo=INDIA)).values('period', 'status', 'reason').annotate(
        requests=Count('pk'), amount=Sum('refund_amount')).order_by('period', 'status', 'reason')
    return ({'period': row['period'].isoformat(), 'status': row['status'], 'reason': row['reason'],
        'requests': row['requests'], 'refund_amount': _money(row['amount'])} for row in rows.iterator(chunk_size=500))


def _stock_rows(start, end):
    begin, finish = _bounds(start, end)
    variants = ProductSizeStock.objects.select_related('product').order_by('product__name', 'color', 'size').iterator(chunk_size=500)
    for variant in variants:
        yield {'section': 'Current stock', 'date': '', 'product': variant.product.name, 'size': variant.size,
            'colour': variant.color, 'sku': variant.sku, 'quantity': variant.stock,
            'low_stock': 'Yes' if variant.stock <= 5 else 'No', 'reason': ''}
    movements = InventoryLog.objects.filter(created_at__gte=begin, created_at__lt=finish).select_related('product', 'size_stock', 'changed_by').order_by('created_at', 'pk')
    for movement in movements.iterator(chunk_size=500):
        yield {'section': 'Movement', 'date': movement.created_at.astimezone(INDIA).strftime('%Y-%m-%d %H:%M'),
            'product': movement.product.name if movement.product_id else '',
            'size': movement.size_stock.size if movement.size_stock_id else '',
            'colour': movement.size_stock.color if movement.size_stock_id else '',
            'sku': movement.size_stock.sku if movement.size_stock_id else '',
            'quantity': movement.quantity_delta, 'low_stock': '', 'reason': movement.get_reason_display()}


REPORT_COLUMNS = {
    'sales_daily': ['period', 'orders', 'gross_sales', 'discounts', 'shipping', 'refunds', 'net_sales'],
    'sales_monthly': ['period', 'orders', 'gross_sales', 'discounts', 'shipping', 'refunds', 'net_sales'],
    'gst_invoices': ['financial_year', 'month', 'document_type', 'document_number', 'invoice_reference', 'order_id', 'taxable_value', 'cgst', 'sgst', 'igst', 'document_total'],
    'gst_rates': ['financial_year', 'month', 'gst_rate', 'taxable_value', 'cgst', 'sgst', 'igst'],
    'products': ['product', 'size', 'colour', 'units_sold', 'revenue', 'returned_units', 'refunds', 'net'],
    'reconciliation': ['order_id', 'created', 'payment_status', 'order_status', 'gateway_order_id', 'payment_id', 'expected_order_total', 'stored_order_total', 'flags', 'gateway_amount_check'],
    'refunds': ['period', 'status', 'reason', 'requests', 'refund_amount'],
    'returns': ['period', 'status', 'reason', 'requests', 'refund_amount'],
    'stock': ['section', 'date', 'product', 'size', 'colour', 'sku', 'quantity', 'low_stock', 'reason'],
}


def _rows(report, start, end):
    if report == 'sales_daily': return _sales_rows(start, end)
    if report == 'sales_monthly': return _sales_rows(start, end, monthly=True)
    if report == 'gst_invoices': return _gst_invoice_rows(start, end)
    if report == 'gst_rates': return _gst_rate_rows(start, end)
    if report == 'products': return _product_rows(start, end)
    if report == 'reconciliation': return _reconciliation_rows(start, end)
    if report in {'refunds', 'returns'}: return _return_rows(start, end, report)
    if report == 'stock': return _stock_rows(start, end)
    raise PermissionDenied


def _safe_csv(value):
    value = '' if value is None else str(value)
    return "'" + value if value.startswith(('=', '+', '-', '@')) else value


class _Echo:
    def write(self, value): return value


@seller_permission_required()
def seller_reports(request):
    report = request.GET.get('report', 'sales_daily')
    if report not in REPORTS:
        report = 'sales_daily'
    if not _allowed(request.user, report):
        # Stock-only roles may stay on this endpoint, but cannot switch to finance.
        if report != 'stock' or not _allowed(request.user, 'stock'):
            raise PermissionDenied
    start, end = _dates(request)
    export_format = request.GET.get('format', '').lower()
    title = REPORTS[report][0]
    columns = REPORT_COLUMNS[report]
    rows = _rows(report, start, end)
    if export_format in {'csv', 'xlsx', 'pdf'}:
        log_action(request.user, 'seller_report_exported', None,
            after={'report': report, 'filters': {'start': start.isoformat(), 'end': end.isoformat()}, 'format': export_format},
            ip=request.META.get('REMOTE_ADDR'))
        if export_format == 'csv':
            def generate():
                writer = csv.writer(_Echo())
                yield writer.writerow(columns)
                for row in rows:
                    yield writer.writerow([_safe_csv(row.get(column, '')) for column in columns])
            response = StreamingHttpResponse(generate(), content_type='text/csv; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="menvi-{report}-{start}-{end}.csv"'
            return response
        if export_format == 'xlsx':
            try:
                from openpyxl import Workbook
            except ImportError as exc:
                raise RuntimeError('Excel exports require openpyxl; install requirements.txt.') from exc
            workbook = Workbook(write_only=True)
            sheet = workbook.create_sheet(title[:31])
            sheet.append(columns)
            for row in rows:
                sheet.append([_safe_csv(row.get(column, '')) for column in columns])
            payload = BytesIO(); workbook.save(payload)
            response = HttpResponse(payload.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response['Content-Disposition'] = f'attachment; filename="menvi-{report}-{start}-{end}.xlsx"'
            return response
        payload = render_pdf('store/seller/report_pdf.html', {'title': title, 'columns': columns, 'rows': list(rows), 'start': start, 'end': end}, request=request)
        response = HttpResponse(payload, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="menvi-{report}-{start}-{end}.pdf"'
        return response
    display_rows = list(islice(rows, 5000))
    page = Paginator(display_rows, 50).get_page(request.GET.get('page'))
    return render(request, 'store/seller/reports.html', {
        'report': report, 'report_title': title, 'report_options': [(key, value[0]) for key, value in REPORTS.items() if _allowed(request.user, key)],
        'columns': columns, 'rows': page, 'start': start, 'end': end,
        'queryless': f'report={report}&start={start.isoformat()}&end={end.isoformat()}',
        'gateway_amount_note': report == 'reconciliation',
        'display_capped': len(display_rows) == 5000,
    })
