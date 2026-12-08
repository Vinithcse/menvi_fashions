from datetime import datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice

from store.models import BusinessSettings, Invoice, InvoiceItem, Order, OrderItem, SellerSecurityProfile
from store.services.invoices import amount_in_words, generate_credit_note, generate_invoice

User = get_user_model()
IST = ZoneInfo('Asia/Kolkata')


@override_settings(SECURE_SSL_REDIRECT=False, AXES_ENABLED=False)
class InvoiceAndPrintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('setup_seller_roles', verbosity=0)
        cls.roles = {group.name: group for group in Group.objects.filter(name__in=(
            'Owner', 'Manager', 'Order Processor', 'Inventory Staff', 'Accounts'
        ))}
        cls.business = BusinessSettings.objects.create(
            legal_name='MENVI FASHIONS TEST',
            address='Test business address, Chennai',
            gstin='33ABCDE1234F1Z5',
            pan='ABCDE1234F',
            state_name='Tamil Nadu',
            state_code='33',
            default_hsn_code='610910',
            default_gst_rate=Decimal('18.00'),
            invoice_terms='Retain this invoice for your records.',
        )

    def make_order(self, *, order_id='MF-DOC-1', state='Tamil Nadu', paid=True,
                   discount='100.00', shipping='50.00', items=None, status=None,
                   user=None, method='online'):
        items = items or [('Heavy tee', 'SKU-TEE-M', 'M', 'Black', '1000.00', 1)]
        subtotal = sum((Decimal(row[4]) * row[5] for row in items), Decimal('0.00'))
        total = subtotal - Decimal(discount) + Decimal(shipping)
        order = Order.objects.create(
            order_id=order_id,
            user=user,
            full_name='Test Customer',
            email='customer@example.test',
            phone='9000000000',
            address='12 Test Street',
            city='Chennai',
            state=state,
            pincode='600001',
            subtotal=subtotal,
            discount_amount=Decimal(discount),
            coupon_code='TEST10' if Decimal(discount) else '',
            shipping_fee=Decimal(shipping),
            total_amount=total,
            payment_method=method,
            payment_status='paid' if paid else 'pending',
            order_status=status or ('payment_confirmed' if paid else 'placed'),
        )
        for name, sku, size, color, price, quantity in items:
            OrderItem.objects.create(
                order=order, product_name=name, sku=sku, size=size, color=color,
                price=Decimal(price), quantity=quantity,
            )
        return order

    def make_staff(self, role):
        user = User.objects.create_user(username=f'doc-{role.lower().replace(" ", "-")}-{uuid4().hex[:8]}', password='StrongPassword#123', is_staff=True)
        user.groups.add(self.roles[role])
        SellerSecurityProfile.objects.create(user=user, must_change_password=False, require_totp=role in {'Owner', 'Manager'})
        self.client.force_login(user)
        if role in {'Owner', 'Manager'}:
            self.mark_otp_verified(user)
        return user

    def mark_otp_verified(self, user):
        device = TOTPDevice.objects.create(user=user, name='MENVI test authenticator', confirmed=True)
        session = self.client.session
        session['otp_device_id'] = device.persistent_id
        session.save()

    def test_invoice_numbers_repeat_safely_and_restart_for_new_financial_year(self):
        first = self.make_order(discount='0.00', shipping='0.00')
        issued = datetime(2026, 4, 1, 1, 0, tzinfo=IST)
        one = generate_invoice(first, None, now=issued)
        again = generate_invoice(first, None, now=issued)
        self.assertEqual(one.pk, again.pk)
        self.assertEqual(one.invoice_number, 'MENVI/2026-27/000001')

        second = self.make_order(order_id='MF-DOC-2', discount='0.00', shipping='0.00')
        two = generate_invoice(second, None, now=issued)
        self.assertEqual(two.invoice_number, 'MENVI/2026-27/000002')

        next_year = self.make_order(order_id='MF-DOC-3', discount='0.00', shipping='0.00')
        three = generate_invoice(next_year, None, now=datetime(2027, 4, 1, 1, 0, tzinfo=IST))
        self.assertEqual(three.invoice_number, 'MENVI/2027-28/000001')

    def test_gst_inclusive_coupon_shipping_and_same_or_interstate_tax(self):
        same_state = self.make_order()
        invoice = generate_invoice(same_state, None)
        row = invoice.items.get()
        self.assertEqual(row.discount_amount, Decimal('100.00'))
        self.assertEqual(row.taxable_value, Decimal('762.71'))
        self.assertEqual(row.cgst_amount, Decimal('68.65'))
        self.assertEqual(row.sgst_amount, Decimal('68.64'))
        self.assertEqual(invoice.order_snapshot['shipping']['taxable_value'], '42.37')
        self.assertEqual(invoice.grand_total, same_state.total_amount)
        self.assertEqual(invoice.grand_total, Decimal('950.00'))
        self.assertIn('ancillary supply', invoice.order_snapshot['shipping']['tax_treatment'])

        interstate = self.make_order(order_id='MF-DOC-INTER', state='Karnataka')
        remote = generate_invoice(interstate, None)
        self.assertEqual(remote.cgst_amount, Decimal('0.00'))
        self.assertEqual(remote.sgst_amount, Decimal('0.00'))
        self.assertGreater(remote.igst_amount, Decimal('0.00'))
        self.assertEqual(remote.grand_total, Decimal('950.00'))
        self.assertEqual(
            remote.taxable_value + remote.igst_amount,
            remote.grand_total,
        )

    def test_invoice_snapshot_is_frozen_when_product_price_changes(self):
        from store.models import Product
        product = Product.objects.create(name='Snapshot tee', price=Decimal('1000.00'), stock=5)
        order = self.make_order(discount='0.00', shipping='0.00')
        line = order.items.get()
        line.product = product
        line.save(update_fields=['product'])
        invoice = generate_invoice(order, None)
        product.price = Decimal('2999.00')
        product.save(update_fields=['price'])
        frozen = InvoiceItem.objects.get(invoice=invoice)
        self.assertEqual(frozen.unit_price, Decimal('1000.00'))
        self.assertEqual(invoice.order_snapshot['items'][0]['unit_price'], '1000.00')

    def test_unpaid_order_cannot_get_invoice_and_does_not_consume_sequence(self):
        unpaid = self.make_order(order_id='MF-DOC-UNPAID', paid=False)
        with self.assertRaises(ValidationError):
            generate_invoice(unpaid, None)
        broken = self.make_order(order_id='MF-DOC-BROKEN', discount='0.00', shipping='0.00')
        broken.total_amount += Decimal('1.00')
        broken.save(update_fields=['total_amount'])
        with self.assertRaises(ValidationError):
            generate_invoice(broken, None)
        paid = self.make_order(order_id='MF-DOC-AFTER-FAIL', discount='0.00', shipping='0.00')
        invoice = generate_invoice(paid, None)
        self.assertEqual(invoice.sequence_number, 1)

    def test_credit_note_uses_separate_financial_year_series(self):
        first_order = self.make_order(order_id='MF-CN-1', discount='0.00', shipping='0.00')
        first_invoice = generate_invoice(first_order, None)
        first_order.payment_status = 'refunded'
        first_order.order_status = 'refunded'
        first_order.save(update_fields=['payment_status', 'order_status'])
        first = generate_credit_note(first_invoice, None, amount=Decimal('50.00'))
        self.assertEqual(first.credit_note_number, 'MENVI/CN/2026-27/000001')

        second_order = self.make_order(order_id='MF-CN-2', discount='0.00', shipping='0.00')
        second_invoice = generate_invoice(second_order, None)
        second_order.payment_status = 'refunded'
        second_order.order_status = 'refunded'
        second_order.save(update_fields=['payment_status', 'order_status'])
        second = generate_credit_note(second_invoice, None, amount=Decimal('50.00'))
        self.assertEqual(second.credit_note_number, 'MENVI/CN/2026-27/000002')

    def test_customer_invoice_download_is_owner_only_and_requires_paid_invoice(self):
        customer = User.objects.create_user(username='invoice-customer', password='StrongPassword#123')
        other = User.objects.create_user(username='invoice-other', password='StrongPassword#123')
        order = self.make_order(user=customer, discount='0.00', shipping='0.00')
        invoice = generate_invoice(order, None)
        unpaid = self.make_order(order_id='MF-DOC-CUSTOMER-UNPAID', user=customer, paid=False, discount='0.00', shipping='0.00')
        url = reverse('customer_invoice_pdf', args=[order.order_id])
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(customer)
        self.assertEqual(self.client.get(reverse('customer_invoice_pdf', args=[unpaid.order_id])).status_code, 404)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertGreater(len(response.content), 100)

    def test_invoice_view_permission_by_seller_role(self):
        order = self.make_order(discount='0.00', shipping='0.00')
        invoice = generate_invoice(order, None)
        url = reverse('seller_invoice_print', args=[invoice.pk])
        for role in ('Owner', 'Manager', 'Order Processor', 'Accounts'):
            self.client.logout()
            user = self.make_staff(role)
            self.assertTrue(user.has_perm('store.view_invoice'), role)
            self.assertEqual(user.has_perm('store.change_order'), role != 'Accounts', role)
            self.assertEqual(user.has_perm('store.change_invoice'), role != 'Accounts', role)
            self.assertEqual(self.client.get(url).status_code, 200, role)
        self.client.logout()
        inventory = self.make_staff('Inventory Staff')
        self.assertFalse(inventory.has_perm('store.view_invoice'))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        owner = self.make_staff('Owner')
        self.assertTrue(owner.has_perm('store.view_invoice'))
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_packing_slip_is_available_to_order_processor_only(self):
        order = self.make_order(discount='0.00', shipping='0.00')
        url = reverse('seller_packing_slip', args=[order.order_id])
        self.make_staff('Order Processor')
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        self.make_staff('Accounts')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.make_staff('Inventory Staff')
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_amount_in_words_uses_indian_grouping_and_paise(self):
        self.assertEqual(amount_in_words(Decimal('1234567.89')), 'Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven Rupees and Eighty Nine Paise Only')
        self.assertEqual(amount_in_words(Decimal('0.00')), 'Zero Rupees Only')

    def test_bulk_invoice_print_reports_unpaid_orders(self):
        from store.services.invoices import generate_invoice
        paid = self.make_order(order_id='MF-BULK-PAID', discount='0.00', shipping='0.00')
        unpaid = self.make_order(order_id='MF-BULK-UNPAID', paid=False, discount='0.00', shipping='0.00')
        processor = self.make_staff('Order Processor')
        response = self.client.post(reverse('seller_order_bulk'), {
            'action': 'print_invoices',
            'order_ids': [paid.pk, unpaid.pk],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['X-Print-Included-Count'], '1')
        self.assertEqual(response['X-Print-Skipped-Count'], '1')
        self.assertTrue(Invoice.objects.filter(order=paid).exists())
        self.assertFalse(Invoice.objects.filter(order=unpaid).exists())
        self.assertTrue(processor.is_staff)

    def test_pdf_response_is_a_nonempty_pdf(self):
        order = self.make_order(discount='0.00', shipping='0.00')
        invoice = generate_invoice(order, None)
        self.client.force_login(self.make_staff('Accounts'))
        response = self.client.get(reverse('seller_invoice_pdf', args=[invoice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertGreater(len(response.content), 100)
