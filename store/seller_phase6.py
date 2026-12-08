import csv
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from store.models import (Category, CustomerProfile, InventoryLog, Offer, Order, Product, ProductImage,
    ProductReview, ProductSizeStock, ReturnRequest)
from store.seller_phase6_forms import (OfferSellerForm, ProductSellerForm, ProductImageSellerForm,
    VariantForm, InventoryAdjustmentForm)
from store.seller_security import seller_permission_required
from store.services.audit import log_action
from store.services.inventory import adjust_stock
from store.services.returns import RETURN_TRANSITIONS, transition_return
from store.services.uploads import to_webp

User = get_user_model()


def _sync_product_stock(product):
    total = product.size_stocks.aggregate(value=Sum('stock'))['value'] or 0
    product.stock = total
    product.available = total > 0
    product.save(update_fields=['stock', 'available', 'updated_at'])


def _color_image_status(product, image_rows=None):
    counts = {color.casefold(): 0 for color in product.color_list}
    image_rows = image_rows if image_rows is not None else product.gallery_images.all()
    for image in image_rows:
        key = image.color.strip().casefold()
        if image.view_type == 'color' and key in counts and (image.image or image.image_url):
            counts[key] += 1
    return [
        {'color': color, 'count': counts[color.casefold()]}
        for color in product.color_list
    ]


def _product_listing(request, *, inventory=False):
    products = Product.objects.select_related('category').prefetch_related('size_stocks', 'gallery_images').order_by('name', 'pk')
    query = request.GET.get('q', '').strip()[:100]
    category_id = request.GET.get('category', '').strip()
    stock_status = request.GET.get('stock', '').strip()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(size_stocks__sku__icontains=query)).distinct()
    if category_id.isdigit():
        products = products.filter(category_id=int(category_id))
    if stock_status == 'low':
        products = products.filter(stock__gt=0, stock__lte=5)
    elif stock_status == 'out':
        products = products.filter(stock=0)
    elif stock_status == 'in':
        products = products.filter(stock__gt=0)
    page_size = request.GET.get('per_page', '25')
    if page_size not in {'25', '50', '100'}:
        page_size = '25'
    product_page = Paginator(products, int(page_size)).get_page(request.GET.get('page'))
    if not inventory:
        for product in product_page.object_list:
            product.color_image_status = _color_image_status(product)
    context = {
        'page_title': 'Inventory' if inventory else 'Products',
        'products': product_page,
        'categories': Category.objects.order_by('name'),
        'can_edit': request.user.has_perm('store.change_product'),
        'can_adjust': request.user.has_perm('store.change_productsizestock'),
        'per_page': page_size,
    }
    if inventory:
        context['low_stock_variants'] = ProductSizeStock.objects.filter(stock__gt=0, stock__lte=5).select_related('product').order_by('stock', 'product__name')[:50]
    return render(request, 'store/seller/phase6_manage.html', context)


@seller_permission_required('store.view_product')
def seller_inventory(request):
    return _product_listing(request, inventory=True)


@seller_permission_required('store.view_product')
def seller_products(request):
    return _product_listing(request)


