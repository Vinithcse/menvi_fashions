import hashlib
import hmac
import io
import secrets
from contextlib import redirect_stdout
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from store.forms import PhoneLoginForm
from store.models import CustomerProfile, OTPVerification
from store.services.sms import _normalize_indian_phone, send_sms


class SMSServiceTests(SimpleTestCase):
    def test_phone_normalization_accepts_valid_indian_numbers(self):
        self.assertEqual(_normalize_indian_phone('9876543210'), '9876543210')
        self.assertEqual(_normalize_indian_phone('+91 9876543210'), '9876543210')
        self.assertEqual(_normalize_indian_phone('+91-9876543210'), '9876543210')

    def test_phone_normalization_rejects_invalid_numbers(self):
        for phone in ('5876543210', '1234567890', '987654321', '+9198765432100', 'abc9876543210', '09876543210'):
            with self.subTest(phone=phone):
                self.assertEqual(_normalize_indian_phone(phone), '')

    @override_settings(
        SMS_TEST_MODE=False,
        SMS_PROVIDER='fast2sms',
        SMS_SENDER_ID='MENVI',
        SMS_ENTITY_ID='entity-configured',
        SMS_TEMPLATE_IDS={'otp': 'template-configured'},
        SMS_TIMEOUT=4,
    )
    @patch('store.services.sms.requests.post')
    def test_fast2sms_provider_is_mocked_and_uses_approved_dlt_fields(self, mocked_post):
        test_secret = secrets.token_urlsafe(32)
        mocked_response = Mock(ok=True, status_code=200)
        mocked_response.json.return_value = {'return': True, 'request_id': 'request-123'}
        mocked_post.return_value = mocked_response
        with override_settings(SMS_API_KEY=test_secret):
            self.assertTrue(send_sms('+91 9876543210', 'otp', {'code': '123456'}))
        self.assertEqual(mocked_post.call_count, 1)
        args, kwargs = mocked_post.call_args
        self.assertEqual(args[0], 'https://www.fast2sms.com/dev/bulkV2')
        self.assertEqual(kwargs['headers']['Authorization'], test_secret)
        self.assertEqual(kwargs['json'], {
            'route': 'dlt', 'sender_id': 'MENVI', 'message': 'template-configured',
            'variables_values': '123456', 'numbers': '9876543210',
        })
        self.assertEqual(kwargs['timeout'], 4)

    @override_settings(
        SMS_TEST_MODE=False,
        SMS_PROVIDER='fast2sms',
        SMS_API_KEY='',
        SMS_SENDER_ID='',
        SMS_ENTITY_ID='',
        SMS_TEMPLATE_IDS={},
    )
    def test_unconfigured_provider_logs_skip_without_phone_or_otp(self):
        with self.assertLogs('store.services.sms', level='INFO') as captured:
            self.assertFalse(send_sms('9876543210', 'otp', {'code': '123456'}))
        output = '\n'.join(captured.output)
        self.assertIn('WhatsApp skipped', output)
        self.assertNotIn('9876543210', output)
        self.assertNotIn('123456', output)

    def test_test_mode_prints_only_redacted_metadata(self):
        with override_settings(SMS_TEST_MODE=True), patch('builtins.print') as mocked_print:
            self.assertFalse(send_sms('9876543210', 'otp', {'code': '123456'}))
        output = str(mocked_print.call_args)
        self.assertIn('WhatsApp skipped', output)
        self.assertNotIn('9876543210', output)
        self.assertNotIn('123456', output)


