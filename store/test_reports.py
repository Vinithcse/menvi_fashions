from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse

from store.models import (AuditLog, CreditNote, Invoice, InvoiceItem, Order,
    SellerSecurityProfile)
from store.seller_reports import (_bounds, _fy_month, _reconciliation_rows,
    _safe_csv, _sales_rows)

User = get_user_model()
INDIA = ZoneInfo('Asia/Kolkata')


@override_settings(SECURE_SSL_REDIRECT=False, AXES_ENABLED=False)
class SellerReportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        call_command('setup_seller_roles', verbosity=0)

    def staff(self, role):
        user = User.objects.create_user(username=f'{role.lower().replace(" ", "_")}{User.objects.count()}', password='Testing!23456', is_staff=True)
        user.groups.add(Group.objects.get(name=role))
        SellerSecurityProfile.objects.create(user=user, must_change_password=False)
        return user

    def order(self, *, status='payment_confirmed', payment='paid', total='100.00', payment_id='pay_x', created=None, suffix=None):
        created = created or datetime(2026, 4, 1, 10, tzinfo=INDIA)
        order = Order.objects.create(
            order_id=f'RPT-{suffix or Order.objects.count()+1}', full_name='Report Buyer', email='buyer@example.com',
            phone='8668008959', address='1 Street', city='Chennai', state='Tamil Nadu', pincode='600001',
            subtotal=Decimal('100.00'), discount_amount=Decimal('0.00'), shipping_fee=Decimal('0.00'),
            total_amount=Decimal(total), payment_status=payment, order_status=status, payment_id=payment_id,
            created_at=created,
        )
        Order.objects.filter(pk=order.pk).update(created_at=created)
        return order

    def test_sales_exclude_failed_and_cancelled(self):
        self.order(suffix='paid')
        self.order(status='payment_failed', payment='failed', suffix='failed')
        self.order(status='cancelled', suffix='cancelled')
        rows = _sales_rows(date(2026, 4, 1), date(2026, 4, 1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['orders'], 1)
        self.assertEqual(rows[0]['net_sales'], Decimal('100.00'))

    def test_gst_credit_notes_are_subtracted_to_the_paisa(self):
        order = self.order()
        invoice = Invoice.objects.create(order=order, invoice_number='T/2026/1', financial_year='2026-27', sequence_number=1,
            invoice_date=datetime(2026, 4, 1, 10, tzinfo=INDIA), grand_total=Decimal('100.00'), taxable_value=Decimal('80.00'),
            cgst_amount=Decimal('10.00'), sgst_amount=Decimal('10.00'), igst_amount=Decimal('0.00'))
        InvoiceItem.objects.create(invoice=invoice, product_name='Test Tee', quantity=1,
            unit_price=Decimal('100.00'), taxable_value=Decimal('80.00'), gst_rate=Decimal('25.00'),
            cgst_amount=Decimal('10.00'), sgst_amount=Decimal('10.00'), igst_amount=Decimal('0.00'))
        CreditNote.objects.create(invoice=invoice, credit_note_number='T/CN/2026/1', issued_at=datetime(2026, 4, 2, tzinfo=INDIA),
            total_amount=Decimal('10.00'), taxable_value=Decimal('8.00'), cgst_amount=Decimal('1.00'), sgst_amount=Decimal('1.00'), igst_amount=Decimal('0.00'))
        rows = _gst_invoice_rows_for_test(date(2026, 4, 1), date(2026, 4, 2))
        self.assertEqual(sum((row['taxable_value'] for row in rows), Decimal('0.00')), Decimal('72.00'))
        self.assertEqual(sum((row['cgst'] + row['sgst'] + row['igst'] + row['taxable_value'] for row in rows), Decimal('0.00')), Decimal('90.00'))
        self.assertEqual(sum((row['document_total'] for row in rows), Decimal('0.00')), Decimal('90.00'))
        rate = _gst_rates_for_test(date(2026, 4, 1), date(2026, 4, 2))[0]
        self.assertEqual(rate['taxable_value'], Decimal('72.00'))
        self.assertEqual(rate['cgst'] + rate['sgst'] + rate['igst'] + rate['taxable_value'], Decimal('90.00'))

    def test_financial_year_and_india_date_boundaries(self):
        self.assertEqual(_fy_month(datetime(2026, 3, 31, 18, 29, tzinfo=ZoneInfo('UTC'))), ('2025-26', '2026-03'))
        self.assertEqual(_fy_month(datetime(2026, 4, 1, 0, 0, tzinfo=INDIA)), ('2026-27', '2026-04'))
        start, end = _bounds(date(2026, 3, 31), date(2026, 4, 1))
        self.assertEqual(start.astimezone(INDIA).date(), date(2026, 3, 31))
        self.assertEqual(end.astimezone(INDIA).date(), date(2026, 4, 2))

    def test_reconciliation_flags_stored_mismatch_types(self):
        self.order(status='placed', suffix='paid_pending')
        self.order(status='payment_confirmed', total='115.00', payment_id='', suffix='missing_id')
        flags = {row['order_id']: row['flags'] for row in _reconciliation_rows(date(2026, 4, 1), date(2026, 4, 1))}
        self.assertIn('paid_not_confirmed', flags['RPT-paid_pending'])
        self.assertIn('confirmed_without_gateway_record', flags['RPT-missing_id'])
        self.assertIn('stored_order_total_mismatch', flags['RPT-missing_id'])

    def test_formula_injection_cells_are_neutralized(self):
        for value in ('=1+1', '+SUM(A1:A2)', '-cmd|x', '@formula'):
            self.assertTrue(_safe_csv(value).startswith("'"))
        self.assertEqual(_safe_csv('MENVI'), 'MENVI')

    def test_sales_query_count_stays_flat_as_orders_grow(self):
        for _ in range(3): self.order()
        with CaptureQueriesContext(connection) as small:
            _sales_rows(date(2026, 4, 1), date(2026, 4, 1))
        for _ in range(8): self.order()
        with CaptureQueriesContext(connection) as large:
            _sales_rows(date(2026, 4, 1), date(2026, 4, 1))
        self.assertEqual(len(small), len(large))

    def test_role_scope_and_customers_are_enforced(self):
        user = self.staff('Inventory Staff'); self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('seller_reports') + '?report=stock').status_code, 200)
        self.assertEqual(self.client.get(reverse('seller_reports') + '?report=sales_daily').status_code, 403)
        processor = self.staff('Order Processor'); self.client.force_login(processor)
        self.assertEqual(self.client.get(reverse('seller_reports') + '?report=stock').status_code, 200)
        self.assertEqual(self.client.get(reverse('seller_reports') + '?report=returns').status_code, 403)
        accounts = self.staff('Accounts'); self.client.force_login(accounts)
        self.assertEqual(self.client.get(reverse('seller_reports') + '?report=sales_daily').status_code, 200)
        for role in ('Manager', 'Owner'):
            manager = self.staff(role)
            from django_otp.plugins.otp_totp.models import TOTPDevice
            device = TOTPDevice.objects.create(user=manager, name='reports', confirmed=True)
            self.client.force_login(manager)
            session = self.client.session; session['otp_device_id'] = device.persistent_id; session.save()
            self.assertEqual(self.client.get(reverse('seller_reports') + '?report=returns').status_code, 200)
        customer = User.objects.create_user(username='customer_report', password='Testing!23456')
        self.client.force_login(customer)
        self.assertEqual(self.client.get(reverse('seller_reports')).status_code, 302)

    def test_exports_and_export_audit(self):
        self.order()
        user = self.staff('Accounts'); self.client.force_login(user)
        url = reverse('seller_reports') + '?report=sales_daily&start=2026-04-01&end=2026-04-01&format=csv'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertTrue(b'net_sales' in b''.join(response.streaming_content))
        event = AuditLog.objects.get(actor=user, action='seller_report_exported')
        self.assertEqual(event.changes['after']['format'], 'csv')
        self.assertEqual(event.changes['after']['report'], 'sales_daily')

    def test_excel_and_pdf_responses_are_non_empty(self):
        user = self.staff('Accounts'); self.client.force_login(user)
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            self.skipTest('Install the new openpyxl requirement to exercise Excel export.')
        response = self.client.get(reverse('seller_reports') + '?report=sales_daily&format=xlsx')
        self.assertEqual(response['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertTrue(response.content)
        with patch('store.seller_reports.render_pdf', return_value=b'%PDF-test'):
            response = self.client.get(reverse('seller_reports') + '?report=sales_daily&format=pdf')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content)
        self.assertEqual(AuditLog.objects.filter(actor=user, action='seller_report_exported').count(), 3)


def _gst_invoice_rows_for_test(start, end):
    from store.seller_reports import _gst_invoice_rows
    return _gst_invoice_rows(start, end)


def _gst_rates_for_test(start, end):
    from store.seller_reports import _gst_rate_rows
    return _gst_rate_rows(start, end)