@seller_permission_required('store.add_product')
def seller_product_add(request):
    form = ProductSellerForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        if len(request.FILES.getlist('gallery_images')) > 10:
            form.add_error(None, 'Choose up to 10 additional product photos at a time.')
            return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Add product', 'form': form, 'form_allowed': True})
        try:
            main_upload = to_webp(request.FILES['image']) if request.FILES.get('image') else None
            gallery_uploads = [to_webp(upload) for upload in request.FILES.getlist('gallery_images')]
            product = form.save(commit=False)
            if main_upload:
                product.image = main_upload
            product.save()
            form.save_m2m()
            product.stock, product.available = 0, False
            product.save(update_fields=['stock', 'available', 'updated_at'])
            if product.image:
                main_image = ProductImage.objects.create(product=product, image=product.image.name,
                    alt_text=f'{product.name} primary product image', view_type='front', order=0, is_primary=True)
                log_action(request.user, 'seller_product_image_created', main_image,
                    after={'view_type': main_image.view_type, 'order': main_image.order, 'is_primary': True}, ip=request.META.get('REMOTE_ADDR'))
            for index, upload in enumerate(gallery_uploads):
                image = ProductImage.objects.create(product=product, image=upload, alt_text=f'{product.name} product view', order=index + 1, is_primary=(index == 0 and not product.image))
                log_action(request.user, 'seller_product_image_created', image, after={'view_type': image.view_type, 'order': image.order, 'is_primary': image.is_primary}, ip=request.META.get('REMOTE_ADDR'))
                if image.is_primary:
                    product.image.name = image.image.name
                    product.save(update_fields=['image', 'updated_at'])
            log_action(request.user, 'seller_product_created', product, after={'name': product.name}, ip=request.META.get('REMOTE_ADDR'))
            messages.success(request, 'Product created. Add size and colour variants next.')
            return redirect('seller_product_variants', product_id=product.pk)
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Add product', 'form': form, 'form_allowed': True})


