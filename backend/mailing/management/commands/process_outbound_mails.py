import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from mailing.outbox import process_due, prune

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Deliver pending outbound e-mails (retries included).'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true', help='keep running')
        parser.add_argument('--interval', type=int, default=10, help='seconds between runs (--loop)')

    def handle(self, *args, **opts):
        while True:
            close_old_connections()
            try:
                done = process_due()
            except Exception:
                if not opts['loop']:
                    raise
                logger.exception('Mail outbox run failed, retrying')
                done = 0
            if done:
                self.stdout.write(f'{done} mail attempt(s)')
            if not opts['loop']:
                prune()
                return
            time.sleep(max(5, opts['interval']))
