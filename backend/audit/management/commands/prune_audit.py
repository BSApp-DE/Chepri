from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from audit.models import AuditEvent


class Command(BaseCommand):
    help = 'Delete audit events older than N days (the only deletion path for the audit log).'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=365)

    def handle(self, *args, days, **options):
        if days < 1:
            self.stderr.write('--days must be >= 1')
            return
        deleted = AuditEvent.objects.prune_before(timezone.now() - timedelta(days=days))
        self.stdout.write(f'Deleted {deleted} audit events older than {days} days.')