@seller_permission_required('store.change_product')
def seller_product_edit(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    form = ProductSellerForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        if len(request.FILES.getlist('gallery_images')) > 10:
            form.add_error(None, 'Choose up to 10 additional product photos at a time.')
            return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Edit product', 'form': form, 'product': product, 'form_allowed': True})
        before = {'name': product.name, 'price': str(product.price), 'available': product.available}
        try:
            main_upload = to_webp(request.FILES['image']) if request.FILES.get('image') else None
            gallery_uploads = [to_webp(upload) for upload in request.FILES.getlist('gallery_images')]
            obj = form.save(commit=False)
            if main_upload:
                obj.image = main_upload
            obj.save()
            if request.FILES.get('image'):
                ProductImage.objects.filter(product=obj, is_primary=True).update(is_primary=False)
                main_image = ProductImage.objects.create(product=obj, image=obj.image.name,
                    alt_text=f'{obj.name} primary product image', view_type='front', order=0, is_primary=True)
                log_action(request.user, 'seller_product_image_updated', main_image,
                    after={'view_type': main_image.view_type, 'order': 0, 'is_primary': True}, ip=request.META.get('REMOTE_ADDR'))
            for upload in gallery_uploads:
                image = ProductImage.objects.create(product=obj, image=upload, alt_text=f'{obj.name} product view', order=obj.gallery_images.count())
                log_action(request.user, 'seller_product_image_created', image, after={'view_type': image.view_type, 'order': image.order, 'is_primary': image.is_primary}, ip=request.META.get('REMOTE_ADDR'))
            log_action(request.user, 'seller_product_updated', obj, before=before,
                after={'name': obj.name, 'price': str(obj.price), 'available': obj.available}, ip=request.META.get('REMOTE_ADDR'))
            messages.success(request, 'Product details saved.')
            return redirect('seller_inventory')
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Edit product', 'form': form, 'product': product, 'form_allowed': True})


def _set_primary_image(product, image):
    ProductImage.objects.filter(product=product, is_primary=True).exclude(pk=image.pk).update(is_primary=False)
    image.is_primary = True
    image.save(update_fields=['is_primary'])
    if image.image:
        product.image.name = image.image.name
        product.save(update_fields=['image', 'updated_at'])


@seller_permission_required('store.view_product')
def seller_product_images(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    can_edit = request.user.has_perm('store.change_product')
    images = product.gallery_images.all()
    if request.method == 'POST':
        if not can_edit:
            raise PermissionDenied
        action = request.POST.get('action', '')
        if action == 'upload':
            uploads = request.FILES.getlist('images')
            view_type = request.POST.get('view_type', 'detail')
            color = request.POST.get('color', '').strip()
            if not uploads or len(uploads) > 10:
                messages.error(request, 'Choose between 1 and 10 images per upload.')
            elif view_type not in dict(ProductImage.VIEW_TYPE_CHOICES):
                messages.error(request, 'Choose a valid image view type.')
            elif view_type == 'color' and color.casefold() not in {name.casefold() for name in product.color_list}:
                messages.error(request, 'Choose a colour configured for this product.')
            else:
                try:
                    converted_uploads = [to_webp(upload) for upload in uploads]
                    for upload in converted_uploads:
                        image = ProductImage.objects.create(product=product, image=upload,
                            alt_text=f'{product.name} {view_type} view', color=color if view_type == 'color' else '',
                            view_type=view_type, order=(product.gallery_images.aggregate(value=Sum('order'))['value'] or 0) + 1)
                        log_action(request.user, 'seller_product_image_created', image,
                            after={'view_type': image.view_type, 'color': image.color, 'order': image.order}, ip=request.META.get('REMOTE_ADDR'))
                        if not product.image and not product.gallery_images.filter(is_primary=True).exclude(pk=image.pk).exists():
                            _set_primary_image(product, image)
                    messages.success(request, 'Product images uploaded.')
                except ValidationError as exc:
                    messages.error(request, str(exc))
        elif action == 'update':
            image = get_object_or_404(ProductImage, pk=request.POST.get('image_id'), product=product)
            form = ProductImageSellerForm(request.POST, instance=image)
            if form.is_valid():
                color = form.cleaned_data['color'].strip()
                if form.cleaned_data['view_type'] == 'color' and color.casefold() not in {name.casefold() for name in product.color_list}:
                    form.add_error('color', 'Choose a colour configured for this product.')
                else:
                    before = {'view_type': image.view_type, 'color': image.color, 'order': image.order, 'is_primary': image.is_primary}
                    updated = form.save(commit=False)
                    if updated.view_type != 'color':
                        updated.color = ''
                    if updated.is_primary:
                        ProductImage.objects.filter(product=product, is_primary=True).exclude(pk=updated.pk).update(is_primary=False)
                    updated.save()
                    if updated.is_primary and updated.image:
                        product.image.name = updated.image.name
                        product.save(update_fields=['image', 'updated_at'])
                    log_action(request.user, 'seller_product_image_updated', updated, before=before,
                        after={'view_type': updated.view_type, 'color': updated.color, 'order': updated.order, 'is_primary': updated.is_primary}, ip=request.META.get('REMOTE_ADDR'))
                    messages.success(request, 'Image details updated.')
            if not form.is_valid() or form.errors:
                return render(request, 'store/seller/product_images.html', {'product': product, 'can_edit': can_edit,
                    'image_rows': [(item, form if item.pk == image.pk else ProductImageSellerForm(instance=item)) for item in images],
                    'color_image_status': _color_image_status(product, images)})
        elif action == 'delete':
            image = get_object_or_404(ProductImage, pk=request.POST.get('image_id'), product=product)
            before = {'view_type': image.view_type, 'color': image.color, 'order': image.order, 'is_primary': image.is_primary}
            old_file = image.image
            replacement = product.gallery_images.exclude(pk=image.pk).order_by('order', 'pk').first() if image.is_primary else None
            if image.is_primary and replacement:
                _set_primary_image(product, replacement)
            elif image.is_primary:
                product.image = None
                product.save(update_fields=['image', 'updated_at'])
            log_action(request.user, 'seller_product_image_deleted', image, before=before, ip=request.META.get('REMOTE_ADDR'))
            image.delete()
            if old_file:
                old_file.delete(save=False)
            messages.success(request, 'Image deleted.')
        else:
            return HttpResponseBadRequest('Unsupported image action.')
        return redirect('seller_product_images', product_id=product.pk)
    return render(request, 'store/seller/product_images.html', {'product': product, 'can_edit': can_edit,
        'image_rows': [(image, ProductImageSellerForm(instance=image)) for image in images],
        'color_image_status': _color_image_status(product, images)})


@seller_permission_required('store.view_productsizestock')
def seller_product_variants(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    form = VariantForm(request.POST or None)
    if request.method == 'POST':
        if not request.user.has_perm('store.add_productsizestock'):
            raise PermissionDenied
        if form.is_valid():
            variant = form.save(commit=False); variant.product = product
            canonical_color = next((value for value in product.color_list if value.casefold() == variant.color.strip().casefold()), None)
            if not canonical_color:
                form.add_error('color', 'Choose a colour configured for this product.')
                return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Variants', 'product': product, 'variants': product.size_stocks.all(), 'form': form, 'form_allowed': True})
            variant.color = canonical_color
            try:
                variant.save()
                _sync_product_stock(product)
                if variant.stock:
                    InventoryLog.objects.create(product=product, size_stock=variant, quantity_delta=variant.stock,
                        reason='correction', note='Opening stock for new size/colour variant.', changed_by=request.user)
                log_action(request.user, 'inventory_variant_created', variant, after={'sku': variant.sku, 'size': variant.size, 'color': variant.color, 'stock': variant.stock}, ip=request.META.get('REMOTE_ADDR'))
                messages.success(request, 'Variant saved.')
                return redirect('seller_product_variants', product_id=product.pk)
            except Exception as exc:
                form.add_error(None, 'Could not save this variant. Check that size/colour and SKU are unique.')
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Variants', 'product': product,
        'variants': product.size_stocks.all(), 'form': form, 'form_allowed': True})


@seller_permission_required('store.change_productsizestock')
def seller_variant_edit(request, product_id, variant_id):
    product = get_object_or_404(Product, pk=product_id)
    variant = get_object_or_404(ProductSizeStock, pk=variant_id, product=product)
    form = VariantForm(request.POST or None, instance=variant)
    if request.method == 'POST' and form.is_valid():
        target_stock = form.cleaned_data['stock']
        canonical_color = next((value for value in product.color_list if value.casefold() == form.cleaned_data['color'].strip().casefold()), None)
        if not canonical_color:
            form.add_error('color', 'Choose a colour configured for this product.')
            return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Edit variant', 'product': product, 'form': form, 'form_allowed': True})
        with transaction.atomic():
            locked = ProductSizeStock.objects.select_for_update().get(pk=variant.pk, product=product)
            before = {'sku': locked.sku, 'size': locked.size, 'color': locked.color, 'stock': locked.stock}
            locked.size = form.cleaned_data['size']
            locked.color = canonical_color
            locked.sku = form.cleaned_data['sku']
            locked.price_override = form.cleaned_data['price_override']
            locked.save(update_fields=['size', 'color', 'sku', 'price_override'])
            delta = target_stock - before['stock']
            if delta:
                adjust_stock(variant=locked, quantity_delta=delta, reason='correction', user=request.user,
                    note='Variant details edit stock correction.')
            log_action(request.user, 'inventory_variant_updated', locked, before=before,
                after={'sku': locked.sku, 'size': locked.size, 'color': locked.color, 'stock': target_stock}, ip=request.META.get('REMOTE_ADDR'))
        messages.success(request, 'Variant updated.')
        return redirect('seller_product_variants', product_id=product.pk)
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Edit variant', 'product': product, 'form': form, 'form_allowed': True})


@seller_permission_required('store.delete_productsizestock')
@require_POST
def seller_variant_delete(request, product_id, variant_id):
    variant = get_object_or_404(ProductSizeStock, pk=variant_id, product_id=product_id)
    product = variant.product
    if variant.stock:
        messages.error(request, 'A variant with stock cannot be deleted. Adjust or write off its stock first.')
    else:
        before = {'sku': variant.sku, 'size': variant.size, 'color': variant.color}
        variant.delete()
        _sync_product_stock(product)
        log_action(request.user, 'inventory_variant_deleted', product, before=before, ip=request.META.get('REMOTE_ADDR'))
        messages.success(request, 'Empty variant removed.')
    return redirect('seller_product_variants', product_id=product_id)


@seller_permission_required('store.change_product')
@require_POST
def seller_product_archive(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    before = {'available': product.available}
    product.available = False
    product.save(update_fields=['available', 'updated_at'])
    log_action(request.user, 'seller_product_archived', product, before=before, after={'available': False}, ip=request.META.get('REMOTE_ADDR'))
    messages.success(request, 'Product hidden from the storefront.')
    return redirect('seller_inventory')


@seller_permission_required('store.change_productsizestock')
@require_POST
def seller_inventory_adjust(request):
    form = InventoryAdjustmentForm(request.POST)
    if form.is_valid():
        variant = get_object_or_404(ProductSizeStock, pk=form.cleaned_data['variant_id'])
        before = {'stock': variant.stock}
        try:
            log = adjust_stock(variant=variant, quantity_delta=form.cleaned_data['quantity_delta'], reason=form.cleaned_data['reason'], user=request.user, note=form.cleaned_data['note'])
            log_action(request.user, 'inventory_adjusted', log, before=before, after={'stock': log.size_stock.stock, 'delta': log.quantity_delta, 'reason': log.reason}, ip=request.META.get('REMOTE_ADDR'))
            messages.success(request, 'Stock adjustment saved.')
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
    else:
        messages.error(request, 'Enter a valid stock adjustment.')
    return redirect(request.POST.get('next') or 'seller_inventory')


@seller_permission_required('store.view_productsizestock')
def seller_inventory_export(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="menvi-inventory.csv"'
    writer = csv.writer(response); writer.writerow(['product_id', 'product', 'size', 'color', 'sku', 'stock', 'price_override'])
    for variant in ProductSizeStock.objects.select_related('product').order_by('product_id', 'size', 'color'):
        writer.writerow([variant.product_id, variant.product.name, variant.size, variant.color, variant.sku, variant.stock, variant.price_override or ''])
    return response


@seller_permission_required('store.change_productsizestock')
@require_POST
def seller_inventory_import(request):
    upload = request.FILES.get('file')
    if not upload or upload.size > 2 * 1024 * 1024 or not upload.name.lower().endswith('.csv'):
        messages.error(request, 'Choose a CSV file no larger than 2 MB.')
        return redirect('seller_inventory')
    try:
        rows = list(csv.DictReader(io.TextIOWrapper(upload.file, encoding='utf-8-sig')))
        if not rows or len(rows) > 5000:
            raise ValidationError('CSV must contain 1–5,000 variant rows.')
        prepared = []
        seen_skus = set()
        seen_variants = set()
        for number, row in enumerate(rows, start=2):
            try:
                product = Product.objects.get(pk=int(row['product_id']))
                size = row['size'].strip().upper(); color = row.get('color', '').strip()[:50]
                if color:
                    canonical_color = next((value for value in product.color_list if value.casefold() == color.casefold()), None)
                    if not canonical_color:
                        raise ValidationError(f'Unknown colour on CSV row {number}.')
                    color = canonical_color
                sku = row.get('sku', '').strip()[:100]
                stock = int(row['stock'])
                price = Decimal(row['price_override']) if row.get('price_override', '').strip() else None
                if size not in {'S', 'M', 'L', 'XL', 'XXL'} or stock < 0 or (price is not None and price < 0):
                    raise ValueError
                if sku and sku.casefold() in seen_skus:
                    raise ValidationError(f'Duplicate SKU on CSV row {number}.')
                variant_key = (product.pk, size, color.casefold())
                if variant_key in seen_variants:
                    raise ValidationError(f'Duplicate size/colour variant on CSV row {number}.')
                seen_variants.add(variant_key)
                if sku:
                    existing_sku = ProductSizeStock.objects.filter(sku__iexact=sku).exclude(product=product, size=size, color=color).exists()
                    if existing_sku:
                        raise ValidationError(f'SKU on CSV row {number} is already assigned to another variant.')
                    seen_skus.add(sku.casefold())
                prepared.append((product, size, color, sku, stock, price))
            except (KeyError, ValueError, InvalidOperation, Product.DoesNotExist):
                raise ValidationError(f'Invalid product, size, stock, or price on CSV row {number}.')
        with transaction.atomic():
            for product, size, color, sku, stock, price in prepared:
                variant, created = ProductSizeStock.objects.select_for_update().get_or_create(product=product, size=size, color=color,
                    defaults={'sku': sku, 'stock': stock, 'price_override': price})
                if created and stock:
                    InventoryLog.objects.create(product=product, size_stock=variant, quantity_delta=stock,
                        reason='correction', note='Opening stock imported from CSV', changed_by=request.user)
                elif not created:
                    before = variant.stock
                    variant.sku, variant.stock, variant.price_override = sku, stock, price
                    variant.save(update_fields=['sku', 'stock', 'price_override'])
                    delta = stock - before
                    if delta:
                        InventoryLog.objects.create(product=product, size_stock=variant, quantity_delta=delta,
                            reason='correction', note='CSV inventory import', changed_by=request.user)
            for product_id in {row[0].pk for row in prepared}:
                product = Product.objects.select_for_update().get(pk=product_id)
                _sync_product_stock(product)
        log_action(request.user, 'inventory_csv_imported', None, after={'rows': len(prepared)}, ip=request.META.get('REMOTE_ADDR'))
        messages.success(request, f'Imported {len(prepared)} variants.')
    except (UnicodeDecodeError, csv.Error, ValidationError) as exc:
        messages.error(request, '; '.join(exc.messages) if isinstance(exc, ValidationError) else 'CSV could not be read as UTF-8.')
    return redirect('seller_inventory')


@seller_permission_required('store.view_returnrequest')
def seller_returns(request):
    qs = ReturnRequest.objects.select_related('order', 'customer', 'order_item').order_by('-created_at')
    status = request.GET.get('status')
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 40).get_page(request.GET.get('page'))
    can_manage_refunds = request.user.groups.filter(name__in=('Owner', 'Manager')).exists()
    for item in page:
        allowed_next = RETURN_TRANSITIONS.get(item.status, set()) - {'refunded'}
        if not can_manage_refunds:
            allowed_next = allowed_next - {'refund_initiated', 'exchanged'}
        item.allowed_next = sorted(allowed_next)
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Returns & exchanges',
        'returns': page, 'return_statuses': ReturnRequest.STATUS_CHOICES,
        'can_process': request.user.has_perm('store.change_returnrequest'),
        'can_manage_refunds': can_manage_refunds, 'can_retry_refund': can_manage_refunds})