@override_settings(SECURE_SSL_REDIRECT=False, SMS_TEST_MODE=False, DEBUG=False)
class CustomerPhoneLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def post_phone(self, phone='9876543210', **extra):
        return self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'request_otp', 'phone': phone, **extra,
        })

    def create_user(self, username='customer-one', phone='9876543210', blocked=False, password='Existing#Password1'):
        user = User.objects.create_user(
            username=username, email='customer@example.com', password=password, first_name='Customer',
        )
        profile = CustomerProfile.objects.create(user=user, phone=phone, is_blocked=blocked)
        return user, profile

    def create_challenge(self, phone='9876543210', code='123456', created_at=None, attempts=0):
        challenge = OTPVerification.objects.create(
            phone=phone, otp_hash=make_password(code), attempts=attempts,
        )
        if created_at:
            OTPVerification.objects.filter(pk=challenge.pk).update(created_at=created_at)
            challenge.refresh_from_db()
        return challenge

    def set_pending(self, challenge, phone='9876543210', next_url=''):
        session = self.client.session
        session['pending_customer_login'] = {
            'phone': phone,
            'challenge_id': challenge.pk,
            'next': next_url,
        }
        session.save()

    @patch('store.views.send_whatsapp_otp', return_value=True)
    def test_fourth_send_in_ten_minutes_is_limited_per_ip(self, mocked_send):
        phones = ('9876543210', '9876543211', '9876543212', '9876543213')
        for phone in phones[:3]:
            response = self.post_phone(phone, REMOTE_ADDR='192.0.2.71')
            self.assertEqual(response.status_code, 302)
        response = self.post_phone(phones[3], REMOTE_ADDR='192.0.2.71')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Too many code requests')
        self.assertEqual(mocked_send.call_count, 3)
        self.assertEqual(OTPVerification.objects.count(), 3)

    @patch('store.views.send_whatsapp_otp', return_value=True)
    def test_fourth_send_in_ten_minutes_is_limited_per_phone(self, mocked_send):
        for last_octet in (81, 82, 83):
            response = self.post_phone(REMOTE_ADDR=f'192.0.2.{last_octet}')
            self.assertEqual(response.status_code, 302)
        response = self.post_phone(REMOTE_ADDR='192.0.2.84')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Too many code requests')
        self.assertEqual(mocked_send.call_count, 3)
        self.assertEqual(OTPVerification.objects.count(), 3)

    def test_phone_validation_accepts_and_rejects_indian_mobile_numbers(self):
        for phone in ('9876543210', '+91 9876543210', '6123456789'):
            with self.subTest(phone=phone):
                self.assertTrue(PhoneLoginForm(data={'phone': phone}).is_valid())
        for phone in ('5876543210', '1234567890', '987654321', '09876543210', 'abcdefghij'):
            with self.subTest(phone=phone):
                self.assertFalse(PhoneLoginForm(data={'phone': phone}).is_valid())

    @patch('store.views.send_whatsapp_otp', return_value=True)
    def test_otp_is_six_digits_hashed_and_never_in_response_or_session(self, mocked_send):
        response = self.post_phone()
        self.assertEqual(response.status_code, 302)
        code = mocked_send.call_args.args[2]['code']
        challenge = OTPVerification.objects.get()
        self.assertEqual(len(code), 6)
        self.assertNotEqual(challenge.otp_hash, code)
        self.assertNotIn(code, response.content.decode())
        self.assertNotIn(code, str(self.client.session.get('pending_customer_login')))
        expected_ip_hash = hmac.new(settings.SECRET_KEY.encode(), b'127.0.0.1', hashlib.sha256).hexdigest()
        self.assertEqual(challenge.request_ip_hash, expected_ip_hash)
        self.assertEqual(len(challenge.request_ip_hash), 64)

        page = self.client.get(reverse('customer_login'))
        self.assertContains(page, '+91 98••••••10')
        self.assertNotContains(page, '9876543210')
        self.assertNotContains(page, code)

    def test_valid_otp_logs_in_existing_customer(self):
        user, _profile = self.create_user()
        challenge = self.create_challenge()
        self.set_pending(challenge)
        response = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(response, reverse('account'), fetch_redirect_response=False)
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))
        challenge.refresh_from_db()
        self.assertTrue(challenge.is_verified)

    def test_expired_otp_fails(self):
        challenge = self.create_challenge(created_at=timezone.now() - timedelta(minutes=6))
        self.set_pending(challenge)
        response = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(response, reverse('customer_login'), fetch_redirect_response=False)
        self.assertFalse(self.client.session.get('pending_customer_login'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_verified_otp_cannot_be_reused(self):
        user, _profile = self.create_user()
        challenge = self.create_challenge()
        self.set_pending(challenge)
        first = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(first, reverse('account'), fetch_redirect_response=False)
        challenge.refresh_from_db()
        self.assertTrue(challenge.is_verified)
        second = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(second, reverse('customer_login'), fetch_redirect_response=False)
        self.assertEqual(User.objects.filter(pk=user.pk).count(), 1)

    def test_sixth_wrong_attempt_is_rejected_and_otp_stays_locked(self):
        challenge = self.create_challenge()
        self.set_pending(challenge)
        for attempt in range(5):
            response = self.client.post(reverse('customer_login'), {
                'mode': 'phone', 'action': 'verify_otp', 'otp_code': '000000',
            })
            self.assertEqual(response.status_code, 200, f'Wrong attempt {attempt + 1} should show a retry screen.')
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 5)
        sixth = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '000000',
        })
        self.assertRedirects(sixth, reverse('customer_login'), fetch_redirect_response=False)
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 5)
        self.assertFalse(self.client.session.get('pending_customer_login'))
        self.assertFalse(User.objects.filter(username='9876543210').exists())

    def test_new_customer_is_created_only_after_otp_and_name_step(self):
        challenge = self.create_challenge()
        self.set_pending(challenge)
        verified = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(verified, reverse('customer_login'), fetch_redirect_response=False)
        self.assertFalse(CustomerProfile.objects.filter(phone='9876543210').exists())
        self.assertContains(self.client.get(reverse('customer_login')), 'Set up your account')

        finished = self.client.post(reverse('customer_login'), {
            'mode': 'profile', 'action': 'complete_profile', 'name': 'Asha Menvi', 'email': '',
        })
        self.assertRedirects(finished, reverse('account'), fetch_redirect_response=False)
        profile = CustomerProfile.objects.select_related('user').get(phone='9876543210')
        self.assertEqual(profile.user.first_name, 'Asha')
        self.assertEqual(profile.user.last_name, 'Menvi')
        self.assertEqual(str(self.client.session['_auth_user_id']), str(profile.user_id))
        self.assertNotEqual(profile.user.username, '9876543210')

    def test_existing_unverified_profile_for_phone_is_reused_after_otp(self):
        user, _profile = self.create_user()
        challenge = self.create_challenge()
        self.set_pending(challenge)
        response = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(response, reverse('account'), fetch_redirect_response=False)
        self.assertEqual(CustomerProfile.objects.filter(phone='9876543210').count(), 1)
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))

    def test_blocked_customer_cannot_log_in_with_valid_otp(self):
        user, profile = self.create_user(blocked=True)
        challenge = self.create_challenge()
        self.set_pending(challenge)
        response = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(response, reverse('customer_login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        profile.refresh_from_db()
        self.assertTrue(profile.is_blocked)
        self.assertEqual(User.objects.filter(pk=user.pk).count(), 1)

    def test_open_redirect_next_is_rejected_after_otp_login(self):
        user, _profile = self.create_user()
        challenge = self.create_challenge()
        self.set_pending(challenge, next_url='https://attacker.example/collect')
        response = self.client.post(reverse('customer_login'), {
            'mode': 'phone', 'action': 'verify_otp', 'otp_code': '123456',
        })
        self.assertRedirects(response, reverse('account'), fetch_redirect_response=False)
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))

    def test_email_password_login_still_works_by_email(self):
        user = User.objects.create_user(
            username='legacy-email-user', email='reader@example.com',
            password='Email#Password987', first_name='Reader',
        )
        response = self.client.post(reverse('customer_login'), {
            'mode': 'email', 'action': 'email_login',
            'username': 'reader@example.com', 'password': 'Email#Password987',
        })
        self.assertRedirects(response, reverse('account'), fetch_redirect_response=False)
        self.assertEqual(str(self.client.session['_auth_user_id']), str(user.pk))

    @patch('store.views.send_whatsapp_otp', return_value=False)
    @patch('store.views.secrets.randbelow', return_value=123456)
    def test_debug_prints_local_code_but_response_does_not(self, mocked_randbelow, mocked_send):
        output = io.StringIO()
        with override_settings(DEBUG=True), redirect_stdout(output):
            response = self.post_phone()
        self.assertEqual(response.status_code, 302)
        self.assertIn('WhatsApp skipped', output.getvalue())
        self.assertIn('123456', output.getvalue())
        self.assertNotIn('123456', response.content.decode())
        self.assertNotIn('9876543210', output.getvalue())
        mocked_send.assert_called_once()
        mocked_randbelow.assert_called_once_with(1000000)

    @patch('store.services.sms.requests.post', side_effect=requests.Timeout)
    @patch('store.views.secrets.randbelow', return_value=123456)
    def test_provider_failure_never_logs_or_returns_code_or_api_key(self, mocked_randbelow, mocked_post):
        test_secret = secrets.token_urlsafe(32)
        sms_settings = {
            'DEBUG': False,
            'SMS_TEST_MODE': False,
            'SMS_API_KEY': test_secret,
            'SMS_PROVIDER': 'fast2sms',
            'SMS_SENDER_ID': 'MENVI',
            'SMS_ENTITY_ID': 'entity-configured',
            'SMS_TEMPLATE_IDS': {'otp': 'template-configured'},
            'SMS_TIMEOUT': 3,
        }
        with override_settings(**sms_settings):
            with self.assertLogs('store.services.sms', level='WARNING') as captured:
                output = io.StringIO()
                with redirect_stdout(output):
                    response = self.post_phone()
        log_text = '\n'.join(captured.output)
        response_text = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(test_secret, log_text)
        self.assertNotIn(test_secret, response_text)
        self.assertNotIn('123456', log_text)
        self.assertNotIn('123456', response_text)
        self.assertIn('WhatsApp skipped', output.getvalue())
        self.assertNotIn('123456', output.getvalue())
        self.assertNotIn('9876543210', log_text)
        self.assertEqual(mocked_post.call_count, 1)
        mocked_randbelow.assert_called_once_with(1000000)

    def test_register_route_is_an_alias_for_phone_first_login(self):
        response = self.client.get(reverse('customer_register'))
        self.assertRedirects(response, reverse('customer_login'), fetch_redirect_response=False)

