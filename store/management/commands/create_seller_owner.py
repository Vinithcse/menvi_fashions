from getpass import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from store.models import SellerSecurityProfile


class Command(BaseCommand):
    help = 'Create the first staff Owner account (run setup_seller_roles first).'

    def handle(self, *args, **options):
        User = get_user_model()
        username = input('Owner username: ').strip()
        email = input('Owner email: ').strip()
        password = getpass('Temporary password (min 12 characters): ')
        if len(password) < 12 or not username or not email:
            raise CommandError('Username, email and a 12-character password are required.')
        if User.objects.filter(username=username).exists():
            raise CommandError('That username already exists; no changes were made.')
        user = User.objects.create_user(username=username, email=email, password=password, is_staff=True)
        user.groups.add(Group.objects.get(name='Owner'))
        SellerSecurityProfile.objects.create(user=user, must_change_password=True, require_totp=True)
        self.stdout.write(self.style.SUCCESS('Owner created; first login requires password change and TOTP setup.'))