@seller_permission_required('store.change_returnrequest')
@require_POST
def seller_return_update(request, return_id):
    rr = get_object_or_404(ReturnRequest.objects.select_related('order'), pk=return_id)
    target = request.POST.get('status')
    restricted = {'refund_initiated', 'refunded', 'exchanged'}
    if target in restricted and not (request.user.groups.filter(name__in=('Owner', 'Manager')).exists()):
        raise PermissionDenied
    try:
        transition_return(rr, target=target, user=request.user, note=request.POST.get('seller_note', ''),
            restock=request.POST.get('restock') == 'on', ip=request.META.get('REMOTE_ADDR'))
        if target == 'refund_initiated':
            messages.success(request, 'Refund request recorded. It remains pending until Razorpay confirms processing.')
        else:
            messages.success(request, 'Return request updated.')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('seller_returns')


@seller_permission_required('store.change_returnrequest')
@require_POST
def seller_return_retry_refund(request, return_id):
    if not request.user.groups.filter(name__in=('Owner', 'Manager')).exists():
        raise PermissionDenied
    rr = get_object_or_404(ReturnRequest.objects.select_related('order'), pk=return_id, status='refund_initiated', gateway_refund_id='')
    try:
        from store.services.refunds import prepare_refund
        result = prepare_refund(rr)
        if result and result.get('status') == 'processed':
            transition_return(rr, target='refunded', user=request.user,
                note='Razorpay refund API confirmed processing.', ip=request.META.get('REMOTE_ADDR'), gateway_verified=True)
            messages.success(request, 'Razorpay confirmed the refund as processed.')
        elif result and result.get('status') == 'failed':
            rr.gateway_refund_id = ''; rr.refund_amount = None
            rr.seller_note = 'Razorpay reported refund failure; owner/manager can retry after checking the gateway.'
            rr.save(update_fields=['gateway_refund_id', 'refund_amount', 'seller_note', 'updated_at'])
            log_action(request.user, 'refund_retry_failed', rr, after={'status': rr.status}, ip=request.META.get('REMOTE_ADDR'))
            messages.error(request, 'Razorpay reported a failed refund. Review and retry when appropriate.')
        elif result and result.get('id'):
            log_action(request.user, 'refund_retry_submitted', rr, after={'gateway_refund_id': result['id']}, ip=request.META.get('REMOTE_ADDR'))
            messages.success(request, 'Refund resubmitted to Razorpay and remains pending until verified completion.')
        else:
            messages.warning(request, 'Razorpay API credentials are not configured; the refund remains pending.')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('seller_returns')


