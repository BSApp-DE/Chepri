"""Signup limits against mail bombing (Issue #42).

Every signup attempt – also for an already registered address (ACCOUNT_PREVENT_ENUMERATION sends
an "account already exists" mail instead) – triggers a mail to a freely chosen address. These
limits stop that before a user is created or a mail is queued. Counters live in the shared cache
(allauth's rate-limit implementation, configured via ``SIGNUP_RATE_LIMITS``).
"""

from allauth.core.internal import ratelimit
from django.conf import settings

GLOBAL_KEY = 'all'


def consume(request, action: str, key=None, *, limit_get: bool = False) -> bool:
    """Count one attempt; False if the limit is exhausted."""
    usage = ratelimit.consume(
        request,
        app='signup_protection',
        action=action,
        config=settings.SIGNUP_RATE_LIMITS,
        key=key,
        limit_get=limit_get,
    )
    return usage is not None


def consume_signup(request, email: str) -> bool:
    """Per target address, per target domain and overall. Address/domain are case-insensitive."""
    email = (email or '').strip().lower()
    domain = email.rpartition('@')[2]
    return (
        consume(request, 'signup_global', GLOBAL_KEY)
        and consume(request, 'signup_domain', domain)
        and consume(request, 'signup_address', email)
    )
