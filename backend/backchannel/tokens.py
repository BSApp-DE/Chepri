"""Logout tokens per OpenID Connect Back-Channel Logout 1.0, section 2.4."""

import time
import uuid

from allauth.core.internal import jwkkit
from allauth.idp.oidc.adapter import get_adapter
from allauth.core.internal.deferred import jwt

EVENT = 'http://schemas.openid.net/event/backchannel-logout'
LIFETIME = 120  # seconds; the RP must reject expired logout tokens


def current_issuer() -> str:
    """Issuer URL, or '' when it cannot be derived (no request and no CHEPRI_ISSUER)."""
    try:
        return get_adapter().get_issuer()
    except AttributeError:
        return ''


def build_logout_token(*, client_id: str, sub: str, sid: str = '', issuer: str = '') -> str:
    """Signed JWT with ``events``, ``sub`` and/or ``sid``. Never contains a ``nonce``."""
    adapter = get_adapter()
    now = int(time.time())
    payload = {
        'iss': issuer or adapter.get_issuer(),
        'aud': client_id,
        'iat': now,
        'exp': now + LIFETIME,
        'jti': uuid.uuid4().hex,
        'sub': sub,
        'events': {EVENT: {}},
    }
    if sid:
        payload['sid'] = sid
    jwk_dict, private_key = jwkkit.load_jwk_from_pem(adapter.get_signing_key().pem)
    return jwt.encode(
        payload, private_key, algorithm='RS256', headers={'kid': jwk_dict['kid'], 'typ': 'logout+jwt'}
    )