@seller_permission_required('store.change_returnrequest')
@require_POST
def seller_return_reconcile_refund(request, return_id):
    if not request.user.groups.filter(name__in=('Owner', 'Manager')).exists():
        raise PermissionDenied
    rr = get_object_or_404(ReturnRequest.objects.select_related('order'), pk=return_id,
        status='refund_initiated')
    if not rr.gateway_refund_id:
        messages.error(request, 'There is no Razorpay refund ID to check; use Retry refund request after gateway configuration.')
        return redirect('seller_returns')
    try:
        from store.services.refunds import prepare_refund
        result = prepare_refund(rr)
        status = result.get('status') if result else None
        if status == 'processed':
            transition_return(rr, target='refunded', user=request.user,
                note='Razorpay refund status verified through the API.', ip=request.META.get('REMOTE_ADDR'), gateway_verified=True)
            messages.success(request, 'Razorpay confirms this refund is processed.')
        elif status == 'failed':
            rr.gateway_refund_id = ''; rr.refund_amount = None
            rr.seller_note = 'Razorpay refund failed; owner/manager can retry after review.'
            rr.save(update_fields=['gateway_refund_id', 'refund_amount', 'seller_note', 'updated_at'])
            log_action(request.user, 'refund_status_failed', rr, after={'status': rr.status}, ip=request.META.get('REMOTE_ADDR'))
            messages.error(request, 'Razorpay confirms the refund failed. You may retry after review.')
        elif status == 'pending':
            messages.info(request, 'Razorpay still reports this refund as pending.')
        else:
            messages.error(request, 'Razorpay status could not be verified. The refund remains pending.')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('seller_returns')


