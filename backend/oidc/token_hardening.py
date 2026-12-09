"""Token-endpoint hardening around allauth (Issue #24), without touching allauth internals.

1. Refresh rotation grace window + reuse detection (RFC 9700 §4.14): allauth deletes the old
   refresh token on rotation. We remember it (hash only) together with the encrypted response.
   - same token again within ``IDP_OIDC_REFRESH_GRACE_SECONDS`` (and an authenticated client):
     the IDENTICAL token pair is returned (a lost response must not destroy the session);
   - later: reuse -> the whole token family (``grant_id``) is revoked.
2. Access tokens get the header ``typ: at+jwt`` (RFC 9068); allauth sets ``JWT``.
"""

import base64
import hashlib
import json
from datetime import timedelta

from allauth.core.internal import jwkkit
from allauth.core.internal.deferred import jwt
from allauth.core.internal.httpkit import extract_basic_auth
from allauth.idp.oidc import app_settings
from allauth.idp.oidc.adapter import get_adapter
from allauth.idp.oidc.models import Client, Token
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from .models import RotatedRefreshToken

TOKEN = '/identity/o/api/token'
AT_JWT = 'at+jwt'


def grace_seconds() -> int:
    return int(getattr(settings, 'IDP_OIDC_REFRESH_GRACE_SECONDS', 30))


def _fernet() -> Fernet:
    digest = hashlib.sha256(b'chepri-oidc-rotated-response:' + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _json(body: dict, status: int = 200) -> JsonResponse:
    response = JsonResponse(body, status=status)
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'
    return response


def _error(status: int, error: str) -> JsonResponse:
    return _json({'error': error}, status)


def retype_access_token(value: str) -> str:
    """Re-sign a JWT access token with the same key/kid and header ``typ: at+jwt``."""
    try:
        header = jwt.get_unverified_header(value)
    except jwt.PyJWTError:
        return value  # opaque token format
    if header.get('typ') == AT_JWT:
        return value
    payload = jwt.decode(value, options={'verify_signature': False})
    jwk_dict, private_key = jwkkit.load_jwk_from_pem(get_adapter().get_signing_key().pem)
    return jwt.encode(
        payload, private_key, algorithm='RS256', headers={'kid': jwk_dict['kid'], 'typ': AT_JWT}
    )


def prune(now=None) -> int:
    """Empty expired grace responses, drop rows older than the refresh-token lifetime."""
    now = now or timezone.now()
    RotatedRefreshToken.objects.filter(
        rotated_at__lt=now - timedelta(seconds=grace_seconds())
    ).exclude(response='').update(response='')
    lifetime = app_settings.REFRESH_TOKEN_EXPIRES_IN or 30 * 24 * 3600
    deleted, _ = RotatedRefreshToken.objects.filter(
        rotated_at__lt=now - timedelta(seconds=lifetime + 3600)
    ).delete()
    return deleted


def _client_authenticated(request, client: Client) -> bool:
    client_id, secret = extract_basic_auth(request.headers)
    if not client_id:
        client_id = request.POST.get('client_id')
        secret = request.POST.get('client_secret')
    if client_id != client.id:
        return False
    if client.type == Client.Type.PUBLIC:
        return not secret
    return bool(secret) and client.check_secret(secret)


def revoke_family(rotated: RotatedRefreshToken) -> int:
    if rotated.grant_id:
        tokens = Token.objects.filter(
            user=rotated.user, client=rotated.client, data__grant_id=rotated.grant_id
        )
    else:  # tokens without a grant id: cannot be separated -> the client's tokens of this user
        tokens = Token.objects.filter(user=rotated.user, client=rotated.client)
    with transaction.atomic():
        count = tokens.count()
        tokens.delete()
    return count


class OIDCTokenEndpointMiddleware:
    """Must sit inside ``OIDCAuthorizeHardeningMiddleware`` (grant whitelist, access hook)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info.rstrip('/') != TOKEN or request.method != 'POST':
            return self.get_response(request)
        grant = request.POST.get('grant_type')
        value = request.POST.get('refresh_token') if grant == 'refresh_token' else None
        old_hash = get_adapter().hash_token(value) if value else None
        if old_hash:
            rotated = (
                RotatedRefreshToken.objects.filter(hash=old_hash)
                .select_related('client', 'user')
                .first()
            )
            if rotated:
                return self._rotated(request, rotated)
        old = Token.objects.all().lookup(Token.Type.REFRESH_TOKEN, value) if value else None
        response = self.get_response(request)
        if response.status_code != 200:
            return response
        try:
            return self._postprocess(response, old, old_hash)
        except Exception:  # never break a successful token response (token stays valid, typ=JWT)
            import logging

            logging.getLogger('chepri.oidc').exception('token post-processing failed')
            return response

    @staticmethod
    def _postprocess(response, old, old_hash):
        body = json.loads(response.content)
        with transaction.atomic():
            access = body.get('access_token')
            if access:
                new_access = retype_access_token(access)
                if new_access != access:
                    adapter = get_adapter()
                    updated = Token.objects.filter(
                        type=Token.Type.ACCESS_TOKEN, hash=adapter.hash_token(access)
                    ).update(hash=adapter.hash_token(new_access))
                    if updated != 1:
                        raise RuntimeError('access token row not found')
                    body['access_token'] = new_access
            new_rt = body.get('refresh_token')
            if old is not None and old_hash and new_rt:
                new_hash = get_adapter().hash_token(new_rt)
                if new_hash != old_hash:
                    RotatedRefreshToken.objects.update_or_create(
                        hash=old_hash,
                        defaults={
                            'new_hash': new_hash,
                            'grant_id': old.get_grant_id() or '',
                            'client': old.client,
                            'user': old.user,
                            'response': _fernet().encrypt(json.dumps(body).encode()).decode(),
                            'rotated_at': timezone.now(),
                        },
                    )
                    prune()
        response.content = json.dumps(body).encode()
        if 'Content-Length' in response:
            del response['Content-Length']
        return response

    @staticmethod
    def _rotated(request, rotated: RotatedRefreshToken):
        from allauth.idp.oidc.adapter import get_adapter as adapter_

        if not _client_authenticated(request, rotated.client):
            return _error(401, 'invalid_client')  # no side effects for unauthenticated callers
        age = timezone.now() - rotated.rotated_at
        successor = Token.objects.valid().filter(type=Token.Type.REFRESH_TOKEN, hash=rotated.new_hash).first()
        if age <= timedelta(seconds=grace_seconds()):
            if (
                rotated.response
                and successor is not None
                and rotated.user.is_active
                and adapter_().is_user_allowed(rotated.user, rotated.client)
            ):
                try:
                    return _json(json.loads(_fernet().decrypt(rotated.response.encode())))
                except (InvalidToken, ValueError):
                    pass
            return _error(400, 'invalid_grant')
        # Reuse outside the grace window: assume the token was stolen -> revoke the family.
        revoked = revoke_family(rotated)
        from audit.models import AuditEvent
        from audit.service import record
        from backchannel.service import notify_client

        record(
            AuditEvent.Type.OIDC_TOKEN_REUSE_DETECTED,
            request,
            subject=rotated.user,
            client=rotated.client,
            revoked_tokens=revoked,
        )
        notify_client(rotated.user, rotated.client, 'refresh_reuse')
        return _error(400, 'invalid_grant')
