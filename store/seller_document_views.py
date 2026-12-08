from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import EmailMessage
from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponse
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from store.models import BusinessSettings, Invoice, Order, OrderStatusHistory, ShippingDetail
from store.seller_security import seller_permission_required
from store.services.audit import log_action
from store.services.documents import code128_svg_data_uri, render_pdf, safe_filename_part, tracking_qr_data_uri
from store.services.invoices import (
    InvoiceConfigurationError,
    amount_in_words,
    generate_credit_note,
    generate_invoice,
)
from store.seller_invoice_forms import BusinessSettingsForm

PRINTABLE_ORDER_STATES = {
    'payment_confirmed', 'processing', 'packed', 'shipped',
    'out_for_delivery', 'delivered', 'returned', 'refunded',
}
DISPATCH_STATUSES = {'processing', 'packed', 'shipped', 'out_for_delivery', 'delivered'}
MAX_PRINT_BATCH = 100


def _ip(request):
    return request.META.get('REMOTE_ADDR')


def _dispatch_eligible(order):
    payment_ok = order.payment_status in {'paid', 'refunded'} or (
        order.payment_method == 'cod' and order.order_status in DISPATCH_STATUSES
    )
    return payment_ok and order.order_status in PRINTABLE_ORDER_STATES


@seller_permission_required('store.change_businesssettings', owner_only=True)
def seller_business_settings(request):
    business = BusinessSettings.objects.order_by('pk').first()
    if business is None:
        business = BusinessSettings()
    if request.method == 'POST':
        before = model_to_dict(business) if business.pk else {}
        form = BusinessSettingsForm(request.POST, instance=business)
        if form.is_valid():
            business = form.save()
            log_action(request.user, 'business_settings_updated', business, before=before, after=model_to_dict(business), ip=_ip(request))
            messages.success(request, 'Business invoice settings saved.')
            return redirect('seller_business_settings')
    else:
        form = BusinessSettingsForm(instance=business)
    return render(request, 'store/seller/business_settings.html', {'form': form})


def _invoice_context(invoice):
    return {
        'invoice': invoice,
        'amount_words': invoice.order_snapshot.get('amount_in_words') or amount_in_words(invoice.grand_total),
        'tracking_qr': tracking_qr_data_uri(invoice.order_snapshot.get('tracking_url', '')),
    }


def _pdf_response(pdf_bytes, filename):
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@seller_permission_required('store.add_invoice')
@require_POST
def seller_invoice_generate(request, order_number):
    order = get_object_or_404(Order, order_id=order_number)
    try:
        invoice = generate_invoice(order, request.user, ip=_ip(request))
    except (ValidationError, InvoiceConfigurationError) as exc:
        message = '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
        messages.error(request, message)
        return redirect('seller_order_detail', order_number=order.order_id)
    messages.success(request, f'Invoice {invoice.invoice_number} is ready.')
    return redirect('seller_invoice_print', invoice_id=invoice.pk)


@seller_permission_required('store.view_invoice')
def seller_invoice_print(request, invoice_id):
    invoice = get_object_or_404(Invoice.objects.select_related('order'), pk=invoice_id)
    return render(request, 'store/print/invoice.html', {
        'documents': [_invoice_context(invoice)],
        'bulk': False,
    })


@seller_permission_required('store.view_invoice')
def seller_invoice_pdf(request, invoice_id):
    invoice = get_object_or_404(Invoice.objects.select_related('order'), pk=invoice_id)
    pdf = render_pdf('store/print/invoice.html', {
        'documents': [_invoice_context(invoice)],
        'bulk': False,
    }, request=request)
    return _pdf_response(pdf, f'{safe_filename_part(invoice.invoice_number)}.pdf')


@seller_permission_required('store.change_invoice')
@require_POST
def seller_invoice_email(request, invoice_id):
    invoice = get_object_or_404(Invoice.objects.select_related('order'), pk=invoice_id)
    recipient = invoice.customer_snapshot.get('email', '')
    if not recipient:
        messages.error(request, 'This order has no customer email address on its invoice snapshot.')
        return redirect('seller_order_detail', order_number=invoice.order.order_id)
    try:
        pdf = render_pdf('store/print/invoice.html', {
            'documents': [_invoice_context(invoice)],
            'bulk': False,
        }, request=request)
        email = EmailMessage(
            subject=f'Your MENVI FASHIONS invoice {invoice.invoice_number}',
            body=f'Please find the invoice for order {invoice.order.order_id} attached.',
            to=[recipient],
        )
        email.attach(f'{safe_filename_part(invoice.invoice_number)}.pdf', pdf, 'application/pdf')
        sent = email.send(fail_silently=False)
    except Exception:
        messages.error(request, 'Invoice email could not be sent. Check the PDF renderer and email delivery configuration.')
        return redirect('seller_order_detail', order_number=invoice.order.order_id)
    if sent:
        log_action(request.user, 'invoice_emailed', invoice, after={'recipient': recipient}, ip=_ip(request))
        messages.success(request, f'Invoice emailed to {recipient}.')
    else:
        messages.error(request, 'The email service did not accept the invoice message.')
    return redirect('seller_order_detail', order_number=invoice.order.order_id)