@seller_permission_required('store.view_offer')
def seller_coupons(request):
    if request.method == 'POST':
        if not request.user.has_perm('store.add_offer'):
            raise PermissionDenied
        form = OfferSellerForm(request.POST)
        if form.is_valid():
            offer = form.save()
            log_action(request.user, 'coupon_created', offer, after=_offer_snapshot(offer), ip=request.META.get('REMOTE_ADDR'))
            messages.success(request, 'Coupon saved.')
            return redirect('seller_coupons')
    else:
        form = OfferSellerForm()
    offers = Offer.objects.annotate(redemption_count=Count('redemptions')).order_by('-created_at')
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Coupons', 'form': form, 'offers': offers,
        'can_edit': request.user.has_perm('store.change_offer'),
        'form_allowed': request.user.has_perm('store.add_offer')})


def _offer_snapshot(offer):
    return {
        'code': offer.code, 'title': offer.title, 'description': offer.description,
        'discount_type': offer.discount_type, 'discount_value': str(offer.discount_value),
        'min_order_amount': str(offer.min_order_amount),
        'max_discount': str(offer.max_discount) if offer.max_discount is not None else None,
        'usage_limit': offer.usage_limit, 'per_user_limit': offer.per_user_limit,
        'starts_at': offer.starts_at.isoformat() if offer.starts_at else None,
        'valid_until': offer.valid_until.isoformat() if offer.valid_until else None,
        'active': offer.active,
    }


