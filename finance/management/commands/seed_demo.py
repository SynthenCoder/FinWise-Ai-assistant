"""Create a demo user with the sample transactions:  python manage.py seed_demo [username] [password]"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from finance.views import load_sample_data


class Command(BaseCommand):
    help = "Create (or refresh) a demo user loaded with the synthetic sample transactions."

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?", default="demo")
        parser.add_argument("password", nargs="?", default="demo-pass-1234")

    def handle(self, *args, **opts):
        User = get_user_model()
        user, created = User.objects.get_or_create(username=opts["username"])
        if created:
            user.set_password(opts["password"])
            user.save()
        count = load_sample_data(user, replace=True)
        self.stdout.write(self.style.SUCCESS(
            f"{'Created' if created else 'Refreshed'} user '{user.username}' with {count} transactions."))
