from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from store.models import (AuditLog, Category, InventoryLog, Order, OrderItem, Product,
                          ProductSizeStock, SellerSecurityProfile, ShippingDetail)
from store.services.status import ALLOWED_TRANSITIONS, change_status

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False, AXES_ENABLED=False)
class SellerOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        call_command('setup_seller_roles', verbosity=0)
        cls.roles = {g.name:g for g in Group.objects.filter(name__in=['Owner','Manager','Order Processor','Inventory Staff','Accounts'])}

    def setUp(self):
        self.category=Category.objects.create(name='Test wear',slug='test-wear')
        self.product=Product.objects.create(name='Test tee',category=self.category,price=Decimal('500.00'),stock=20)
        self.variant=ProductSizeStock.objects.create(product=self.product,size='M',stock=10)

    def make_order(self, status='placed', total='500', pay='paid', owner=None):
        order=Order.objects.create(order_id=f'MENVI-T-{Order.objects.count()+1}',user=owner,full_name='Test Buyer',email='buyer@example.com',phone='8668008959',address='1 Main Street',city='Chennai',state='Tamil Nadu',pincode='600001',subtotal=Decimal(total),total_amount=Decimal(total),payment_status=pay,order_status=status)
        OrderItem.objects.create(order=order,product=self.product,product_name=self.product.name,size='M',color='Black',quantity=1,price=Decimal(total))
        return order

    def make_staff(self, role):
        user=User.objects.create_user(username=f'staff{User.objects.count()}',password='LongPass!12345',is_staff=True)
        user.groups.add(self.roles[role]); SellerSecurityProfile.objects.create(user=user,must_change_password=False)
        return user

    def test_transition_map_allows_valid_edges_and_rejects_invalid(self):
        for current, targets in ALLOWED_TRANSITIONS.items():
            for target in targets:
                order=self.make_order(status=current,pay='failed' if target=='payment_failed' else ('refunded' if target=='refunded' else 'paid'))
                if target=='shipped':
                    ShippingDetail.objects.create(order=order,courier_name='Courier',awb_number=f'AWB-{order.pk}',expected_delivery_date=timezone.localdate()+timedelta(days=2))
                change_status(order,target,None)
                order.refresh_from_db(); self.assertEqual(order.order_status,target)
        for current, _ in Order.ORDER_STATUS_CHOICES:
            for target, _ in Order.ORDER_STATUS_CHOICES:
                if target != current and target not in ALLOWED_TRANSITIONS.get(current, set()):
                    order=self.make_order(status=current,pay='failed' if target=='payment_failed' else ('refunded' if target=='refunded' else 'paid'))
                    with self.assertRaises(ValidationError, msg=f'{current} -> {target}'):
                        change_status(order,target,None)

    def test_status_writes_history_and_audit(self):
        order=self.make_order(status='payment_confirmed')
        change_status(order,'processing',None,'pack soon')
        self.assertEqual(order.status_history.get().to_status,'processing')
        self.assertTrue(AuditLog.objects.filter(action='order_status_changed',object_id=str(order.pk)).exists())

    def test_cancellation_restores_logged_stock_once(self):
        order=self.make_order(status='processing')
        self.product.stock=19; self.product.save(update_fields=['stock'])
        self.variant.stock=9; self.variant.save(update_fields=['stock'])
        InventoryLog.objects.create(order=order,product=self.product,size_stock=self.variant,quantity_delta=-1,reason='sale')
        change_status(order,'cancelled',None)
        change_status(order,'cancelled',None)
        self.product.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.product.stock,20); self.assertEqual(self.variant.stock,10)
        self.assertEqual(InventoryLog.objects.filter(order=order,reason='cancelled_order').count(),1)

    def test_shipped_requires_saved_courier_awb_and_date(self):
        order=self.make_order(status='packed')
        with self.assertRaises(ValidationError): change_status(order,'shipped',None)
        ShippingDetail.objects.create(order=order,courier_name='Courier',awb_number='AWB-123',expected_delivery_date=timezone.localdate()+timedelta(days=2))
        self.assertEqual(change_status(order,'shipped',None).order_status,'shipped')

    def test_bulk_status_reports_partial_failures(self):
        processor=self.make_staff('Order Processor')
        valid=self.make_order(status='payment_confirmed'); invalid=self.make_order(status='placed')
        self.client.force_login(processor)
        response=self.client.post(reverse('seller_order_bulk'),{'action':'processing','order_ids':[valid.pk,invalid.pk]},follow=True)
        self.assertContains(response,valid.order_id); self.assertContains(response,invalid.order_id)
        valid.refresh_from_db(); invalid.refresh_from_db()
        self.assertEqual(valid.order_status,'processing'); self.assertEqual(invalid.order_status,'placed')

    def test_role_permissions_and_customer_tracking_is_object_scoped(self):
        inventory=self.make_staff('Inventory Staff'); self.client.force_login(inventory)
        self.assertEqual(self.client.get(reverse('seller_orders')).status_code,403)
        processor=self.make_staff('Order Processor'); self.client.force_login(processor)
        self.assertEqual(self.client.get(reverse('seller_orders')).status_code,200)
        accounts=self.make_staff('Accounts'); self.client.force_login(accounts)
        self.assertEqual(self.client.get(reverse('seller_orders')).status_code,200)
        blocked_order=self.make_order(status='payment_confirmed')
        self.assertEqual(self.client.post(reverse('seller_order_bulk'),{'action':'packed','order_ids':[blocked_order.pk]}).status_code,403)
        buyer=User.objects.create_user('buyer',password='LongPass!12345'); theirs=self.make_order(owner=buyer)
        other=User.objects.create_user('other',password='LongPass!12345'); other_order=self.make_order(owner=other)
        self.client.force_login(buyer)
        self.assertEqual(self.client.get(reverse('customer_order_detail',args=[theirs.order_id])).status_code,200)
        self.assertNotEqual(self.client.get(reverse('customer_order_detail',args=[other_order.order_id])).status_code,200)

    def test_dashboard_revenue_excludes_failed_and_cancelled(self):
        staff=self.make_staff('Accounts')
        self.make_order(status='payment_confirmed',total='100',pay='paid')
        self.make_order(status='payment_failed',total='900',pay='failed')
        self.make_order(status='cancelled',total='700',pay='paid')
        self.client.force_login(staff)
        response=self.client.get(reverse('seller_dashboard'))
        self.assertEqual(response.context['today_revenue'],Decimal('100.00'))

    def test_order_list_query_count_is_flat(self):
        staff=self.make_staff('Order Processor'); self.client.force_login(staff)
        self.make_order();
        with CaptureQueriesContext(connection) as small: self.client.get(reverse('seller_orders'))
        for _ in range(20): self.make_order()
        with CaptureQueriesContext(connection) as large: self.client.get(reverse('seller_orders'))
        self.assertLessEqual(abs(len(large)-len(small)),1,(len(small),len(large)))
