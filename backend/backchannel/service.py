"""Back-channel logout: remember app sign-ins (``sid``), queue notifications, deliver them."""

import logging
import threading
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from allauth.idp.oidc.models import Client, Token
from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from audit.models import AuditEvent
from audit.service import record

from .delivery import DeliveryError, post_logout_token
from .models import ClientSession, LogoutDelivery, hash_value
from .tokens import build_logout_token, current_issuer

log = logging.getLogger('chepri.backchannel')
T = AuditEvent.Type

BACKOFF_SECONDS = [60, 300, 1800, 7200, 21600]  # delay after failed attempt 1..5
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
CLAIM_SECONDS = 120  # a claimed delivery is invisible to other workers for this long
RETRYABLE_ERRORS = {'dns_failure', 'timeout', 'connection_error', 'tls_error'}


# ── sid bookkeeping ─────────────────────────────────────────────────────────────
def authorization_code_from(response) -> str:
    """Authorization code of an authorize redirect; query **and** fragment (``response_mode``)."""
    parts = urlsplit(response.get('Location', ''))
    params = parse_qs(parts.fragment) | parse_qs(parts.query)
    return params.get('code', [''])[0]


def register_authorization(request, response) -> None:
    """Authorize answered with a code: remember (user, app, browser session) → ``sid``."""
    user = request.user
    if not user.is_authenticated or not request.session.session_key:
        return
    code = authorization_code_from(response)
    client = getattr(request, 'chepri_oidc_client', None)
    if client is None:
        client_id = request.GET.get('client_id')
        client = Client.objects.filter(pk=client_id[:255]).first() if client_id else None
    if not code or client is None:
        return
    ClientSession.objects.create(
        user=user,
        client=client,
        session_hash=hash_value(request.session.session_key),
        code_hash=hash_value(code),
    )


def sid_for_id_token(request, user, client) -> str:
    """``sid`` for the ID token: the session that issued the code, else the app's latest sign-in."""
    qs = ClientSession.objects.filter(user=user, client=client)
    code = request.POST.get('code') if request is not None else None
    if code:
        found = qs.filter(code_hash=hash_value(code)).first()
        if found:
            return found.sid
    latest = qs.order_by('-created_at').first()
    return latest.sid if latest else ''


# ── queueing ────────────────────────────────────────────────────────────────────
def _target_uri(client) -> tuple[bool, bool]:
    """(has a back-channel URI, session required)"""
    profile = getattr(client, 'profile', None)
    return bool(profile and profile.backchannel_logout_uri), bool(
        profile and profile.backchannel_logout_session_required
    )


def _enqueue(client, user, sid: str, reason: str) -> None:
    has_uri, _ = _target_uri(client)
    if not has_uri:
        return
    LogoutDelivery.objects.create(
        client=client, user_sub=user.sub, sid=sid, reason=reason, issuer=current_issuer()
    )


def notify_sessions(session_keys, reason: str) -> None:
    """Chepri browser session(s) ended: tell every app that was signed in through them."""
    hashes = [hash_value(k) for k in session_keys if k]
    rows = list(ClientSession.objects.filter(session_hash__in=hashes).select_related('client', 'user'))
    for row in rows:
        _enqueue(row.client, row.user, row.sid, reason)
    ClientSession.objects.filter(pk__in=[r.pk for r in rows]).delete()
    if rows:
        kick()


def notify_client(user, client, reason: str) -> None:
    """App grant revoked: only this app is told (all its sessions of the user)."""
    rows = list(ClientSession.objects.filter(user=user, client=client))
    for row in rows:
        _enqueue(client, user, row.sid, reason)
    if not rows:
        _enqueue(client, user, '', reason)
    ClientSession.objects.filter(pk__in=[r.pk for r in rows]).delete()
    kick()