@seller_permission_required('store.add_creditnote')
@require_POST
def seller_credit_note_generate(request, invoice_id):
    invoice = get_object_or_404(Invoice.objects.select_related('order'), pk=invoice_id)
    reason = request.POST.get('reason', '').strip()
    return_request = None
    return_id = request.POST.get('return_request_id')
    if return_id:
        return_request = get_object_or_404(invoice.order.return_requests, pk=return_id)
    try:
        note = generate_credit_note(
            invoice, request.user, reason=reason, return_request=return_request, ip=_ip(request)
        )
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('seller_order_detail', order_number=invoice.order.order_id)
    messages.success(request, f'Credit note {note.credit_note_number} has been issued.')
    return redirect('seller_credit_note_print', credit_note_id=note.pk)


@seller_permission_required('store.view_creditnote')
def seller_credit_note_print(request, credit_note_id):
    from store.models import CreditNote
    note = get_object_or_404(CreditNote.objects.select_related('invoice__order'), pk=credit_note_id)
    return render(request, 'store/print/credit_note.html', {'note': note})


@seller_permission_required('store.view_creditnote')
def seller_credit_note_pdf(request, credit_note_id):
    from store.models import CreditNote
    note = get_object_or_404(CreditNote.objects.select_related('invoice__order'), pk=credit_note_id)
    pdf = render_pdf('store/print/credit_note.html', {'note': note}, request=request)
    return _pdf_response(pdf, f'{safe_filename_part(note.credit_note_number)}.pdf')


def _order_documents(request, order_number, kind, as_pdf=False):
    order = get_object_or_404(Order.objects.select_related('shipping_detail'), order_id=order_number)
    if kind in {'packing', 'label'} and not request.user.has_perm('store.change_order'):
        raise PermissionDenied
    if kind == 'invoice':
        invoice = get_object_or_404(Invoice.objects.select_related('order'), order=order)
        context = {'documents': [_invoice_context(invoice)], 'bulk': False}
        template = 'store/print/invoice.html'
        filename = f'{safe_filename_part(invoice.invoice_number)}.pdf'
    elif kind == 'packing':
        if not _dispatch_eligible(order):
            raise Http404
        context = {'documents': [order], 'bulk': False}
        template = 'store/print/packing_slip.html'
        filename = f'{safe_filename_part(order.order_id)}-packing-slip.pdf'
    else:
        if not _dispatch_eligible(order):
            raise Http404
        business = BusinessSettings.objects.order_by('pk').first()
        if not business or not business.legal_name or not business.address:
            raise ValidationError('Complete legal name and business address in Business Settings before printing labels.')
        shipping = getattr(order, 'shipping_detail', None)
        code = shipping.awb_number if shipping and shipping.awb_number else order.order_id
        document = {
            'order': order,
            'business': business,
            'shipping': shipping,
            'barcode': code128_svg_data_uri(code),
            'barcode_value': code,
        }
        context = {'documents': [document], 'bulk': False}
        template = 'store/print/shipping_label.html'
        filename = f'{safe_filename_part(order.order_id)}-shipping-label.pdf'
    if as_pdf:
        return _pdf_response(render_pdf(template, context, request=request), filename)
    return render(request, template, context)


@seller_permission_required('store.view_invoice')
def seller_packing_slip(request, order_number):
    return _order_documents(request, order_number, 'packing')


@seller_permission_required('store.view_invoice')
def seller_packing_slip_pdf(request, order_number):
    return _order_documents(request, order_number, 'packing', as_pdf=True)


