import csv
from urllib.parse import urlencode
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum, Subquery, OuterRef, DateTimeField
from django.db.models.functions import Coalesce, TruncDate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from store.models import (AuditLog, BusinessSettings, Category, InternalOrderNote, InventoryLog,
                          Invoice, Order, OrderItem, OrderStatusHistory, Product, ProductSizeStock, ReturnRequest, ShippingDetail)
from store.seller_order_forms import InternalOrderNoteForm, ShippingDetailForm, OrderStatusForm
from store.seller_security import seller_permission_required
from store.services.audit import log_action
from store.services.status import ALLOWED_TRANSITIONS, change_status

REVENUE_STATUSES = ('payment_confirmed', 'processing', 'packed', 'shipped', 'out_for_delivery', 'delivered')
STATUS_KEYS = [status for status, _ in Order.ORDER_STATUS_CHOICES]


def _date_range(request):
    today = timezone.localdate()
    period = request.GET.get('range', 'today')
    if period == 'yesterday':
        return today - timedelta(days=1), today - timedelta(days=1), period
    if period == '7d':
        return today - timedelta(days=6), today, period
    if period == 'month':
        return today.replace(day=1), today, period
    if period == 'custom':
        try:
            start = datetime.strptime(request.GET.get('start', ''), '%Y-%m-%d').date()
            end = datetime.strptime(request.GET.get('end', ''), '%Y-%m-%d').date()
            if start <= end and (end - start).days <= 366:
                return start, end, period
        except (ValueError, TypeError):
            pass
    return today, today, 'today'


def _date_filter(qs, start, end):
    return qs.filter(created_at__date__gte=start, created_at__date__lte=end)


@seller_permission_required('store.view_order')
def seller_dashboard(request):
    start, end, selected_range = _date_range(request)
    orders = _date_filter(Order.objects.all(), start, end)
    confirmed = orders.filter(order_status__in=REVENUE_STATUSES).exclude(payment_status__in=('failed', 'refunded'))
    today_orders = _date_filter(Order.objects.all(), timezone.localdate(), timezone.localdate())
    trend_days = 30 if request.GET.get('trend') == '30' else 7
    trend_start = timezone.localdate() - timedelta(days=trend_days - 1)
    trend_qs = Order.objects.filter(created_at__date__gte=trend_start, order_status__in=REVENUE_STATUSES).exclude(payment_status__in=('failed', 'refunded'))
    sales_trend = list(trend_qs.annotate(day=TruncDate('created_at')).values('day').annotate(revenue=Sum('total_amount'), orders=Count('id')).order_by('day'))
    peak_revenue = max((row['revenue'] or Decimal('0') for row in sales_trend), default=Decimal('0'))
    for row in sales_trend:
        row['bar_percent'] = int((row['revenue'] or Decimal('0')) * 100 / peak_revenue) if peak_revenue else 0
    by_status = list(orders.values('order_status').annotate(count=Count('id')).order_by('order_status'))
    top_products = list(OrderItem.objects.filter(order__in=confirmed).values('product_name').annotate(units=Sum('quantity')).order_by('-units')[:8])
    category_sales = list(OrderItem.objects.filter(order__in=confirmed).values('product__category__name').annotate(revenue=Sum(F('price') * F('quantity'))).order_by('-revenue')[:8])
    threshold = BusinessSettings.objects.values_list('status_stuck_hours', flat=True).first() or 24
    last_event = OrderStatusHistory.objects.filter(order_id=OuterRef('pk')).order_by('-created_at').values('created_at')[:1]
    stuck_cutoff = timezone.now() - timedelta(hours=threshold)
    stuck_orders = Order.objects.annotate(last_status_at=Coalesce(Subquery(last_event, output_field=DateTimeField()), F('created_at'))).filter(order_status__in=('payment_confirmed','processing','packed','shipped','out_for_delivery'), last_status_at__lt=stuck_cutoff).select_related('user')[:8]
    context = {
        'selected_range': selected_range, 'start': start, 'end': end,
        'today_order_count': today_orders.count(),
        'today_revenue': today_orders.filter(order_status__in=REVENUE_STATUSES).exclude(payment_status__in=('failed','refunded')).aggregate(v=Sum('total_amount'))['v'] or Decimal('0.00'),
        'pending_count': orders.filter(order_status='placed').count(),
        'to_pack_count': orders.filter(order_status='processing').count(),
        'to_ship_count': orders.filter(order_status='packed').count(),
        'out_delivery_count': orders.filter(order_status='out_for_delivery').count(),
        'returns_requested': ReturnRequest.objects.filter(status='requested').count(),
        'low_stock_count': Product.objects.filter(stock__gt=0, stock__lte=5).count(),
        'failed_payments': orders.filter(payment_status='failed').count(),
        'sales_trend': sales_trend, 'trend_days': trend_days, 'by_status': by_status,
        'top_products': top_products, 'category_sales': category_sales,
        'stuck_orders': stuck_orders,
        'low_stock_products': Product.objects.filter(stock__gt=0, stock__lte=5).order_by('stock')[:8],
        'pending_returns': ReturnRequest.objects.filter(status='requested').select_related('order')[:8],
    }
    return render(request, 'store/seller/dashboard.html', context)


