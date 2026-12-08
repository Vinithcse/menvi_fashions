import secrets

from django.core.management.base import BaseCommand, CommandError

from store.services.sms import _normalize_indian_phone, send_sms


class Command(BaseCommand):
    help = 'Send one Fast2SMS DLT OTP-template test to the supplied Indian mobile number.'

    def add_arguments(self, parser):
        parser.add_argument('--to', required=True, help='Destination Indian mobile number.')

    def handle(self, *args, **options):
        phone = _normalize_indian_phone(options['to'])
        if not phone:
            raise CommandError('Enter a valid Indian mobile number; no SMS was sent.')

        code = f'{secrets.randbelow(1000000):06d}'
        if not send_sms(phone, 'otp', {'code': code}):
            raise CommandError('Test SMS was not sent. Check provider, DLT template configuration and test mode.')
        self.stdout.write(self.style.SUCCESS('Fast2SMS accepted the test message. Delivery is not confirmed by this response.'))
