from django.core.management.base import BaseCommand

from oidc.token_hardening import prune


class Command(BaseCommand):
    help = 'Empty expired refresh grace responses and delete rotated-token records past the refresh lifetime.'

    def handle(self, *args, **options):
        self.stdout.write(f'Deleted {prune()} rotated refresh token records.')