def _order_queryset():
    return Order.objects.select_related('user', 'shipping_detail').prefetch_related('items__product', 'status_history')


@seller_permission_required('store.view_order')
def seller_order_list(request):
    qs = _order_queryset()
    start, end, period = _date_range(request)
    if request.GET.get('range'):
        qs = _date_filter(qs, start, end)
    params = {
        'order_status': request.GET.get('status'), 'payment_method': request.GET.get('payment_method'),
        'state__icontains': request.GET.get('state'), 'city__icontains': request.GET.get('district'),
        'pincode__icontains': request.GET.get('pin'), 'items__product_id': request.GET.get('product'),
        'order_id__icontains': request.GET.get('order_id'), 'full_name__icontains': request.GET.get('name'),
        'phone__icontains': request.GET.get('mobile'), 'email__icontains': request.GET.get('email'),
    }
    for field, value in params.items():
        if value:
            if field == 'items__product_id':
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            qs = qs.filter(**{field: value})
    search = request.GET.get('q', '').strip()
    if search:
        qs = qs.filter(Q(order_id__icontains=search) | Q(full_name__icontains=search) | Q(phone__icontains=search) | Q(email__icontains=search) | Q(tracking_number__icontains=search) | Q(shipping_detail__awb_number__icontains=search))
    status = request.GET.get('status')
    tabs = list(Order.objects.values('order_status').annotate(count=Count('id')))
    counts = {row['order_status']: row['count'] for row in tabs}
    sort = request.GET.get('sort', 'newest')
    qs = qs.order_by('created_at' if sort == 'oldest' else ('total_amount' if sort == 'amount' else '-created_at'), 'pk')
    page_size = request.GET.get('per_page', '25')
    page_size = int(page_size) if page_size in {'25','50','100'} else 25
    page = Paginator(qs.distinct(), page_size).get_page(request.GET.get('page'))
    try:
        selected_product_id = int(request.GET.get('product', ''))
    except (TypeError, ValueError):
        selected_product_id = None
    query_params = request.GET.copy(); query_params.pop('page', None)
    return render(request, 'store/seller/orders.html', {'orders': page, 'tabs': Order.ORDER_STATUS_CHOICES, 'counts': counts, 'total_orders_count': sum(counts.values()), 'active_status': status, 'sort': sort, 'page_size': page_size, 'filter_range': period, 'products': Product.objects.only('id','name'), 'selected_product_id': selected_product_id, 'pagination_query': urlencode(query_params, doseq=True)})


