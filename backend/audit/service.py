"""Writing audit events. Never raises into the request flow."""

import hashlib
import logging

from allauth.core.internal.httpkit import get_client_ip

from .models import AuditEvent

log = logging.getLogger('chepri.audit')

UA_MAX = 255
# Keys containing one of these fragments are dropped: no passwords, codes, tokens or secrets.
FORBIDDEN_FRAGMENTS = ('password', 'passwd', 'code', 'secret', 'token', 'otp', 'credential', 'pem')
MAX_STR = 200


def sanitize(value):
    if isinstance(value, dict):
        return {
            str(k)[:60]: sanitize(v)
            for k, v in value.items()
            if not any(f in str(k).lower() for f in FORBIDDEN_FRAGMENTS)
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize(v) for v in list(value)[:50]]
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return str(value)[:MAX_STR]


def client_ip(request):
    if request is None:
        return None
    try:
        return get_client_ip(request)
    except Exception:  # misconfigured proxy count etc.: log without IP rather than fail
        return None


def user_agent(request) -> str:
    return (request.META.get('HTTP_USER_AGENT', '') if request is not None else '')[:UA_MAX]


def fingerprint(ip, ua) -> str:
    return hashlib.sha256(f'{ip or ""}|{ua or ""}'.encode()).hexdigest()[:32]


def _real(user):
    return user if user is not None and getattr(user, 'pk', None) else None


def record(event_type, request=None, *, actor=None, subject=None, client=None, subject_sub=None, **data):
    """Append one event. ``subject`` = affected user, ``actor`` = who did it (default: subject)."""
    try:
        actor, subject = _real(actor), _real(subject)
        client = client if client is not None and getattr(client, 'pk', None) else None
        if client is not None:
            data.setdefault('client_name', getattr(client, 'name', ''))
        ip, ua = client_ip(request), user_agent(request)
        return AuditEvent.objects.create(
            event_type=event_type,
            actor=actor,
            actor_sub=actor.sub if actor else None,
            subject_user=subject,
            subject_sub=subject.sub if subject else subject_sub,
            client=client,
            ip=ip,
            user_agent=ua,
            data=sanitize(data),
        )
    except Exception:
        log.exception('could not write audit event %s', event_type)
        return None