@seller_permission_required('store.view_invoice')
def seller_shipping_label(request, order_number):
    try:
        return _order_documents(request, order_number, 'label')
    except (ValidationError, RuntimeError) as exc:
        messages.error(request, '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        return redirect('seller_order_detail', order_number=order_number)


@seller_permission_required('store.view_invoice')
def seller_shipping_label_pdf(request, order_number):
    try:
        return _order_documents(request, order_number, 'label', as_pdf=True)
    except (ValidationError, RuntimeError) as exc:
        messages.error(request, '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        return redirect('seller_order_detail', order_number=order_number)


def handle_bulk_document_print(request, action, submitted_ids):
    """Return a combined print PDF with a visible skipped-order report page."""
    submitted_ids = list(dict.fromkeys(str(item) for item in submitted_ids))
    if action == 'print_invoices':
        if not request.user.has_perm('store.view_invoice'):
            raise PermissionDenied
        kind = 'invoice'
    elif action in {'print_packing_slips', 'print_shipping_labels'}:
        if not request.user.has_perm('store.change_order'):
            raise PermissionDenied
        kind = 'packing' if action == 'print_packing_slips' else 'label'
    else:
        raise PermissionDenied
    valid_ids = [item for item in submitted_ids if item.isdecimal()]
    invalid_ids = [item for item in submitted_ids if not item.isdecimal()]
    overflow = valid_ids[MAX_PRINT_BATCH:]
    ids = valid_ids[:MAX_PRINT_BATCH]
    qs = Order.objects.filter(pk__in=ids).select_related('shipping_detail').prefetch_related('items').order_by('-created_at')
    documents = []
    skipped = [{'order_id': f'Invalid selection {item}', 'reason': 'Order identifier is invalid.'} for item in invalid_ids]
    overflow_orders = {str(row['pk']): row['order_id'] for row in Order.objects.filter(pk__in=overflow).values('pk', 'order_id')}
    skipped.extend({'order_id': overflow_orders.get(item, f'Order {item}'), 'reason': 'Batch limit is 100 orders.'} for item in overflow)
    found_ids = {str(order.pk) for order in qs}
    skipped.extend({'order_id': f'Order {item}', 'reason': 'Order no longer exists.'} for item in ids if item not in found_ids)
    for order in qs:
        if kind == 'invoice':
            eligible = order.payment_status in {'paid', 'refunded'} and order.order_status in PRINTABLE_ORDER_STATES
            reason = 'Payment is not confirmed.'
        else:
            eligible = _dispatch_eligible(order)
            reason = 'Order is not ready for dispatch.'
        if not eligible:
            skipped.append({'order_id': order.order_id, 'reason': reason})
            continue
        try:
            if kind == 'invoice':
                invoice = Invoice.objects.filter(order=order).first()
                if not invoice:
                    if not request.user.has_perm('store.add_invoice'):
                        skipped.append({'order_id': order.order_id, 'reason': 'Invoice has not been generated.'})
                        continue
                    invoice = generate_invoice(order, request.user, ip=_ip(request))
                documents.append(_invoice_context(invoice))
            elif kind == 'packing':
                documents.append(order)
            else:
                business = BusinessSettings.objects.order_by('pk').first()
                if not business or not business.legal_name or not business.address:
                    skipped.append({'order_id': order.order_id, 'reason': 'Business name/address is missing from Business Settings.'})
                    continue
                shipping = getattr(order, 'shipping_detail', None)
                code = shipping.awb_number if shipping and shipping.awb_number else order.order_id
                documents.append({
                    'order': order,
                    'business': business,
                    'shipping': shipping,
                    'barcode': code128_svg_data_uri(code),
                    'barcode_value': code,
                })
        except ValidationError as exc:
            skipped.append({'order_id': order.order_id, 'reason': '; '.join(exc.messages)})
        except RuntimeError as exc:
            skipped.append({'order_id': order.order_id, 'reason': str(exc)})
    template = {
        'invoice': 'store/print/invoice.html',
        'packing': 'store/print/packing_slip.html',
        'label': 'store/print/shipping_label.html',
    }[kind]
    context = {'documents': documents, 'bulk': True, 'skipped': skipped}
    pdf = render_pdf(template, context, request=request)
    log_action(request.user, f'{action}_bulk_printed', None, after={
        'included_order_ids': [doc['invoice'].order.order_id if kind == 'invoice' else (doc.order_id if kind == 'packing' else doc['order'].order_id) for doc in documents],
        'skipped': skipped,
    }, ip=_ip(request))
    response = _pdf_response(pdf, f'menvi-{kind}-batch-{timezone.localdate():%Y%m%d}.pdf')
    response['X-Print-Included-Count'] = str(len(documents))
    response['X-Print-Skipped-Count'] = str(len(skipped))
    return response


@seller_permission_required('store.change_order')
def seller_dispatch_sheet(request):
    selected = request.GET.get('date', '')
    try:
        dispatch_date = date.fromisoformat(selected) if selected else timezone.localdate()
    except ValueError:
        dispatch_date = timezone.localdate()
    packed_on_date = OrderStatusHistory.objects.filter(
        order_id=OuterRef('pk'), to_status='packed', created_at__date=dispatch_date
    )
    orders = Order.objects.filter(order_status='packed').annotate(
        packed_on_selected_date=Exists(packed_on_date)
    ).filter(
        Q(packed_on_selected_date=True)
        | Q(status_history__isnull=True, created_at__date=dispatch_date)
    ).filter(Q(payment_status='paid') | Q(payment_method='cod')).select_related(
        'shipping_detail'
    ).prefetch_related('items').distinct().order_by('created_at')
    context = {'orders': orders, 'dispatch_date': dispatch_date}
    if request.GET.get('format') == 'pdf':
        pdf = render_pdf('store/print/dispatch_sheet.html', context, request=request)
        return _pdf_response(pdf, f'menvi-dispatch-{dispatch_date.isoformat()}.pdf')
    return render(request, 'store/print/dispatch_sheet.html', context)


def customer_invoice_pdf(request, order_id):
    """Customer access is restricted to the authenticated order owner."""
    if not request.user.is_authenticated:
        raise Http404
    order = get_object_or_404(Order, order_id=order_id, user=request.user)
    if order.payment_status not in {'paid', 'refunded'} or order.order_status not in PRINTABLE_ORDER_STATES:
        raise Http404
    invoice = get_object_or_404(Invoice.objects.select_related('order'), order=order)
    pdf = render_pdf('store/print/invoice.html', {
        'documents': [_invoice_context(invoice)],
        'bulk': False,
    }, request=request)
    return _pdf_response(pdf, f'{safe_filename_part(invoice.invoice_number)}.pdf')
