"""Self-hosted ALTCHA proof of work for the signup (Issue #42).

No external service: the server issues an HMAC-signed challenge, the browser searches the counter
(``altcha/lib`` in a web worker), the server checks signature, expiry and solution. Each solved
challenge is accepted once (replay guard in the shared cache).
"""

import hashlib
import secrets
import time

import altcha
from django.conf import settings
from django.core.cache import cache

REPLAY_PREFIX = 'chepri:altcha:used:'


def _secret(purpose: bytes) -> str:
    base = settings.ALTCHA_HMAC_KEY or settings.SECRET_KEY
    return hashlib.sha256(b'chepri-altcha-' + purpose + b':' + base.encode()).hexdigest()


def hmac_secret() -> str:
    return _secret(b'challenge')


def hmac_key_secret() -> str:
    return _secret(b'key')


def create() -> dict:
    """New challenge as JSON-ready dict (``{parameters, signature}``)."""
    low = max(0, settings.SIGNUP_POW_MIN_COUNTER)
    high = max(low, settings.SIGNUP_POW_MAX_COUNTER)
    challenge = altcha.create_challenge(
        settings.SIGNUP_POW_ALGORITHM,
        settings.SIGNUP_POW_COST,
        counter=low + secrets.randbelow(high - low + 1),
        expires_at=int(time.time()) + settings.SIGNUP_POW_TTL_SECONDS,
        hmac_secret=hmac_secret(),
        hmac_key_secret=hmac_key_secret(),
    )
    return challenge.to_dict()


def verify(payload: str) -> bool:
    """True once per valid, unexpired, correctly solved challenge issued by this server."""
    if not payload or not isinstance(payload, str) or len(payload) > 4096:
        return False
    try:
        result = altcha.verify_solution(
            payload, hmac_secret(), hmac_key_secret=hmac_key_secret()
        )
    except Exception:  # malformed input must never break the signup request
        return False
    if not result.verified:
        return False
    # Replay guard: the signature identifies the challenge; cache.add is atomic in the DB cache.
    try:
        parsed = altcha.Payload.from_base64(payload)
        marker = parsed.challenge.signature or ''
    except Exception:
        return False
    if not marker:
        return False
    key = REPLAY_PREFIX + hashlib.sha256(marker.encode()).hexdigest()
    return cache.add(key, 1, timeout=settings.SIGNUP_POW_TTL_SECONDS + 60)
