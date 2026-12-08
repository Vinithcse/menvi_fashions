from decimal import Decimal

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from store.cart import Cart, valid_indian_pincode
from store.models import BusinessSettings, Category, Order, Product
from store.views import search_suggestions


class PincodeDeliveryTests(TestCase):
    def setUp(self):
        BusinessSettings.objects.create(
            delivery_days_min=3,
            delivery_days_max=4,
            free_delivery_all_pincodes=True,
        )

    def test_pin_validation_accepts_indian_pin_shape_and_rejects_invalid_values(self):
        self.assertTrue(valid_indian_pincode('600001'))
        for value in ('012345', '12345', '1234567', 'abcdef', '１２３４５６'):
            with self.subTest(value=value):
                self.assertFalse(valid_indian_pincode(value))

    def test_invalid_pin_check_is_rejected_and_valid_pin_is_saved_to_session(self):
        invalid = self.client.post(reverse('pincode_delivery_check'), {'pincode': '012345'})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()['status'], 'error')

        response = self.client.post(reverse('pincode_delivery_check'), {'pincode': '600001'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['serviceable'])
        self.assertEqual(response.json()['delivery_days_min'], 3)
        self.assertEqual(response.json()['delivery_days_max'], 4)
        self.assertEqual(response.json()['shipping_fee'], '0.00')
        self.assertFalse(response.json()['cod_available'])
        self.assertIn('COD unavailable', response.json()['message'])
        self.assertEqual(self.client.session.get('delivery_pincode'), '600001')

    def test_server_shipping_rule_uses_business_settings_not_a_client_fee(self):
        session = self.client.session
        session['delivery_pincode'] = '600001'
        session.save()
        request = RequestFactory().get('/cart/')
        request.session = self.client.session
        cart = Cart(request)
        self.assertEqual(cart.get_shipping_fee(pincode='600001'), Decimal('0.00'))

    def test_checkout_revalidates_pin_and_applies_server_shipping_policy_without_changing_cod(self):
        product = Product.objects.create(name='Delivery test tee', price=Decimal('399.00'), stock=2)
        session = self.client.session
        session['menvi_cart'] = {
            f'{product.pk}_M_obsidian-black': {
                'product_id': str(product.pk), 'size': 'M', 'color': 'Obsidian Black',
                'quantity': 1, 'price': '399.00',
            },
        }
        session.save()
        response = self.client.post(reverse('checkout'), {
            'full_name': 'Test Customer', 'email': '', 'phone': '9876543210',
            'address': '1 Main Road', 'landmark': '', 'city': 'Chennai',
            'state': 'Tamil Nadu', 'pincode': '600001', 'address_type': 'home',
            'payment_method': 'cod',
        })
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.shipping_fee, Decimal('0.00'))
        self.assertEqual(order.payment_method, 'cod')


class SearchSuggestionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.category = Category.objects.create(name='Graphic Tees')
        self.active_product = Product.objects.create(
            category=self.category, name='Midnight Graphic Tee', price=Decimal('399.00'), stock=2,
        )
        self.hidden_product = Product.objects.create(
            category=self.category, name='Hidden Graphic Tee', price=Decimal('399.00'), stock=2, available=False,
        )

    def test_suggestions_include_only_available_products_and_matching_categories(self):
        response = self.client.get(reverse('search_suggestions'), {'q': 'tee'})
        self.assertEqual(response.status_code, 200)
        results = response.json()['results']
        self.assertLessEqual(len(results), 6)
        self.assertTrue(any(item['label'] == self.active_product.name for item in results))
        self.assertFalse(any(item['label'] == self.hidden_product.name for item in results))
        self.assertTrue(any(item['kind'] == 'Category' and item['label'] == self.category.name for item in results))

    def test_suggestions_are_json_and_preserve_text_for_safe_dom_rendering(self):
        hostile_name = '<img src=x onerror=alert(1)>'
        Product.objects.create(name=hostile_name, price=Decimal('399.00'), stock=1)
        response = self.client.get(reverse('search_suggestions'), {'q': 'img'})
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn(hostile_name, [item['label'] for item in response.json()['results']])

    @override_settings(SEARCH_SUGGESTIONS_PER_MINUTE=2)
    def test_suggestions_are_rate_limited_per_ip(self):
        url = reverse('search_suggestions')
        self.assertEqual(self.client.get(url, {'q': 'te'}, REMOTE_ADDR='192.0.2.10').status_code, 200)
        self.assertEqual(self.client.get(url, {'q': 'te'}, REMOTE_ADDR='192.0.2.10').status_code, 200)
        limited = self.client.get(url, {'q': 'te'}, REMOTE_ADDR='192.0.2.10')
        self.assertEqual(limited.status_code, 429)

    def test_query_count_stays_flat_for_results(self):
        request = RequestFactory().get('/search/suggestions/', {'q': 'tee'})
        request.META['REMOTE_ADDR'] = '192.0.2.11'
        with self.assertNumQueries(2):
            response = search_suggestions(request)
        self.assertEqual(response.status_code, 200)
