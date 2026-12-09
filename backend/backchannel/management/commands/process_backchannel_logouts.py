import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from backchannel.service import process_due, prune

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Deliver pending OIDC back-channel logout tokens (retries included).'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true', help='keep running')
        parser.add_argument('--interval', type=int, default=30, help='seconds between runs (--loop)')

    def handle(self, *args, **opts):
        while True:
            # No request cycle here: drop broken/expired connections (e.g. after a DB restart)
            close_old_connections()
            try:
                done = process_due()
            except Exception:
                if not opts['loop']:
                    raise
                # The loop is started once by entrypoint.sh and must survive a DB outage
                logger.exception('Back-channel logout run failed, retrying')
                done = 0
            if done:
                self.stdout.write(f'{done} delivery attempt(s)')
            if not opts['loop']:
                prune()
                return
            time.sleep(max(5, opts['interval']))