@seller_permission_required('store.change_offer')
def seller_coupon_edit(request, offer_id):
    offer = get_object_or_404(Offer, pk=offer_id)
    form = OfferSellerForm(request.POST or None, instance=offer)
    if request.method == 'POST' and form.is_valid():
        before = _offer_snapshot(offer)
        form.save()
        log_action(request.user, 'coupon_updated', offer, before=before,
            after=_offer_snapshot(offer), ip=request.META.get('REMOTE_ADDR'))
        messages.success(request, 'Coupon updated.')
        return redirect('seller_coupons')
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Edit coupon', 'form': form, 'offer': offer, 'form_allowed': True})


@seller_permission_required('store.view_customerprofile')
def seller_customers(request):
    from django.db.models import Prefetch
    from django.db.models import DecimalField, Value
    from django.db.models.functions import Coalesce
    profiles = CustomerProfile.objects.select_related('user').prefetch_related(
        Prefetch('user__order_set', queryset=Order.objects.order_by('-created_at'), to_attr='seller_orders')
    ).annotate(
        order_count=Count('user__order', distinct=True),
        total_spend=Coalesce(Sum('user__order__total_amount', filter=Q(user__order__payment_status='paid')),
            Value(Decimal('0.00')), output_field=DecimalField(max_digits=14, decimal_places=2))
    ).order_by('-created_at')
    query = request.GET.get('q', '').strip()
    if query:
        profiles = profiles.filter(Q(user__username__icontains=query) | Q(user__email__icontains=query) | Q(phone__icontains=query))
    profiles = profiles.order_by('-created_at')
    page = Paginator(profiles, 40).get_page(request.GET.get('page'))
    for profile in page:
        profile.recent_orders = getattr(profile.user, 'seller_orders', [])[:5]
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Customers', 'customers': page})


