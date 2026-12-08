from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.contrib.contenttypes.models import ContentType
from store.models import (Category, Product, ProductImage, ProductSizeStock, Order, Invoice, InvoiceItem, ShippingDetail,
    AuditLog, ReturnRequest, CreditNote, InternalOrderNote, Offer, CustomerProfile,
    ProductReview, InventoryLog, CouponRedemption)


class Command(BaseCommand):
    help = 'Create or refresh MENVI seller role groups and permissions.'

    def handle(self, *args, **options):
        all_perms = Permission.objects.all()
        def model_perms(model, verbs):
            ct = ContentType.objects.get_for_model(model)
            return Permission.objects.filter(content_type=ct, codename__in=[f'{v}_{model._meta.model_name}' for v in verbs])
        roles = {
            'Owner': all_perms,
            'Manager': all_perms.exclude(codename__in=['delete_user', 'add_group', 'change_group', 'delete_group', 'view_seller_auditlog', 'manage_seller_staff']),
            'Order Processor': Permission.objects.none(),
            'Inventory Staff': Permission.objects.none(),
            'Accounts': Permission.objects.none(),
        }
        for model in (Order, Invoice, InvoiceItem, ShippingDetail, ReturnRequest, CreditNote):
            roles['Order Processor'] = roles['Order Processor'] | model_perms(model, ('view', 'change', 'add'))
        roles['Order Processor'] = roles['Order Processor'] | model_perms(InternalOrderNote, ('view', 'add'))
        for model in (Category, Product, ProductImage, ProductSizeStock):
            roles['Inventory Staff'] = roles['Inventory Staff'] | model_perms(model, ('view', 'add', 'change', 'delete'))
        roles['Inventory Staff'] = roles['Inventory Staff'] | model_perms(InventoryLog, ('view',))
        roles['Manager'] = roles['Manager'] | model_perms(Offer, ('view', 'add', 'change', 'delete'))
        roles['Manager'] = roles['Manager'] | model_perms(CustomerProfile, ('view', 'change'))
        roles['Manager'] = roles['Manager'] | model_perms(ProductReview, ('view', 'change'))
        roles['Manager'] = roles['Manager'] | model_perms(InventoryLog, ('view',))
        roles['Manager'] = roles['Manager'] | model_perms(CouponRedemption, ('view',))
        roles['Owner'] = all_perms
        for model in (Order, Invoice, InvoiceItem, CreditNote, ReturnRequest):
            roles['Accounts'] = roles['Accounts'] | model_perms(model, ('view',))
        for model in (Category, Product, ProductImage, ProductSizeStock, InventoryLog):
            roles['Accounts'] = roles['Accounts'] | model_perms(model, ('view',))
        roles['Accounts'] = roles['Accounts'] | model_perms(CouponRedemption, ('view',))
        for model in (Offer, CustomerProfile, ProductReview):
            roles['Accounts'] = roles['Accounts'] | model_perms(model, ('view',))
        for name, permissions in roles.items():
            group, _ = Group.objects.get_or_create(name=name)
            group.permissions.set(permissions.distinct())
            self.stdout.write(self.style.SUCCESS(f'{name}: {group.permissions.count()} permissions'))
