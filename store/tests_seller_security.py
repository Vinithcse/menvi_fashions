from unittest.mock import patch
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from store.models import AuditLog, SellerSecurityProfile

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class SellerSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('setup_seller_roles', verbosity=0)
        cls.roles = {g.name: g for g in Group.objects.filter(name__in=['Owner','Manager','Order Processor','Inventory Staff','Accounts'])}

    def make_staff(self, role, must_change=False):
        user = User.objects.create_user(username=f'test-{role}', password='LongPass!12345', is_staff=True)
        user.groups.add(self.roles[role])
        SellerSecurityProfile.objects.create(user=user, must_change_password=must_change, require_totp=role in {'Owner','Manager'})
        return user

    def test_customer_blocked_from_seller(self):
        self.client.force_login(User.objects.create_user('customer', password='LongPass!12345'))
        self.assertEqual(self.client.get(reverse('seller_dashboard')).status_code, 403)

    def test_roles_access_and_forbidden_owner_tools(self):
        for role in self.roles:
            user = self.make_staff(role)
            self.client.force_login(user)
            dashboard_status = self.client.get(reverse('seller_dashboard')).status_code
            self.assertEqual(dashboard_status, 403 if role == 'Inventory Staff' else (302 if role == 'Owner' else (302 if role == 'Manager' else 200)), role)
            if role == 'Manager':
                device = TOTPDevice.objects.create(user=user, name='MENVI Seller Hub', confirmed=True)
                session = self.client.session
                session['otp_device_id'] = device.persistent_id
                session.save()
            self.assertEqual(self.client.get(reverse('seller_staff')).status_code, 302 if role == 'Owner' else 403, role)
            self.client.logout()

    def test_axes_locks_after_five_failed_logins(self):
        for attempt in range(5):
            response = self.client.post(reverse('seller_login'), {'username':'nobody', 'password':'wrong'})
        self.assertEqual(response.status_code, 429)

    def test_forced_password_change_and_idle_session_timeout(self):
        user = self.make_staff('Inventory Staff', must_change=True)
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse('seller_dashboard')), reverse('seller_password_change'))
        SellerSecurityProfile.objects.filter(user=user).update(must_change_password=False)
        session = self.client.session
        session['seller_last_activity'] = (timezone.now() - timedelta(minutes=31)).timestamp()
        session.save()
        self.assertRedirects(self.client.get(reverse('seller_dashboard')), reverse('seller_login'))

    def test_owner_manager_redirect_to_setup(self):
        for role in ('Owner','Manager'):
            user = self.make_staff(role)
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse('seller_dashboard')), reverse('seller_totp_setup'))
            self.client.logout()

    def test_totp_then_backup_code_consumed(self):
        user = self.make_staff('Owner')
        device = TOTPDevice.objects.create(user=user, name='MENVI Seller Hub', confirmed=True)
        self.client.force_login(user)
        with patch.object(TOTPDevice, 'verify_token', return_value=True):
            self.assertEqual(self.client.post(reverse('seller_totp_verify'), {'token':'123456'}).status_code, 302)
        self.client.logout()
        static = StaticDevice.objects.create(user=user, name='MENVI recovery codes')
        StaticToken.objects.create(device=static, token='backup-token')
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse('seller_totp_verify'), {'token':'backup-token'}).status_code, 302)
        self.assertEqual(static.token_set.count(), 0)

    def test_audit_login_and_staff_actions(self):
        user = self.make_staff('Inventory Staff')
        self.client.post(reverse('seller_login'), {'username':user.username, 'password':'LongPass!12345'})
        self.assertTrue(AuditLog.objects.filter(action='seller_login').exists())
        owner = self.make_staff('Owner')
        device = TOTPDevice.objects.create(user=owner, name='MENVI Seller Hub', confirmed=True)
        self.client.force_login(owner)
        session = self.client.session
        session['otp_device_id'] = device.persistent_id
        session.save()
        self.client.post(reverse('seller_staff'), {'action':'create','username':'newstaff','email':'new@example.com','role':'Accounts'})
        self.assertTrue(AuditLog.objects.filter(action='seller_staff_created').exists())
        target = User.objects.get(username='newstaff')
        self.client.post(reverse('seller_staff'), {'action':'role','user_id':target.pk,'role':'Inventory Staff'})
        self.assertTrue(AuditLog.objects.filter(action='seller_staff_role').exists())

    def test_old_admin_path_missing_and_hidden_admin_requires_superuser(self):
        self.assertEqual(self.client.get('/admin/').status_code, 404)
        response = self.client.get('/menvi-control-room/')
        self.assertIn(response.status_code, (302, 403))
