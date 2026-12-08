import hashlib
import hmac
from decimal import Decimal
from datetime import timedelta
import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Category,
    NewsletterSubscriber,
    Offer,
    Order,
    OrderItem,
    Product,
    ProductReview,
    ProductSizeStock,
)


@override_settings(SECURE_SSL_REDIRECT=False)
class StorefrontTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin_user = User.objects.create_superuser(
            username='adminuser', email='admin@menvi.test', password='adminpassword123'
        )
        self.category = Category.objects.create(
            name='Oversized Tees', description='Relaxed street cuts'
        )
        self.product = Product.objects.create(
            name='Menvi Black Street Tee',
            category=self.category,
            description='Heavy cotton street tee',
            gsm=240,
            fabric_details='100% cotton',
            fit_type='Oversized',
            price=Decimal('499.00'),
            original_price=Decimal('799.00'),
            stock=20,
            available=True,
            is_featured=True,
            badge='BESTSELLER',
        )
        for size, quantity in [('S', 4), ('M', 6), ('L', 5), ('XL', 3), ('XXL', 2)]:
            ProductSizeStock.objects.create(product=self.product, size=size, stock=quantity)
        self.color = self.product.color_list[0]
        self.offer = Offer.objects.create(
            code='WELCOME10', title='10% Off Welcome', discount_type='percent',
            discount_value=Decimal('10.00'), min_order_amount=Decimal('400.00'), active=True,
        )
        Offer.objects.create(
            code='ZENZEE20', title='Legacy streetwear offer', discount_type='percent',
            discount_value=Decimal('20.00'), active=True,
        )

    def add_to_cart(self, quantity=1, size='M'):
        return self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': size, 'color': self.color, 'quantity': quantity,
        })

    def checkout_data(self, payment_method='cod'):
        return {
            'full_name': 'Vinith Kumar',
            'email': 'vinith@test.com',
            'phone': '9876543210',
            'address': '12 Street Culture Lane',
            'city': 'Chennai',
            'state': 'Tamil Nadu',
            'pincode': '600001',
            'payment_method': payment_method,
        }

    def test_home_page_uses_menvi_brand_and_catalogue(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'MENVI')
        self.assertContains(response, self.product.name)
        self.assertContains(response, 'Shop by category')
        self.assertContains(response, self.category.name)
        self.assertContains(response, 'View all styles')
        self.assertNotContains(response, 'data-countdown-end')
        self.assertNotContains(response, 'ZENZEE')

    def test_home_quick_view_and_recently_viewed_only_return_active_products(self):
        hidden_product = Product.objects.create(
            name='Hidden Test Tee', category=self.category, price=Decimal('300.00'),
            stock=3, available=False,
        )
        quick_view = self.client.get(reverse('home_quick_view', args=[self.product.pk]))
        self.assertEqual(quick_view.status_code, 200)
        self.assertEqual(quick_view.json()['name'], self.product.name)
        self.assertEqual(self.client.get(reverse('home_quick_view', args=[hidden_product.pk])).status_code, 404)

        recent = self.client.get(reverse('home_recently_viewed'), {
            'ids': f'{hidden_product.pk},{self.product.pk},{hidden_product.pk},999999',
        })
        self.assertEqual(recent.status_code, 200)
        self.assertEqual([item['id'] for item in recent.json()['products']], [self.product.pk])

    def test_home_offer_countdown_requires_an_active_offer_end_date(self):
        response = self.client.get(reverse('home'))
        self.assertNotContains(response, 'data-countdown-end')
        self.offer.valid_until = timezone.localdate() + timedelta(days=3)
        self.offer.save(update_fields=['valid_until'])
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'data-countdown-end')

    def test_catalogue_search_filters_and_canonical_product_url(self):
        response = self.client.get(reverse('product_list'), {
            'category': self.category.slug, 'q': 'Black', 'size': 'M',
            'color': 'Obsidian', 'min_price': '400', 'max_price': '500',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, 'catalog-advanced-filters')
        self.assertContains(response, 'Sort')

        self.client.post(reverse('wishlist_toggle', args=[self.product.pk]), {'next': '/'})
        old_url = reverse('product_detail', args=[self.product.pk])
        response = self.client.get(old_url)
        self.assertRedirects(response, self.product.get_absolute_url(), status_code=301)

    def test_product_detail_shows_supplied_specs_and_size_stock(self):
        ProductSizeStock.objects.filter(product=self.product, size='M').update(
            chest_cm=Decimal('50.5'), length_cm=Decimal('72.0'),
            shoulder_cm=Decimal('48.0'), sleeve_cm=Decimal('20.0'),
        )
        response = self.client.get(self.product.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, 'mobile-purchase-bar')
        self.assertContains(response, 'Buy now')
        self.assertContains(response, 'Add to bag')
        self.assertContains(response, '240')
        self.assertContains(response, '100% cotton')
        self.assertContains(response, 'Oversized')
        self.assertContains(response, 'Size guide')
        self.assertContains(response, 'CHEST (CM)')
        self.assertContains(response, '50.5')

    def test_guest_wishlist_and_newsletter_require_consent(self):
        response = self.client.post(reverse('wishlist_toggle', args=[self.product.pk]), {
            'next': '/',
        })
        self.assertRedirects(response, '/')
        response = self.client.get(reverse('wishlist'))
        self.assertContains(response, self.product.name)

        self.client.post(reverse('newsletter_subscribe'), {'email': 'reader@example.com'})
        self.assertFalse(NewsletterSubscriber.objects.exists())
        self.client.post(reverse('newsletter_subscribe'), {
            'email': 'Reader@Example.com', 'consent': 'on',
        })
        self.assertTrue(NewsletterSubscriber.objects.filter(email='reader@example.com').exists())

    def test_newsletter_rejects_invalid_email_and_limits_attempts(self):
        invalid = self.client.post(reverse('newsletter_subscribe'), {
            'email': 'not-an-email', 'consent': 'on',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest', REMOTE_ADDR='192.0.2.17')
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(NewsletterSubscriber.objects.exists())

        token = f'newsletter-test-{uuid.uuid4().hex}'
        cache_key = f'menvi:newsletter:subscribe:{token}'
        cache.delete(cache_key)
        with patch('store.views._otp_request_ip_hash', return_value=token):
            for attempt in range(5):
                response = self.client.post(reverse('newsletter_subscribe'), {
                    'email': 'limited@example.com', 'consent': 'on',
                }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(response.status_code, 200, f'Attempt {attempt + 1} should be accepted.')
            limited = self.client.post(reverse('newsletter_subscribe'), {
                'email': 'limited@example.com', 'consent': 'on',
            }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(limited.status_code, 429)
        cache.delete(cache_key)

    def test_home_quick_add_rejects_invalid_and_out_of_stock_sizes(self):
        invalid = self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': 'INVALID', 'color': self.color, 'quantity': 1,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertNotEqual(invalid.status_code, 200)
        self.assertEqual(self.client.session.get('menvi_cart', {}), {})

        ProductSizeStock.objects.filter(product=self.product, size='M').update(stock=0)
        out_of_stock = self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': 'M', 'color': self.color, 'quantity': 1,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(out_of_stock.status_code, 400)
        self.assertEqual(out_of_stock.json()['status'], 'error')
        self.assertEqual(self.client.session.get('menvi_cart', {}), {})

    def test_cart_uses_current_database_price_and_validates_variant(self):
        response = self.add_to_cart(quantity=2)
        self.assertEqual(response.status_code, 302)
        self.product.price = Decimal('599.00')
        self.product.save(update_fields=['price'])
        response = self.client.get(reverse('cart_detail'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '1198')

        response = self.client.post(reverse('cart_update_quantity'), {
            'product_id': self.product.pk, 'size': 'M', 'color': self.color, 'action': 'dec',
        })
        self.assertEqual(response.status_code, 302)
        invalid = self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': 'M', 'color': 'Not a real colour', 'quantity': 1,
        })
        self.assertEqual(invalid.status_code, 302)

    def test_cart_coupon_and_quantity_controls(self):
        self.add_to_cart(quantity=2)
        self.assertNotContains(self.client.get(reverse('cart_detail')), 'ZENZEE20')
        legacy_response = self.client.post(reverse('apply_coupon'), {'code': 'ZENZEE20'})
        self.assertEqual(legacy_response.status_code, 302)
        self.assertContains(self.client.get(reverse('cart_detail')), 'ZENZEE20 applied')
        self.client.post(reverse('remove_coupon'))
        response = self.client.post(reverse('apply_coupon'), {'code': 'WELCOME10'})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse('cart_detail'))
        self.assertContains(response, 'WELCOME10')

        response = self.client.post(reverse('cart_update_quantity'), {
            'product_id': self.product.pk, 'size': 'M', 'color': self.color, 'action': 'inc',
        })
        self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse('cart_remove', args=[self.product.pk, 'M']), {
            'color': self.color,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session.get('menvi_cart'), {})

    def test_guest_cod_checkout_confirms_order_and_decrements_stock(self):
        self.add_to_cart()
        response = self.client.post(reverse('checkout'), self.checkout_data('cod'))
        self.assertRedirects(response, reverse('order_success', args=[Order.objects.get().order_id]))
        order = Order.objects.get()
        self.assertTrue(order.order_id.startswith('MENVI-'))
        self.assertEqual(order.payment_status, 'pending')
        self.assertEqual(order.order_status, 'placed')
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 19)
        self.assertEqual(ProductSizeStock.objects.get(product=self.product, size='M').stock, 5)

        response = self.client.get(reverse('order_success', args=[order.order_id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, order.order_id)
        self.assertEqual(self.client.get(reverse('cart_detail')).context['cart'].__len__(), 0)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_key', RAZORPAY_KEY_SECRET='test-secret')
    @patch('store.views.razorpay_request')
    def test_online_payment_requires_provider_capture_and_signature(self, gateway_request):
        self.add_to_cart()
        gateway_request.return_value = {'id': 'gateway-order-123'}
        response = self.client.post(reverse('checkout'), self.checkout_data('online'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your payment is handled securely by Razorpay.')
        order = Order.objects.get()
        self.assertEqual(order.gateway_order_id, 'gateway-order-123')
        gateway_request.assert_called_once()
        self.assertEqual(order.payment_status, 'pending')
        starting_stock = ProductSizeStock.objects.get(product=self.product, size='M').stock

        body = {
            'razorpay_order_id': order.gateway_order_id,
            'razorpay_payment_id': 'payment-123',
            'razorpay_signature': 'invalid',
        }
        response = self.client.post(reverse('verify_payment'), body)
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'pending')
        self.assertEqual(ProductSizeStock.objects.get(product=self.product, size='M').stock, starting_stock)

        body['razorpay_signature'] = hmac.new(
            b'test-secret', b'gateway-order-123|payment-123', hashlib.sha256,
        ).hexdigest()
        gateway_request.return_value = {
            'id': 'payment-123', 'order_id': 'gateway-order-123', 'status': 'authorized',
            'amount': int(order.total_amount * 100),
        }
        response = self.client.post(reverse('verify_payment'), body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Order.objects.get().payment_status, 'pending')

        gateway_request.return_value['status'] = 'captured'
        response = self.client.post(reverse('verify_payment'), body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'success')
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(order.order_status, 'payment_confirmed')
        self.assertEqual(ProductSizeStock.objects.get(product=self.product, size='M').stock, starting_stock - 1)
        self.assertEqual(self.client.get(reverse('order_success', args=[order.order_id])).status_code, 200)

    def test_guest_order_confirmation_is_session_bound(self):
        order = Order.objects.create(
            order_id='MENVI-TEST-PRIVATE', full_name='Guest', phone='9876543210',
            address='Street', city='Chennai', state='Tamil Nadu', pincode='600001',
            subtotal=Decimal('499.00'), total_amount=Decimal('499.00'),
        )
        self.assertEqual(self.client.get(reverse('order_success', args=[order.order_id])).status_code, 404)

    def test_reviews_require_verified_purchase_and_wait_for_moderation(self):
        customer = User.objects.create_user(username='buyer', password='SecurePass#2026')
        review_body = '<script>alert("x")</script> A verified order review.'
        response = self.client.post(self.product.get_absolute_url(), {
            'submit_review': '1', 'rating': 5, 'title': 'Great', 'body': review_body,
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ProductReview.objects.exists())

        order = Order.objects.create(
            order_id='MENVI-TEST-PAID', user=customer, full_name='Buyer', email='buyer@example.com',
            phone='9876543210', address='Street', city='Chennai', state='Tamil Nadu', pincode='600001',
            subtotal=Decimal('499.00'), total_amount=Decimal('499.00'), payment_status='paid', order_status='delivered',
        )
        OrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name, size='M',
            price=self.product.price, quantity=1,
        )
        self.client.force_login(customer)
        response = self.client.post(self.product.get_absolute_url(), {
            'submit_review': '1', 'rating': 5, 'title': 'Great', 'body': review_body,
        })
        self.assertRedirects(response, self.product.get_absolute_url())
        review = ProductReview.objects.get()
        self.assertFalse(review.approved)
        self.assertEqual(review.order, order)
        self.assertNotContains(self.client.get(reverse('home')), 'A verified order review.')
        review.approved = True
        review.save(update_fields=['approved'])
        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, review_body)
        self.assertNotContains(home_response, '<script>alert("x")</script>', html=False)

    def test_information_pages_robots_and_sitemap(self):
        for slug in ['about', 'contact', 'faq', 'shipping', 'returns', 'cancellation', 'privacy', 'terms']:
            self.assertEqual(self.client.get(reverse('information_page', args=[slug])).status_code, 200)
        contact = self.client.get(reverse('information_page', args=['contact']))
        self.assertContains(contact, '8668008959')
        self.assertContains(contact, 'menvifashions@gmail.com')
        self.assertContains(self.client.get(reverse('robots')), 'sitemap.xml')
        self.assertEqual(self.client.get(reverse('sitemap')).status_code, 200)

    def test_customer_account_and_staff_separation(self):
        customer = User.objects.create_user(
            username='arjundev', email='arjun@street.com', password='StreetWear#2026',
            first_name='Arjun', last_name='Dev',
        )
        self.client.force_login(customer)
        response = self.client.get(reverse('account'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Arjun')

        response = self.client.get(reverse('manage_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith('/manage/login/'))

        order = Order.objects.create(
            order_id='MENVI-TEST-ACCOUNT', user=customer, full_name='Arjun Dev', email='arjun@street.com',
            phone='9999999999', address='Street 1, Flat 4', city='Mumbai', state='Maharashtra',
            pincode='400001', subtotal=Decimal('499.00'), total_amount=Decimal('499.00'),
            payment_method='online', payment_status='paid', order_status='processing',
        )
        response = self.client.get(reverse('customer_order_detail', args=[order.order_id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, order.order_id)
        response = self.client.post(reverse('customer_logout'))
        self.assertEqual(response.status_code, 302)

    def test_admin_dashboard_catalogue_inventory_and_offers(self):
        self.assertEqual(self.client.get(reverse('manage_dashboard')).status_code, 302)
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse('manage_dashboard')).status_code, 200)
        self.assertContains(self.client.get(reverse('manage_products')), self.product.name)

        new_product = {
            'name': 'Acid Wash Hoodie', 'category': self.category.pk,
            'description': 'Heavy fleece drop', 'price': '899.00', 'original_price': '1299.00',
            'stock_s': 5, 'stock_m': 10, 'stock_l': 10, 'stock_xl': 5, 'stock_xxl': 2,
            'available': True,
        }
        response = self.client.post(reverse('add_product'), new_product)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Product.objects.filter(name='Acid Wash Hoodie').exists())

        response = self.client.post(reverse('manage_stock'), {
            'product_id': self.product.pk,
            f'stock_{self.product.pk}_S': 15,
            f'stock_{self.product.pk}_M': 20,
            f'stock_{self.product.pk}_L': 15,
            f'stock_{self.product.pk}_XL': 10,
            f'stock_{self.product.pk}_XXL': 5,
        })
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 65)

        self.assertContains(self.client.get(reverse('manage_offers')), 'WELCOME10')
        response = self.client.post(reverse('manage_offers'), {
            'action': 'create', 'code': 'SPECIAL25', 'title': 'Special 25% Off',
            'discount_type': 'percent', 'discount_value': '25.00', 'min_order_amount': '999.00',
            'active': True,
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Offer.objects.filter(code='SPECIAL25').exists())