def notify_user(user, reason: str) -> None:
    """Every app the user is signed in to (deactivation, MFA reset). Call BEFORE deleting tokens."""
    rows = list(ClientSession.objects.filter(user=user).select_related('client'))
    seen = set()
    for row in rows:
        _enqueue(row.client, user, row.sid, reason)
        seen.add(row.client_id)
    token_clients = set(
        Token.objects.filter(user=user, client__isnull=False).values_list('client_id', flat=True)
    )
    for client in Client.objects.filter(pk__in=token_clients - seen):
        _enqueue(client, user, '', reason)
    ClientSession.objects.filter(pk__in=[r.pk for r in rows]).delete()
    kick()


# ── delivery ────────────────────────────────────────────────────────────────────
def kick() -> None:
    """Start delivery right after the request's transaction committed; never blocks the request."""
    if not getattr(settings, 'BACKCHANNEL_INLINE_WORKER', True):
        return

    def run():
        try:
            process_due()
        except Exception:
            log.exception('back-channel worker failed')
        finally:
            connection.close()

    transaction.on_commit(lambda: threading.Thread(target=run, daemon=True).start())


def process_due(limit: int = 50) -> int:
    """Attempt every due delivery once. Safe to run from several workers at once."""
    now = timezone.now()
    ids = list(
        LogoutDelivery.objects.filter(status=LogoutDelivery.Status.PENDING, next_attempt_at__lte=now)
        .order_by('next_attempt_at')
        .values_list('pk', flat=True)[:limit]
    )
    done = 0
    for pk in ids:
        claimed = LogoutDelivery.objects.filter(
            pk=pk, status=LogoutDelivery.Status.PENDING, next_attempt_at__lte=now
        ).update(next_attempt_at=now + timedelta(seconds=CLAIM_SECONDS))
        if not claimed:
            continue
        _attempt(LogoutDelivery.objects.select_related('client').get(pk=pk))
        done += 1
    return done


def _attempt(delivery: LogoutDelivery) -> None:
    client = delivery.client
    profile = getattr(client, 'profile', None)
    delivery.attempts += 1
    retry = False
    error = ''
    try:
        if not profile or not profile.backchannel_logout_uri:
            raise DeliveryError('no_uri')
        if profile.backchannel_logout_session_required and not delivery.sid:
            raise DeliveryError('sid_required')
        if not delivery.issuer:
            raise DeliveryError('no_issuer')
        token = build_logout_token(
            client_id=client.pk, sub=str(delivery.user_sub), sid=delivery.sid, issuer=delivery.issuer
        )
        status = post_logout_token(profile.backchannel_logout_uri, token)
        if status in (200, 204):
            delivery.status = LogoutDelivery.Status.SENT
        else:
            error = f'http_{status}'
            retry = status >= 500 or status in (408, 429)
    except DeliveryError as exc:
        error = str(exc)
        retry = error in RETRYABLE_ERRORS
    except Exception:
        log.exception('back-channel logout delivery crashed')
        error, retry = 'internal_error', True
    if delivery.status != LogoutDelivery.Status.SENT:
        if retry and delivery.attempts < MAX_ATTEMPTS:
            delay = BACKOFF_SECONDS[delivery.attempts - 1]
            delivery.next_attempt_at = timezone.now() + timedelta(seconds=delay)
        else:
            delivery.status = LogoutDelivery.Status.FAILED
        delivery.last_error = error
    delivery.save()
    ok = delivery.status == LogoutDelivery.Status.SENT
    record(
        T.BACKCHANNEL_LOGOUT_SENT if ok else T.BACKCHANNEL_LOGOUT_FAILED,
        None,
        subject_sub=delivery.user_sub,
        client=client,
        reason=delivery.reason,
        attempts=delivery.attempts,
        error=error,
        final=delivery.status != LogoutDelivery.Status.PENDING,
    )


def prune(days: int = 30) -> int:
    cutoff = timezone.now() - timedelta(days=days)
    count, _ = LogoutDelivery.objects.exclude(status=LogoutDelivery.Status.PENDING).filter(
        created_at__lt=cutoff
    ).delete()
    count2, _ = ClientSession.objects.filter(created_at__lt=cutoff - timedelta(days=60)).delete()
    return count + count2
