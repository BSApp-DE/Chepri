"""Asynchronous e-mail delivery through a DB outbox (Issue #38).

``service.send`` renders the mail and stores it encrypted (``enqueue``); delivery happens in a
background thread right after the request's transaction committed (``kick``) and, for retries,
in ``manage.py process_outbound_mails --loop``. Several workers are safe (claim per row).
"""

import base64
import hashlib
import json
import logging
import smtplib
import threading
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from audit.models import AuditEvent
from audit.service import record

from .models import OutboundMail

log = logging.getLogger('chepri.mailing')

BACKOFF_SECONDS = [10, 30, 120, 600]  # delay after failed attempt 1..4
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
CLAIM_SECONDS = 120  # a claimed mail is invisible to other workers for this long
PERMANENT_ERRORS = (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)


def _fernet() -> Fernet:
    digest = hashlib.sha256(b'chepri-outbound-mail:' + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def max_age() -> timedelta:
    return timedelta(seconds=int(getattr(settings, 'MAIL_MAX_AGE_SECONDS', 3600)))


def enqueue(msg) -> OutboundMail:
    """Store a rendered ``ChepriMail`` and schedule its first delivery attempt after commit."""
    data = {
        'subject': msg.subject,
        'body': msg.body,
        'html': msg.html,
        'from': msg.from_email,
        'to': list(msg.to),
    }
    domains = sorted({a.rsplit('@', 1)[-1].lower() for a in msg.to if '@' in a})
    row = OutboundMail.objects.create(
        payload=_fernet().encrypt(json.dumps(data).encode()).decode(),
        recipient_domain=','.join(domains)[:255],
    )
    kick()
    return row


def _load(row: OutboundMail):
    from .service import ChepriMail

    data = json.loads(_fernet().decrypt(row.payload.encode()))
    msg = ChepriMail(data['subject'], data['body'], data['from'], data['to'])
    msg.html = data['html']
    return msg


def kick() -> None:
    """First attempt right after the request's transaction committed; never blocks the request."""
    if not getattr(settings, 'MAIL_INLINE_WORKER', True):
        return

    def run():
        try:
            process_due()
        except Exception:
            log.exception('mail worker failed')
        finally:
            connection.close()

    transaction.on_commit(lambda: threading.Thread(target=run, daemon=True).start())


def _give_up(row: OutboundMail, reason: str) -> None:
    OutboundMail.objects.filter(pk=row.pk).update(
        status=OutboundMail.Status.FAILED, payload='', last_error=reason[:200]
    )
    log.warning('mail %s to %s given up: %s', row.pk, row.recipient_domain, reason)
    record(
        AuditEvent.Type.MAIL_DELIVERY_FAILED,
        None,
        reason=reason,
        recipient_domain=row.recipient_domain,
        attempts=row.attempts,
    )


def _attempt(row: OutboundMail) -> None:
    attempts = row.attempts + 1
    row.attempts = attempts
    try:
        msg = _load(row)
        msg.send()
    except Exception as exc:
        reason = type(exc).__name__
        if isinstance(exc, PERMANENT_ERRORS) or attempts >= MAX_ATTEMPTS:
            row.attempts = attempts
            _give_up(row, reason)
            return
        OutboundMail.objects.filter(pk=row.pk).update(
            attempts=attempts,
            last_error=reason,
            next_attempt_at=timezone.now() + timedelta(seconds=BACKOFF_SECONDS[attempts - 1]),
        )
        return
    OutboundMail.objects.filter(pk=row.pk).update(
        status=OutboundMail.Status.SENT, payload='', attempts=attempts, last_error=''
    )


def process_due(limit: int = 50) -> int:
    """Attempt every due mail once. Safe to run from several workers at once."""
    now = timezone.now()
    ids = list(
        OutboundMail.objects.filter(status=OutboundMail.Status.PENDING, next_attempt_at__lte=now)
        .order_by('next_attempt_at')
        .values_list('pk', flat=True)[:limit]
    )
    done = 0
    for pk in ids:
        claimed = OutboundMail.objects.filter(
            pk=pk, status=OutboundMail.Status.PENDING, next_attempt_at__lte=now
        ).update(next_attempt_at=now + timedelta(seconds=CLAIM_SECONDS))
        if not claimed:
            continue
        row = OutboundMail.objects.get(pk=pk)
        if row.created_at < now - max_age():
            _give_up(row, 'expired')  # codes/links are no longer valid
        else:
            _attempt(row)
        done += 1
    return done


def prune(days: int = 7) -> int:
    cutoff = timezone.now() - timedelta(days=days)
    count, _ = (
        OutboundMail.objects.exclude(status=OutboundMail.Status.PENDING).filter(created_at__lt=cutoff).delete()
    )
    return count
