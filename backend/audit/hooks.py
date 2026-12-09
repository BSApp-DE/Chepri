"""Audit hooks called by the policy middleware (OIDC endpoints, session revocation)."""

import json
from urllib.parse import parse_qs, urlsplit

from allauth.core.internal.httpkit import extract_basic_auth
from allauth.idp.oidc.models import Client, Token

from backchannel.service import notify_client

from .models import AuditEvent as E
from .service import record

T = E.Type
REVOKE = '/identity/o/api/revoke'
SESSIONS = '/api/_allauth/browser/v1/auth/sessions'


def _client(request):
    known = getattr(request, 'chepri_oidc_client', None)
    if known is not None:
        return known
    client_id = request.POST.get('client_id') or request.GET.get('client_id')
    if not client_id:
        client_id, _ = extract_basic_auth(request.headers)
    return Client.objects.filter(pk=(client_id or '')[:255]).first() if client_id else None


def authorization_granted(request, response):
    """Authorize answered with a redirect that carries an authorization code."""
    if not request.user.is_authenticated:
        return
    from backchannel.service import authorization_code_from

    if authorization_code_from(response):
        record(
            T.OIDC_AUTHORIZATION_GRANTED,
            request,
            actor=request.user,
            subject=request.user,
            client=_client(request),
            scope=request.GET.get('scope') or request.POST.get('scope'),
        )


def refresh_denied(request):
    token = None
    value = request.POST.get('refresh_token')
    if value:
        token = Token.objects.all().lookup(Token.Type.REFRESH_TOKEN, value)
    record(
        T.OIDC_TOKEN_REFRESH_DENIED,
        request,
        subject=token.user if token else None,
        client=token.client if token else _client(request),
    )


def lookup_token_for_revoke(request):
    """Resolve the token BEFORE allauth deletes it (user/client of a revocation)."""
    value = request.POST.get('token')
    if not value:
        return None
    kinds = (Token.Type.REFRESH_TOKEN, Token.Type.ACCESS_TOKEN)
    hint = request.POST.get('token_type_hint')
    if hint == 'access_token':
        kinds = kinds[::-1]
    for kind in kinds:
        try:
            token = Token.objects.all().lookup(kind, value)
        except Exception:
            token = None
        if token is not None:
            return token
    return None


def token_revoked(request, token, response):
    if response.status_code == 200 and token is not None:
        if token.type == Token.Type.REFRESH_TOKEN and token.client is not None:
            notify_client(token.user, token.client, 'grant_revoked')  # the grant is gone
        record(T.OIDC_TOKEN_REVOKED, request, actor=token.user, subject=token.user,
               client=token.client)


def session_count(request) -> int:
    try:
        return len(json.loads(request.body or b'{}').get('sessions') or [])
    except (ValueError, TypeError, AttributeError):
        return 0


def sessions_revoked(request, user, count, response):
    if user is not None and user.is_authenticated and response.status_code in (200, 401):
        record(T.SESSION_REVOKED, request, actor=user, subject=user, count=count)
