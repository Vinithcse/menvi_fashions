from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from decimal import Decimal
from .models import Category, Product, ProductSizeStock, Offer, Order, OrderItem


class StoreEndToEndTests(TestCase):
    def setUp(self):
        self.client = Client()
        
        # Staff user for admin management
        self.admin_user = User.objects.create_superuser(
            username='adminuser',
            email='admin@menvi.com',
            password='adminpassword123'
        )

        # Category
        self.category = Category.objects.create(
            name='Oversized Tees',
            description='Relaxed street cuts'
        )

        # Product
        self.product = Product.objects.create(
            name='Menvi Black Street Tee',
            category=self.category,
            description='240 GSM heavy cotton',
            price=Decimal('499.00'),
            original_price=Decimal('799.00'),
            stock=20,
            available=True,
            is_featured=True,
            badge='BESTSELLER'
        )

        # Sizes
        for sz, qty in [('S', 4), ('M', 6), ('L', 5), ('XL', 3), ('XXL', 2)]:
            ProductSizeStock.objects.create(product=self.product, size=sz, stock=qty)

        # Offer
        self.offer = Offer.objects.create(
            code='WELCOME10',
            title='10% Off Welcome',
            discount_type='percent',
            discount_value=Decimal('10.00'),
            min_order_amount=Decimal('400.00'),
            active=True
        )

    def test_home_page_renders(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ZENZEE')
        self.assertContains(response, 'Menvi Black Street Tee')

    def test_product_list_and_search(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')

        # Filter by category
        response = self.client.get(f"{reverse('product_list')}?category={self.category.slug}")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')

        # Search
        response = self.client.get(f"{reverse('product_list')}?q=Black")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')

    def test_product_detail_page(self):
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')
        self.assertContains(response, '499')
        self.assertContains(response, '240 GSM')

    def test_cart_workflow(self):
        # 1. Add to cart
        response = self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': 'M',
            'quantity': 2,
        })
        self.assertEqual(response.status_code, 302)

        # 2. View cart
        response = self.client.get(reverse('cart_detail'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')
        self.assertContains(response, '998')  # 499 * 2

        # 3. Apply coupon
        response = self.client.post(reverse('apply_coupon'), {'code': 'WELCOME10'})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse('cart_detail'))
        self.assertContains(response, 'WELCOME10')

        # 4. Update quantity
        response = self.client.post(reverse('cart_update_quantity'), {
            'product_id': self.product.id,
            'size': 'M',
            'action': 'dec',
        })
        self.assertEqual(response.status_code, 302)

    def test_checkout_and_online_payment_flow(self):
        # Add product to cart
        self.client.post(reverse('cart_add', args=[self.product.pk]), {
            'size': 'M',
            'quantity': 1,
        })

        # Submit checkout for online payment
        checkout_data = {
            'full_name': 'Vinith Kumar',
            'email': 'vinith@test.com',
            'phone': '9876543210',
            'address': '12 Street Culture Lane',
            'city': 'Chennai',
            'state': 'Tamil Nadu',
            'pincode': '600001',
            'payment_method': 'online',
        }
        response = self.client.post(reverse('checkout'), checkout_data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ZENZEE ONLINE CHECKOUT')

        order = Order.objects.first()
        self.assertIsNotNone(order)
        self.assertEqual(order.payment_method, 'online')
        self.assertEqual(order.payment_status, 'pending')

        # Simulate online payment verification callback
        initial_stock = self.product.stock
        size_m_stock = ProductSizeStock.objects.get(product=self.product, size='M').stock

        verify_res = self.client.post(reverse('verify_payment'), {
            'order_id': order.order_id,
            'payment_id': 'PAY-ONLINE-987123',
            'status': 'success',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        
        self.assertEqual(verify_res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(order.order_status, 'processing')

        # Stock should be decremented
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, initial_stock - 1)
        self.assertEqual(ProductSizeStock.objects.get(product=self.product, size='M').stock, size_m_stock - 1)

        # Order confirmation page
        response = self.client.get(reverse('order_success', args=[order.order_id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Order Placed Successfully!')
        self.assertContains(response, order.order_id)

    def test_admin_dashboard_and_management(self):
        # Without login -> redirected to login
        response = self.client.get(reverse('manage_dashboard'))
        self.assertEqual(response.status_code, 302)

        # Login as admin
        self.client.login(username='adminuser', password='adminpassword123')

        # Dashboard
        response = self.client.get(reverse('manage_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Dashboard Overview')

        # Products list
        response = self.client.get(reverse('manage_products'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Menvi Black Street Tee')

        # Add Product
        new_prod_data = {
            'name': 'Acid Wash Hoodie',
            'category': self.category.id,
            'description': 'Heavy fleece drop',
            'price': '899.00',
            'original_price': '1299.00',
            'stock_s': 5,
            'stock_m': 10,
            'stock_l': 10,
            'stock_xl': 5,
            'stock_xxl': 2,
            'available': True,
        }
        add_res = self.client.post(reverse('add_product'), new_prod_data)
        self.assertEqual(add_res.status_code, 302)
        self.assertTrue(Product.objects.filter(name='Acid Wash Hoodie').exists())

        # Stock management view
        response = self.client.get(reverse('manage_stock'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Stock &amp; Inventory Management')

        # Update stock
        update_res = self.client.post(reverse('manage_stock'), {
            'product_id': self.product.id,
            f'stock_{self.product.id}_S': 15,
            f'stock_{self.product.id}_M': 20,
            f'stock_{self.product.id}_L': 15,
            f'stock_{self.product.id}_XL': 10,
            f'stock_{self.product.id}_XXL': 5,
        })
        self.assertEqual(update_res.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 65)

        # Offers management
        response = self.client.get(reverse('manage_offers'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'WELCOME10')

        # Create new offer
        offer_data = {
            'action': 'create',
            'code': 'SPECIAL25',
            'title': 'Special 25% Off',
            'discount_type': 'percent',
            'discount_value': '25.00',
            'min_order_amount': '999.00',
            'active': True,
        }
        res_offer = self.client.post(reverse('manage_offers'), offer_data)
        self.assertEqual(res_offer.status_code, 302)
        self.assertTrue(Offer.objects.filter(code='SPECIAL25').exists())

    def test_customer_account_and_separation_from_admin(self):
        # 1. Customer registration
        reg_data = {
            'first_name': 'Arjun',
            'last_name': 'Dev',
            'email': 'arjun@street.com',
            'username': 'arjundev',
            'password1': 'StreetWear#2026',
            'password2': 'StreetWear#2026',
        }
        res = self.client.post(reverse('customer_register'), reg_data)
        self.assertEqual(res.status_code, 302)
        
        customer = User.objects.get(username='arjundev')
        self.assertFalse(customer.is_staff)
        self.assertFalse(customer.is_superuser)

        # 2. Customer accesses their account order history
        res = self.client.get(reverse('account'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Arjun')
        self.assertContains(res, 'Order History')

        # 3. Customer attempts to access staff admin dashboard -> blocked & redirected to staff login
        res = self.client.get(reverse('manage_dashboard'))
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.url.startswith('/manage/login/'))

        # 4. Create an order for this customer and verify it shows in their history
        order = Order.objects.create(
            order_id='ZEN-TEST-999',
            user=customer,
            full_name='Arjun Dev',
            email='arjun@street.com',
            phone='9999999999',
            address='Street 1, Flat 4',
            city='Mumbai',
            state='Maharashtra',
            pincode='400001',
            subtotal=Decimal('499.00'),
            total_amount=Decimal('499.00'),
            payment_method='online',
            payment_status='paid',
            order_status='processing'
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name='Menvi Black Street Tee',
            size='L',
            price=Decimal('499.00'),
            quantity=1
        )

        res = self.client.get(reverse('account'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'ZEN-TEST-999')
        self.assertContains(res, 'PROCESSING')

        # View order invoice detail
        res_detail = self.client.get(reverse('customer_order_detail', args=[order.order_id]))
        self.assertEqual(res_detail.status_code, 200)
        self.assertContains(res_detail, 'ZEN-TEST-999')

        # 5. Customer logout
        res_logout = self.client.get(reverse('customer_logout'))
        self.assertEqual(res_logout.status_code, 302)

        # 6. Customer login
        res_login = self.client.post(reverse('customer_login'), {
            'username': 'arjundev',
            'password': 'StreetWear#2026',
        })
        self.assertEqual(res_login.status_code, 302)