@seller_permission_required('store.view_order')
def seller_order_detail(request, order_number):
    order = get_object_or_404(_order_queryset(), order_id=order_number)
    shipping = getattr(order, 'shipping_detail', None) or ShippingDetail(order=order)
    shipping_form = ShippingDetailForm(instance=shipping)
    note_form = InternalOrderNoteForm()
    allowed_next = [(key, label) for key, label in Order.ORDER_STATUS_CHOICES
                    if key in ALLOWED_TRANSITIONS.get(order.order_status, set())
                    and not (key == 'payment_failed' and order.payment_status != 'failed')
                    and not (key == 'refunded' and order.payment_status != 'refunded')]
    can_change = request.user.has_perm('store.change_order')
    if request.method == 'POST':
        if not can_change:
            raise PermissionDenied
        action = request.POST.get('action')
        try:
            with transaction.atomic():
                if action == 'shipping':
                    shipping_form = ShippingDetailForm(request.POST, instance=shipping)
                    if not shipping_form.is_valid():
                        raise ValidationError(shipping_form.errors)
                    shipping_form.save()
                    log_action(request.user, 'shipping_details_updated', order, after={'awb': shipping.awb_number}, ip=request.META.get('REMOTE_ADDR'))
                    messages.success(request, 'Shipping details saved.')
                elif action == 'status':
                    status_form = OrderStatusForm(request.POST, choices=allowed_next)
                    if not status_form.is_valid():
                        raise ValidationError(status_form.errors)
                    change_status(order, status_form.cleaned_data['new_status'], request.user, status_form.cleaned_data['note'])
                    messages.success(request, 'Order status updated.')
                elif action == 'note':
                    note_form = InternalOrderNoteForm(request.POST)
                    if not note_form.is_valid():
                        raise ValidationError(note_form.errors)
                    note = note_form.save(commit=False); note.order = order; note.author = request.user; note.save()
                    log_action(request.user, 'internal_order_note_added', order, after={'note_id': note.pk}, ip=request.META.get('REMOTE_ADDR'))
                    messages.success(request, 'Internal note added.')
                else:
                    raise ValidationError('Unknown order action.')
            return redirect('seller_order_detail', order_number=order.order_id)
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
    invoice = Invoice.objects.filter(order=order).first()
    return render(request, 'store/seller/order_detail.html', {
        'order': order, 'shipping': shipping, 'shipping_form': shipping_form, 'note_form': note_form,
        'timeline': order.status_history.select_related('changed_by'), 'notes': order.internal_notes.select_related('author'),
        'allowed_next': allowed_next, 'can_change': can_change,
        'invoice': invoice,
        'can_view_invoice': request.user.has_perm('store.view_invoice'),
        'can_generate_invoice': request.user.has_perm('store.add_invoice')
            and order.payment_status in ('paid', 'refunded')
            and order.order_status in ('payment_confirmed', 'processing', 'packed', 'shipped', 'out_for_delivery', 'delivered', 'returned', 'refunded'),
        'can_print_documents': can_change and (
            (order.payment_status in ('paid', 'refunded') and order.order_status in ('payment_confirmed', 'processing', 'packed', 'shipped', 'out_for_delivery', 'delivered', 'returned', 'refunded'))
            or (order.payment_method == 'cod' and order.order_status in ('processing', 'packed', 'shipped', 'out_for_delivery', 'delivered'))
        ),
        'can_issue_credit_note': request.user.has_perm('store.add_creditnote') and bool(invoice),
        'status_form': OrderStatusForm(choices=allowed_next),
    })


@seller_permission_required('store.view_order')
@require_POST
def seller_order_bulk(request):
    action = request.POST.get('action', '')
    ids = request.POST.getlist('order_ids')
    if not ids:
        messages.error(request, 'Select at least one order.'); return redirect('seller_orders')
    qs = Order.objects.filter(pk__in=ids)
    if action in {'print_invoices', 'print_packing_slips', 'print_shipping_labels'}:
        from store.seller_document_views import handle_bulk_document_print
        return handle_bulk_document_print(request, action, ids)
    if action == 'export_csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="menvi-orders.csv"'
        writer = csv.writer(response); writer.writerow(['Order ID','Created','Customer','Phone','Email','Status','Payment','Total','AWB'])
        for order in qs.select_related('shipping_detail').order_by('-created_at'):
            writer.writerow([order.order_id, order.created_at.isoformat(), order.full_name, order.phone, order.email, order.order_status, order.payment_status, order.total_amount, getattr(getattr(order,'shipping_detail',None),'awb_number','')])
        return response
    if not request.user.has_perm('store.change_order'):
        raise PermissionDenied
    target = {'processing':'processing', 'packed':'packed', 'shipped':'shipped'}.get(action)
    if not target:
        messages.error(request, 'Unsupported bulk action.'); return redirect('seller_orders')
    succeeded, failed = [], []
    for order in qs:
        try:
            change_status(order, target, request.user, note='Bulk status update')
            succeeded.append(order.order_id)
        except ValidationError as exc:
            failed.append(f'{order.order_id}: {"; ".join(exc.messages)}')
    if succeeded:
        messages.success(request, f'Updated {len(succeeded)} order(s): {", ".join(succeeded)}')
    if failed:
        messages.error(request, 'Not updated — ' + ' | '.join(failed))
    return redirect('seller_orders')
