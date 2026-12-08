from django.core.exceptions import ValidationError
from django.db import transaction

from store.models import InventoryLog, Order, Product, ProductSizeStock


@transaction.atomic
def deduct_order_stock(order, changed_by=None):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.inventory_deducted:
        return True
    items = list(order.items.select_related('product').all())
    if not items or any(not item.product_id for item in items):
        return False
    totals = {}
    for item in items:
        totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity
    locked_products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=totals).order_by('pk')}
    variants = {}
    for item in items:
        key = (item.product_id, item.size, item.color)
        if key in variants:
            continue
        stock = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color__iexact=item.color).first()
        if stock is None:
            stock = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color='').first()
        variants[key] = stock
    requested_variants = {}
    for item in items:
        variant = variants[(item.product_id, item.size, item.color)]
        if ProductSizeStock.objects.filter(product_id=item.product_id).exists():
            if variant is None:
                return False
            requested_variants[variant.pk] = requested_variants.get(variant.pk, 0) + item.quantity
    locked_variants = {v.pk: v for v in ProductSizeStock.objects.select_for_update().filter(pk__in=requested_variants).order_by('pk')}
    for product_id, quantity in totals.items():
        product = locked_products[product_id]
        if not product.available or product.stock < quantity:
            return False
    for variant_id, quantity in requested_variants.items():
        if locked_variants[variant_id].stock < quantity:
            return False
    for product_id, quantity in totals.items():
        product = locked_products[product_id]
        product.stock -= quantity
        product.available = product.stock > 0
        product.save(update_fields=['stock', 'available', 'updated_at'])
    for variant_id, quantity in requested_variants.items():
        stock = locked_variants[variant_id]
        stock.stock -= quantity
        stock.save(update_fields=['stock'])
    for item in items:
        InventoryLog.objects.create(order=order, product_id=item.product_id,
            size_stock=variants[(item.product_id, item.size, item.color)], quantity_delta=-item.quantity,
            reason='sale', note='Stock deducted for confirmed order.', changed_by=changed_by)
    order.inventory_deducted = True
    order.inventory_restored = False
    order.save(update_fields=['inventory_deducted', 'inventory_restored', 'updated_at'])
    return True


@transaction.atomic
def restore_order_stock(order, *, reason, changed_by=None, note=''):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if not order.inventory_deducted or order.inventory_restored:
        return False
    items = list(order.items.select_related('product').all())
    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=[i.product_id for i in items if i.product_id]).order_by('pk')}
    for item in items:
        if not item.product_id or item.product_id not in products:
            continue
        product = products[item.product_id]
        product.stock += item.quantity
        product.available = product.stock > 0
        product.save(update_fields=['stock', 'available', 'updated_at'])
        variant = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color__iexact=item.color).first()
        if variant is None:
            variant = ProductSizeStock.objects.select_for_update().filter(product_id=item.product_id, size=item.size, color='').first()
        if variant:
            variant.stock += item.quantity
            variant.save(update_fields=['stock'])
        InventoryLog.objects.create(order=order, product=product, size_stock=variant,
            quantity_delta=item.quantity, reason=reason, note=note, changed_by=changed_by)
    order.inventory_restored = True
    order.save(update_fields=['inventory_restored', 'updated_at'])
    return True


@transaction.atomic
def adjust_stock(*, variant, quantity_delta, reason, user, note=''):
    if reason not in {'damaged', 'restock', 'correction'} or not quantity_delta:
        raise ValidationError('Choose a valid adjustment reason and a non-zero quantity.')
    variant = ProductSizeStock.objects.select_for_update().select_related('product').get(pk=variant.pk)
    product = Product.objects.select_for_update().get(pk=variant.product_id)
    if variant.stock + quantity_delta < 0 or product.stock + quantity_delta < 0:
        raise ValidationError('Stock cannot be reduced below zero.')
    variant.stock += quantity_delta
    variant.save(update_fields=['stock'])
    product.stock += quantity_delta
    product.available = product.stock > 0
    product.save(update_fields=['stock', 'available', 'updated_at'])
    return InventoryLog.objects.create(product=product, size_stock=variant, quantity_delta=quantity_delta,
        reason=reason, note=note, changed_by=user)