@seller_permission_required('store.change_customerprofile')
@require_POST
def seller_customer_toggle_block(request, profile_id):
    profile = get_object_or_404(CustomerProfile.objects.select_related('user'), pk=profile_id)
    before = {'is_blocked': profile.is_blocked}
    profile.is_blocked = request.POST.get('blocked') == 'true'
    profile.save(update_fields=['is_blocked'])
    action = 'customer_blocked' if profile.is_blocked else 'customer_unblocked'
    log_action(request.user, action, profile, before=before, after={'is_blocked': profile.is_blocked}, ip=request.META.get('REMOTE_ADDR'))
    messages.success(request, 'Customer access updated.')
    return redirect('seller_customers')


@seller_permission_required('store.view_productreview')
def seller_reviews(request):
    reviews = ProductReview.objects.select_related('product', 'user', 'order').order_by('approved', '-created_at')
    return render(request, 'store/seller/phase6_manage.html', {'page_title': 'Review moderation',
        'reviews': Paginator(reviews, 40).get_page(request.GET.get('page')),
        'can_moderate': request.user.has_perm('store.change_productreview')})


@seller_permission_required('store.change_productreview')
@require_POST
def seller_review_moderate(request, review_id):
    review = get_object_or_404(ProductReview, pk=review_id)
    before = {'approved': review.approved}
    review.approved = request.POST.get('approved') == 'true'
    review.save(update_fields=['approved'])
    log_action(request.user, 'review_moderated', review, before=before, after={'approved': review.approved}, ip=request.META.get('REMOTE_ADDR'))
    messages.success(request, 'Review moderation saved.')
    return redirect('seller_reviews')
