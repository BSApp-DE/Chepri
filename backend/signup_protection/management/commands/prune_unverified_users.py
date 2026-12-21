import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from signup_protection.cleanup import prune

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Delete abandoned self-registrations that never verified their e-mail address.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=int,
            default=None,
            help='minimum age in hours (default: SIGNUP_UNVERIFIED_MAX_AGE_HOURS)',
        )
        parser.add_argument('--loop', action='store_true', help='keep running')
        parser.add_argument('--interval', type=int, default=3600, help='seconds between runs (--loop)')

    def handle(self, *args, **opts):
        hours = opts['hours'] or settings.SIGNUP_UNVERIFIED_MAX_AGE_HOURS
        while True:
            if opts['loop']:  # long-running worker: drop stale/broken DB connections between runs
                close_old_connections()
            try:
                count = prune(hours)
            except Exception:
                if not opts['loop']:
                    raise
                logger.exception('Pruning unverified users failed, retrying')
                count = 0
            if count or not opts['loop']:
                self.stdout.write(f'{count} unverified account(s) deleted')
            if not opts['loop']:
                return
            time.sleep(max(60, opts['interval']))
