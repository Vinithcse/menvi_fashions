import hashlib
import hmac
import io
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.management import call_command
from PIL import Image
from django_otp.plugins.otp_totp.models import TOTPDevice

from store.models import (AuditLog, CouponRedemption, CustomerProfile, InventoryLog, Offer,
    Order, OrderItem, Product, ProductReview, ProductSizeStock, ReturnRequest)
from store.services.coupons import redeem_order_coupon, usable_offer
from store.services.inventory import deduct_order_stock, restore_order_stock
from store.services.refunds import prepare_refund
from store.services.returns import request_return, transition_return
from store.services.uploads import MAX_IMAGE_BYTES, to_webp


class SellerCatalogInventoryTests(TestCase):
    def setUp(self):
        self.category = __import__('store.models', fromlist=['Category']).Category.objects.create(name='Tops')
        self.product = Product.objects.create(name='Catalog Tee', category=self.category, price=Decimal('1200.00'),
            stock=4, available=True, colors='Black', color_hexes={'Black': '#0B0B0B'})
        self.variant = ProductSizeStock.objects.create(product=self.product, size='M', color='Black', sku='CAT-TEE-M', stock=4)
        self.inventory_group = Group.objects.create(name='Inventory Staff')
        self.accounts_group = Group.objects.create(name='Accounts')
        self.owner_group = Group.objects.create(name='Owner')
        self.processor_group = Group.objects.create(name='Order Processor')
        self._grant_inventory_permissions(self.inventory_group, ('view', 'add', 'change', 'delete'))
        self._grant_inventory_permissions(self.owner_group, ('view', 'add', 'change', 'delete'))
        self._grant_inventory_permissions(self.accounts_group, ('view',))
        self.staff = User.objects.create_user(username='catalog-staff', password='GoodPass!234', is_staff=True)
        self.staff.groups.add(self.inventory_group)
        self.accounts = User.objects.create_user(username='catalog-accounts', password='GoodPass!234', is_staff=True)
        self.accounts.groups.add(self.accounts_group)
        self.owner = User.objects.create_user(username='catalog-owner', password='GoodPass!234', is_staff=True)
        self.owner.groups.add(self.owner_group)
        self.processor = User.objects.create_user(username='catalog-processor', password='GoodPass!234', is_staff=True)
        self.processor.groups.add(self.processor_group)

    @staticmethod
    def _grant_inventory_permissions(group, verbs):
        from store.models import Category, ProductImage, ProductSizeStock
        for model in (Category, Product, ProductImage, ProductSizeStock):
            perms = Permission.objects.filter(content_type__app_label='store', content_type__model=model._meta.model_name,
                codename__in=[f'{verb}_{model._meta.model_name}' for verb in verbs])
            group.permissions.add(*perms)
        if 'view' in verbs:
            log_perm = Permission.objects.filter(content_type__app_label='store', codename='view_inventorylog')
            group.permissions.add(*log_perm)

    def _login(self, user):
        self.client.force_login(user)

    def _valid_product_post(self, **updates):
        data = {
            'category': str(self.category.pk), 'name': 'Premium Tee', 'description': 'Heavyweight cotton tee',
            'price': '1200.00', 'original_price': '1500.00', 'fit_type': 'Relaxed',
            'fabric_details': 'Cotton', 'gsm': '240', 'available': 'on', 'is_featured': '',
            'color_options': 'Black, #0B0B0B\nIvory, #F5F1E8',
        }
        data.update(updates)
        return data

    def test_product_create_and_edit_with_collision_safe_slug_and_color_hex(self):
        self._login(self.staff)
        create_response = self.client.post(reverse('seller_product_add_new'), self._valid_product_post())
        self.assertEqual(create_response.status_code, 302)
        product = Product.objects.get(name='Premium Tee')
        self.assertEqual(product.slug, 'premium-tee')
        self.assertEqual(product.color_hexes['Ivory'], '#F5F1E8')
        self.assertEqual(product.colors, 'Black, Ivory')
        edit_response = self.client.post(reverse('seller_product_edit_new', args=[product.pk]),
            self._valid_product_post(name='Premium Tee Updated', price='1300.00'))
        self.assertEqual(edit_response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(product.name, 'Premium Tee Updated')
        self.assertEqual(product.price, Decimal('1300.00'))
        duplicate = Product.objects.create(name='Premium Tee', price=Decimal('100.00'))
        self.assertEqual(duplicate.slug, 'premium-tee-2')

    def test_variant_sku_must_be_unique_case_insensitively(self):
        self._login(self.staff)
        response = self.client.post(reverse('seller_product_variants', args=[self.product.pk]), {
            'size': 'L', 'color': 'Black', 'sku': 'cat-tee-m', 'stock': '1', 'price_override': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.product.size_stocks.filter(size='L').exists())
        self.assertContains(response, 'already assigned')

    def test_image_upload_rejects_non_images_oversized_and_mismatched_extension(self):
        non_image = SimpleUploadedFile('fake.jpg', b'this is not an image', content_type='image/jpeg')
        with self.assertRaises(ValidationError):
            to_webp(non_image)
        oversized = SimpleUploadedFile('large.jpg', b'x' * (MAX_IMAGE_BYTES + 1), content_type='image/jpeg')
        with self.assertRaises(ValidationError):
            to_webp(oversized)
        image_bytes = io.BytesIO()
        Image.new('RGB', (60, 80), 'black').save(image_bytes, format='JPEG')
        mismatch = SimpleUploadedFile('fake.png', image_bytes.getvalue(), content_type='image/png')
        with self.assertRaisesMessage(ValidationError, 'extension does not match'):
            to_webp(mismatch)

    def test_valid_images_are_converted_to_renamed_webp(self):
        image_bytes = io.BytesIO()
        Image.new('RGB', (90, 120), 'white').save(image_bytes, format='PNG')
        upload = SimpleUploadedFile('original-name.png', image_bytes.getvalue(), content_type='image/png')
        converted = to_webp(upload)
        self.assertTrue(converted.name.endswith('.webp'))
        self.assertNotIn('original-name', converted.name)
        self.assertEqual(Image.open(converted).format, 'WEBP')

    def test_image_manager_uploads_updates_primary_orders_and_deletes_with_audit(self):
        self._login(self.staff)
        image_bytes = io.BytesIO()
        Image.new('RGB', (90, 120), 'white').save(image_bytes, format='PNG')
        upload = SimpleUploadedFile('front.png', image_bytes.getvalue(), content_type='image/png')
        response = self.client.post(reverse('seller_product_images', args=[self.product.pk]), {
            'action': 'upload', 'view_type': 'front', 'color': '', 'images': upload,
        })
        self.assertEqual(response.status_code, 302)
        image = self.product.gallery_images.get()
        self.assertTrue(image.image.name.endswith('.webp'))
        self.assertTrue(AuditLog.objects.filter(action='seller_product_image_created', object_id=str(image.pk)).exists())
        response = self.client.post(reverse('seller_product_images', args=[self.product.pk]), {
            'action': 'update', 'image_id': image.pk, 'view_type': 'color', 'color': 'Black', 'order': 3, 'is_primary': 'on',
        })
        self.assertEqual(response.status_code, 302)
        image.refresh_from_db()
        self.assertTrue(image.is_primary)
        self.assertEqual(image.order, 3)
        self.assertEqual(image.view_type, 'color')
        response = self.client.post(reverse('seller_product_images', args=[self.product.pk]), {
            'action': 'delete', 'image_id': image.pk,
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Product.objects.get(pk=self.product.pk).gallery_images.exists())
        self.assertTrue(AuditLog.objects.filter(action='seller_product_image_deleted', object_id=str(image.pk)).exists())

    def test_stock_adjustment_is_logged_and_cannot_go_negative(self):
        self._login(self.staff)
        response = self.client.post(reverse('seller_inventory_adjust'), {
            'variant_id': str(self.variant.pk), 'quantity_delta': '-3', 'reason': 'damaged', 'note': 'Quality check',
        })
        self.assertEqual(response.status_code, 302)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 1)
        entry = InventoryLog.objects.get(size_stock=self.variant, reason='damaged')
        self.assertEqual(entry.changed_by, self.staff)
        self.assertEqual(entry.quantity_delta, -3)
        self.assertTrue(AuditLog.objects.filter(action='inventory_adjusted', object_id=str(entry.pk)).exists())
        response = self.client.post(reverse('seller_inventory_adjust'), {
            'variant_id': str(self.variant.pk), 'quantity_delta': '-2', 'reason': 'damaged', 'note': '',
        })
        self.assertEqual(response.status_code, 302)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 1)
        self.assertEqual(InventoryLog.objects.filter(size_stock=self.variant, reason='damaged').count(), 1)

    def test_out_of_stock_size_is_rejected_by_existing_cart_route(self):
        self.product.stock = 1
        self.product.available = True
        self.product.save(update_fields=['stock', 'available', 'updated_at'])
        self.variant.stock = 0
        self.variant.save(update_fields=['stock'])
        response = self.client.post(reverse('cart_add', args=[self.product.pk]), {'size': 'M', 'color': 'Black', 'quantity': '1'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('cart', self.client.session.get('menvi_cart', {}))

    def test_role_permissions_and_customer_block(self):
        self._login(self.staff)
        self.assertEqual(self.client.get(reverse('seller_products')).status_code, 200)
        self.assertEqual(self.client.get(reverse('seller_product_edit_new', args=[self.product.pk])).status_code, 200)
        self._login(self.accounts)
        self.assertEqual(self.client.get(reverse('seller_products')).status_code, 200)
        self.assertEqual(self.client.get(reverse('seller_product_add_new')).status_code, 403)
        self._login(self.processor)
        self.assertEqual(self.client.get(reverse('seller_products')).status_code, 403)
        customer = User.objects.create_user(username='not-seller', password='GoodPass!234')
        self._login(customer)
        self.assertEqual(self.client.get(reverse('seller_products')).status_code, 403)
        self._login(self.owner)
        owner_response = self.client.get(reverse('seller_products'))
        self.assertEqual(owner_response.status_code, 302)
        self.assertIn(reverse('seller_totp_setup'), owner_response.url)

    def test_product_and_stock_changes_write_audit_log(self):
        self._login(self.staff)
        response = self.client.post(reverse('seller_product_add_new'), self._valid_product_post(name='Audited Product'))
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(name='Audited Product')
        self.assertTrue(AuditLog.objects.filter(action='seller_product_created', object_id=str(product.pk), actor=self.staff).exists())
        response = self.client.post(reverse('seller_inventory_adjust'), {
            'variant_id': str(self.variant.pk), 'quantity_delta': '1', 'reason': 'restock', 'note': 'Audit check',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(AuditLog.objects.filter(action='inventory_adjusted', actor=self.staff).exists())


class Phase6CommerceTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(username='phase6-customer', password='GoodPass!234')
        self.profile = CustomerProfile.objects.create(user=self.customer, phone='8668008959')
        self.product = Product.objects.create(name='Phase 6 Tee', price=Decimal('100.00'), stock=8, available=True, colors='Black, Ivory')
        self.variant = ProductSizeStock.objects.create(product=self.product, size='M', color='Black', sku='P6-M-BLK', stock=8)
        self.offer = Offer.objects.create(code='PHASE6', title='Test discount', discount_type='percent',
            discount_value=Decimal('10.00'), min_order_amount=Decimal('50.00'), usage_limit=1, per_user_limit=1, active=True)
        self.order = self.make_order()

    def make_order(self, **kwargs):
        fields = dict(user=self.customer, order_id=f'MENVI-P6-{Order.objects.count()+1}', full_name='Phase Customer',
            email='phase6@example.com', phone='8668008959', address='10 Main Road', city='Chennai', state='Tamil Nadu',
            pincode='600001', subtotal=Decimal('200.00'), discount_amount=Decimal('20.00'), coupon_code=self.offer.code,
            coupon_offer=self.offer, shipping_fee=Decimal('0.00'), total_amount=Decimal('180.00'), payment_method='online',
            payment_status='paid', payment_id='pay_p6_test', order_status='delivered')
        fields.update(kwargs)
        return Order.objects.create(**fields)

    def test_inventory_decrement_and_restore_are_idempotent(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=2)
        self.assertTrue(deduct_order_stock(self.order))
        self.assertTrue(deduct_order_stock(self.order))
        self.variant.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(self.variant.stock, 6)
        self.assertEqual(self.product.stock, 6)
        self.assertEqual(InventoryLog.objects.filter(order=self.order, reason='sale').count(), 1)
        self.assertTrue(restore_order_stock(self.order, reason='cancelled_order'))
        self.assertFalse(restore_order_stock(self.order, reason='cancelled_order'))
        self.variant.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(self.product.stock, 8)

    def test_coupon_constraints_and_usage_count_only_after_redemption(self):
        self.assertIsNotNone(usable_offer('phase6', Decimal('100.00'), self.customer))
        self.assertIsNone(usable_offer('phase6', Decimal('20.00'), self.customer))
        self.order.total_amount = Decimal('180.00'); self.order.save()
        redemption = redeem_order_coupon(self.order)
        self.assertEqual(redemption.discount_amount, Decimal('20.00'))
        self.assertIsNone(usable_offer('phase6', Decimal('200.00'), self.customer))
        self.assertIsNone(redeem_order_coupon(self.order))

    def test_coupon_minimum_cap_dates_total_limit_user_limit_and_paid_redemption(self):
        today = timezone.localdate()
        offer = Offer.objects.create(code='LIMITS', title='Coupon boundaries', discount_type='percent',
            discount_value=Decimal('50.00'), min_order_amount=Decimal('100.00'), max_discount=Decimal('12.00'),
            usage_limit=2, per_user_limit=1, starts_at=today - timedelta(days=1), valid_until=today + timedelta(days=1), active=True)
        self.assertEqual(usable_offer('limits', Decimal('100.00'), self.customer), offer)
        self.assertIsNone(usable_offer('LIMITS', Decimal('99.99'), self.customer))
        self.assertEqual(offer.calculate_discount(Decimal('200.00')), Decimal('12.00'))

        offer.valid_until = today - timedelta(days=1)
        offer.save(update_fields=['valid_until'])
        self.assertIsNone(usable_offer('LIMITS', Decimal('200.00'), self.customer))
        offer.valid_until = today + timedelta(days=5)
        offer.starts_at = today + timedelta(days=1)
        offer.save(update_fields=['valid_until', 'starts_at'])
        self.assertIsNone(usable_offer('LIMITS', Decimal('200.00'), self.customer))
        offer.starts_at = today - timedelta(days=1)
        offer.save(update_fields=['starts_at'])

        pending_order = self.make_order(coupon_code=offer.code, coupon_offer=offer, payment_status='pending')
        self.assertIsNone(redeem_order_coupon(pending_order))
        self.assertFalse(CouponRedemption.objects.filter(order=pending_order).exists())
        paid_order = self.make_order(coupon_code=offer.code, coupon_offer=offer)
        self.assertIsNotNone(redeem_order_coupon(paid_order))
        self.assertIsNone(usable_offer('LIMITS', Decimal('200.00'), self.customer))

        second_customer = User.objects.create_user(username='limits-second', password='GoodPass!234')
        second_order = self.make_order(coupon_code=offer.code, coupon_offer=offer, user=second_customer)
        self.assertIsNotNone(usable_offer('LIMITS', Decimal('200.00'), second_customer))
        self.assertIsNotNone(redeem_order_coupon(second_order))
        third_customer = User.objects.create_user(username='limits-third', password='GoodPass!234')
        self.assertIsNone(usable_offer('LIMITS', Decimal('200.00'), third_customer))

        offer.valid_until = today - timedelta(days=1)
        offer.save(update_fields=['valid_until'])
        self.assertIsNone(usable_offer('LIMITS', Decimal('200.00'), third_customer))

    def test_returns_require_delivered_owner_and_valid_transition(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = request_return(order=self.order, customer=self.customer, order_item=item,
            request_type='exchange', reason='The size does not fit me.', exchange_size='L', exchange_color='Black')
        self.assertEqual(request.status, 'requested')
        with self.assertRaises(ValidationError):
            transition_return(request, target='received', user=None)
        request = transition_return(request, target='approved', user=None, note='Approved for inspection.')
        request = transition_return(request, target='pickup_scheduled', user=None)
        request = transition_return(request, target='received', user=None, restock=True)
        self.assertEqual(request.status, 'received')
        with self.assertRaises(ValidationError):
            transition_return(request, target='refunded', user=None)

    def test_return_window_and_order_ownership_are_enforced(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        with self.assertRaisesMessage(ValidationError, 'Only the customer'):
            request_return(order=self.order, customer=User.objects.create_user(username='other-customer'),
                order_item=item, request_type='return', reason='The item does not fit me.')
        Order.objects.filter(pk=self.order.pk).update(updated_at=timezone.now() - timedelta(days=8))
        self.order.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, 'window'):
            request_return(order=self.order, customer=self.customer, order_item=item,
                request_type='return', reason='The item does not fit me.')

    def test_customer_can_request_without_photo_and_my_orders_links_to_form(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        self.client.force_login(self.customer)
        account_response = self.client.get(reverse('account'))
        self.assertContains(account_response, 'REQUEST RETURN / EXCHANGE')
        response = self.client.post(reverse('customer_return_request', args=[self.order.order_id]), {
            'order_item_id': item.pk, 'request_type': 'return', 'reason': 'The item does not fit me well.',
        })
        self.assertEqual(response.status_code, 302)
        return_request = ReturnRequest.objects.get(order=self.order, order_item=item)
        self.assertIsNone(return_request.evidence_photo.name if return_request.evidence_photo else None)

    def test_return_transition_map_rests_stock_once_and_audits_each_change(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='return', reason='The item does not fit me.')
        with self.assertRaises(ValidationError):
            transition_return(request, target='received', user=None, restock=True)
        for target in ('approved', 'pickup_scheduled', 'received'):
            request = transition_return(request, target=target, user=None, note='Reviewed request.', restock=(target == 'received'))
        self.variant.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(self.variant.stock, 9)
        self.assertEqual(self.product.stock, 9)
        self.assertEqual(InventoryLog.objects.filter(order=self.order, reason='return').count(), 1)
        self.assertEqual(AuditLog.objects.filter(action='return_status_changed', object_id=str(request.pk)).count(), 3)
        with self.assertRaises(ValidationError):
            transition_return(request, target='received', user=None, restock=True)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 9)
        self.assertEqual(InventoryLog.objects.filter(order=self.order, reason='return').count(), 1)

    def test_reject_and_exchange_paths_are_valid_but_terminal(self):
        rejected = ReturnRequest.objects.create(order=self.order, customer=self.customer,
            request_type='return', reason='The item does not fit me.')
        with self.assertRaises(ValidationError):
            transition_return(rejected, target='rejected', user=None, note='')
        rejected = transition_return(rejected, target='rejected', user=None, note='Outside policy window.')
        self.assertEqual(rejected.status, 'rejected')

        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        ProductSizeStock.objects.create(product=self.product, size='L', color='Black', sku='P6-L-BLK', stock=2)
        Product.objects.filter(pk=self.product.pk).update(stock=10)
        exchange = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='exchange', reason='The item does not fit me.', exchange_size='L', exchange_color='Black')
        exchange = transition_return(exchange, target='approved', user=None)
        exchange = transition_return(exchange, target='pickup_scheduled', user=None)
        exchange = transition_return(exchange, target='received', user=None)
        exchange = transition_return(exchange, target='exchanged', user=None)
        self.assertEqual(exchange.status, 'exchanged')
        with self.assertRaises(ValidationError):
            transition_return(exchange, target='received', user=None)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_key', RAZORPAY_KEY_SECRET='test-secret')
    @patch('store.services.refunds._razorpay_api')
    def test_refund_is_capped_and_duplicate_request_reconciles_without_second_post(self, api):
        request = ReturnRequest.objects.create(order=self.order, customer=self.customer,
            request_type='return', reason='Refund for the complete paid order.', status='received')
        api.return_value = {'id': 'rfnd_idempotent', 'status': 'pending'}
        request = transition_return(request, target='refund_initiated', user=None)
        self.assertEqual(request.refund_amount, self.order.total_amount)
        self.assertEqual(api.call_count, 1)
        first_call = api.call_args
        self.assertEqual(first_call.args[:2], ('POST', f'payments/{self.order.payment_id}/refund'))
        self.assertEqual(first_call.args[2]['amount'], int(self.order.total_amount * 100))
        api.return_value = {'id': 'rfnd_idempotent', 'status': 'pending'}
        result = prepare_refund(request)
        self.assertEqual(result['id'], 'rfnd_idempotent')
        self.assertEqual(api.call_count, 2)
        self.assertEqual(api.call_args.args[:2], ('GET', 'refunds/rfnd_idempotent'))

        second_request = ReturnRequest.objects.create(order=self.order, customer=self.customer,
            request_type='return', reason='Additional request beyond captured amount.', status='received')
        with self.assertRaisesMessage(ValidationError, 'remaining paid balance'):
            prepare_refund(second_request)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_key', RAZORPAY_KEY_SECRET='test-secret')
    @patch('store.services.refunds._razorpay_api')
    def test_incomplete_refund_response_retries_with_same_idempotency_key(self, api):
        request = ReturnRequest.objects.create(order=self.order, customer=self.customer,
            request_type='return', reason='Refund response recovery test.', status='received')
        api.return_value = {}
        with self.assertRaises(ValidationError):
            prepare_refund(request)
        first_payload = api.call_args.args[2]
        first_key = first_payload['_idempotency_key']
        request.refresh_from_db()
        self.assertEqual(request.refund_attempts, 0)
        api.return_value = {}
        with self.assertRaises(ValidationError):
            prepare_refund(request)
        self.assertEqual(api.call_args.args[2]['_idempotency_key'], first_key)

    def test_customer_return_request_route_rejects_another_customers_order(self):
        other_customer = User.objects.create_user(username='another-order-owner', password='GoodPass!234')
        self.client.force_login(other_customer)
        response = self.client.post(reverse('customer_return_request', args=[self.order.order_id]), {
            'order_item_id': '1', 'request_type': 'return', 'reason': 'Please accept this return.',
        })
        self.assertEqual(response.status_code, 404)

    def test_customer_block_prevents_password_login_and_checkout(self):
        self.profile.is_blocked = True; self.profile.save(update_fields=['is_blocked'])
        response = self.client.post(reverse('customer_login'), {'username': self.customer.username, 'password': 'GoodPass!234'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, 'unable to sign in')
        self.client.force_login(self.customer)
        checkout_response = self.client.get(reverse('checkout'))
        self.assertEqual(checkout_response.status_code, 302)
        self.assertIn(reverse('customer_login'), checkout_response.url)
        self.assertFalse(checkout_response.wsgi_request.user.is_authenticated)

    def test_review_rules_allow_one_per_delivered_order_and_escape_text(self):
        OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        another_order = self.make_order(user=self.customer, order_status='delivered')
        OrderItem.objects.create(order=another_order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        self.client.force_login(self.customer)
        product_url = self.product.get_absolute_url()
        form_data = {'submit_review': '1', 'rating': '5', 'title': 'A verified review', 'body': '<script>alert(1)</script>'}
        first = self.client.post(product_url, form_data)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(ProductReview.objects.filter(product=self.product, user=self.customer).count(), 1)
        second = self.client.post(product_url, {**form_data, 'title': 'Another delivered order'})
        self.assertEqual(second.status_code, 302)
        self.assertEqual(ProductReview.objects.filter(product=self.product, user=self.customer).count(), 2)
        third = self.client.post(product_url, form_data)
        self.assertEqual(third.status_code, 200)
        ProductReview.objects.filter(product=self.product, user=self.customer).update(approved=True)
        detail = self.client.get(product_url)
        self.assertContains(detail, '&lt;script&gt;alert(1)&lt;/script&gt;', html=False)
        self.assertNotContains(detail, '<script>alert(1)</script>', html=False)

    def test_reviews_require_delivered_purchase_and_one_per_order(self):
        self.order.order_status = 'processing'; self.order.save(update_fields=['order_status'])
        OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        self.client.force_login(self.customer)
        response = self.client.get(self.product.get_absolute_url())
        self.assertFalse(response.context['can_review'])
        self.order.order_status = 'delivered'; self.order.save(update_fields=['order_status'])
        response = self.client.get(self.product.get_absolute_url())
        self.assertTrue(response.context['can_review'])
        ProductReview.objects.create(product=self.product, user=self.customer, order=self.order, rating=5, title='Great', body='Fits well.')
        response = self.client.get(self.product.get_absolute_url())
        self.assertFalse(response.context['can_review'])

    def test_inventory_staff_cannot_access_owner_coupon_management(self):
        group, _ = Group.objects.get_or_create(name='Inventory Staff')
        self.customer.is_staff = True; self.customer.save(update_fields=['is_staff']); self.customer.groups.add(group)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('seller_coupons')).status_code, 403)

    def test_phase6b_role_permissions_and_accounts_are_read_only(self):
        call_command('setup_seller_roles', stdout=io.StringIO())
        owner = Group.objects.get(name='Owner')
        manager = Group.objects.get(name='Manager')
        processor = Group.objects.get(name='Order Processor')
        accounts = Group.objects.get(name='Accounts')
        self.assertTrue(owner.permissions.filter(codename='change_offer').exists())
        for permission in ('change_offer', 'change_customerprofile', 'change_productreview', 'change_returnrequest'):
            self.assertTrue(manager.permissions.filter(codename=permission).exists())
        self.assertTrue(processor.permissions.filter(codename='change_returnrequest').exists())
        self.assertTrue(accounts.permissions.filter(codename='view_offer').exists())
        self.assertFalse(accounts.permissions.filter(codename='change_offer').exists())
        self.assertTrue(accounts.permissions.filter(codename='view_productreview').exists())
        self.assertFalse(accounts.permissions.filter(codename='change_productreview').exists())

        accounts_user = User.objects.create_user(username='read-only-accounts', password='GoodPass!234', is_staff=True)
        accounts_user.groups.add(accounts)
        self.client.force_login(accounts_user)
        for url_name in ('seller_coupons', 'seller_customers', 'seller_reviews', 'seller_returns'):
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
        coupons_page = self.client.get(reverse('seller_coupons'))
        self.assertNotContains(coupons_page, 'name="code"')
        blocked = self.client.post(reverse('seller_customer_toggle_block', args=[self.profile.pk]), {'blocked': 'true'})
        self.assertEqual(blocked.status_code, 403)

        processor_user = User.objects.create_user(username='return-processor', password='GoodPass!234', is_staff=True)
        processor_user.groups.add(processor)
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='return', reason='The item does not fit me.')
        self.client.force_login(processor_user)
        response = self.client.post(reverse('seller_return_update', args=[request.pk]), {'status': 'approved', 'seller_note': 'Approved after review.'})
        self.assertEqual(response.status_code, 302)
        request.refresh_from_db()
        request = transition_return(request, target='pickup_scheduled', user=processor_user)
        request = transition_return(request, target='received', user=processor_user)
        response = self.client.post(reverse('seller_return_update', args=[request.pk]), {'status': 'refund_initiated', 'seller_note': ''})
        self.assertEqual(response.status_code, 403)

    def test_owner_coupon_block_and_review_actions_are_audited(self):
        call_command('setup_seller_roles', stdout=io.StringIO())
        owner = User.objects.create_user(username='phase6-owner', password='GoodPass!234', is_staff=True)
        owner.groups.add(Group.objects.get(name='Owner'))
        device = TOTPDevice.objects.create(user=owner, name='test-owner-device', confirmed=True)
        self.client.force_login(owner)
        session = self.client.session
        session['otp_device_id'] = device.persistent_id
        session.save()

        coupon_response = self.client.post(reverse('seller_coupons'), {
            'code': 'OWNER10', 'title': 'Owner coupon', 'description': '', 'discount_type': 'percent',
            'discount_value': '10.00', 'min_order_amount': '100.00', 'max_discount': '50.00',
            'usage_limit': '10', 'per_user_limit': '1', 'starts_at': '', 'valid_until': '', 'active': 'on',
        })
        self.assertEqual(coupon_response.status_code, 302)
        self.assertTrue(AuditLog.objects.filter(action='coupon_created', actor=owner).exists())

        self.client.post(reverse('seller_customer_toggle_block', args=[self.profile.pk]), {'blocked': 'true'})
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_blocked)
        self.assertTrue(AuditLog.objects.filter(action='customer_blocked', actor=owner).exists())
        self.client.post(reverse('seller_customer_toggle_block', args=[self.profile.pk]), {'blocked': 'false'})
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_blocked)
        self.assertTrue(AuditLog.objects.filter(action='customer_unblocked', actor=owner).exists())

        review = ProductReview.objects.create(product=self.product, user=self.customer, order=self.order,
            rating=5, title='Pending', body='Verified review.')
        response = self.client.post(reverse('seller_review_moderate', args=[review.pk]), {'approved': 'true'})
        self.assertEqual(response.status_code, 302)
        review.refresh_from_db()
        self.assertTrue(review.approved)
        self.assertTrue(AuditLog.objects.filter(action='review_moderated', actor=owner, object_id=str(review.pk)).exists())

    def test_seller_inventory_and_customer_pages_render_for_permitted_roles(self):
        inventory_group, _ = Group.objects.get_or_create(name='Inventory Staff')
        inventory_permissions = Permission.objects.filter(codename__in=('view_product', 'view_productsizestock'))
        inventory_group.permissions.set(inventory_permissions)
        staff = User.objects.create_user(username='inventory-staff', password='GoodPass!234', is_staff=True)
        staff.groups.add(inventory_group)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse('seller_inventory')).status_code, 200)
        inventory_group.permissions.add(Permission.objects.get(codename='view_customerprofile'))
        self.client.force_login(staff)
        response = self.client.get(reverse('seller_customers'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.customer.username)

    @override_settings(RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET='')
    def test_unconfigured_razorpay_refund_remains_pending(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='return', reason='The item arrived damaged.')
        for target in ('approved', 'pickup_scheduled', 'received', 'refund_initiated'):
            request = transition_return(request, target=target, user=None)
        request.refresh_from_db()
        self.assertEqual(request.status, 'refund_initiated')
        self.assertEqual(request.gateway_refund_id, '')
        self.assertEqual(request.refund_amount, Decimal('90.00'))

    @override_settings(RAZORPAY_WEBHOOK_SECRET='phase6-webhook-secret', RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET='')
    def test_signed_refund_webhook_is_idempotent_and_completes_credit_workflow(self):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='return', reason='The item arrived damaged.')
        for target in ('approved', 'pickup_scheduled', 'received', 'refund_initiated'):
            request = transition_return(request, target=target, user=None)
        request.gateway_refund_id = 'rfnd_phase6'; request.save(update_fields=['gateway_refund_id'])
        payload = json.dumps({'event': 'refund.processed', 'payload': {'refund': {'entity': {
            'id': 'rfnd_phase6', 'payment_id': self.order.payment_id, 'status': 'processed', 'amount': 9000,
        }}}}).encode()
        signature = hmac.new(b'phase6-webhook-secret', payload, hashlib.sha256).hexdigest()
        headers = {'HTTP_X_RAZORPAY_SIGNATURE': signature, 'HTTP_X_RAZORPAY_EVENT_ID': 'evt_phase6_refund'}
        response = self.client.post(reverse('razorpay_webhook'), payload, content_type='application/json', **headers)
        self.assertEqual(response.status_code, 200)
        request.refresh_from_db(); self.assertEqual(request.status, 'refunded')
        first_log_count = AuditLog.objects.filter(object_type='ReturnRequest', object_id=str(request.pk), action='return_status_changed').count()
        duplicate = self.client.post(reverse('razorpay_webhook'), payload, content_type='application/json', **headers)
        self.assertEqual(duplicate.status_code, 200)
        request.refresh_from_db(); self.assertEqual(request.status, 'refunded')
        self.assertEqual(AuditLog.objects.filter(object_type='ReturnRequest', object_id=str(request.pk), action='return_status_changed').count(), first_log_count)

    @override_settings(RAZORPAY_WEBHOOK_SECRET='phase6-webhook-secret')
    def test_refund_webhook_rejects_bad_signature(self):
        response = self.client.post(reverse('razorpay_webhook'), b'{"event":"refund.processed"}',
            content_type='application/json', HTTP_X_RAZORPAY_SIGNATURE='invalid')
        self.assertEqual(response.status_code, 400)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_key', RAZORPAY_KEY_SECRET='test-secret')
    @patch('store.services.refunds._razorpay_api')
    def test_razorpay_refund_uses_documented_api_and_final_api_status(self, api):
        item = OrderItem.objects.create(order=self.order, product=self.product, product_name=self.product.name,
            size='M', color='Black', price=Decimal('100.00'), quantity=1)
        request = ReturnRequest.objects.create(order=self.order, order_item=item, customer=self.customer,
            request_type='return', reason='The item arrived damaged.', status='received')
        api.return_value = {'id': 'rfnd_phase6_api', 'status': 'pending'}
        request = transition_return(request, target='refund_initiated', user=None)
        self.assertEqual(request.status, 'refund_initiated')
        self.assertEqual(request.gateway_refund_id, 'rfnd_phase6_api')
        method, path, payload = api.call_args.args
        self.assertEqual((method, path), ('POST', f'payments/{self.order.payment_id}/refund'))
        self.assertEqual(payload['amount'], 9000)
        self.assertTrue(payload['_idempotency_key'].startswith(f'menvi-return-{request.pk}-'))
        api.return_value = {'id': 'rfnd_phase6_api', 'status': 'processed'}
        api.reset_mock()
        result = prepare_refund(request)
        self.assertEqual(result['status'], 'processed')
        api.assert_called_once_with('GET', 'refunds/rfnd_phase6_api')
        request = transition_return(request, target='refunded', user=None, gateway_verified=True)
        self.assertEqual(request.status, 'refunded')
