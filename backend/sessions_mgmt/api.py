"""Sessions and app grants: own (``/me``) and admin (``/users/{sub}``) views (Issue #17)."""

import uuid

from allauth.idp.oidc.models import Token
from allauth.usersessions.models import UserSession
from django.contrib.auth import get_user_model
from django.db.models import Max, Min
from ninja.errors import HttpError
from ninja_extra import api_controller, route

from accounts.auth import session_auth
from audit.models import AuditEvent
from audit.service import record
from backchannel.service import notify_client
from oidc.models import ConsentGrant
from user_management.perms import require_can_manage_account, require_perm

from .schemas import GrantSchema, SessionSchema

User = get_user_model()
T = AuditEvent.Type
PERM = 'users.change_user'


def _grants(user) -> list[dict]:
    rows = (
        Token.objects.filter(user=user, type=Token.Type.REFRESH_TOKEN, client__isnull=False)
        .values('client_id')
        .annotate(first=Min('created_at'), last=Max('created_at'))
        .order_by('-last')
    )
    out = []
    for row in rows:
        token = (
            Token.objects.filter(user=user, type=Token.Type.REFRESH_TOKEN, client_id=row['client_id'])
            .select_related('client')
            .order_by('-created_at')
            .first()
        )
        profile = getattr(token.client, 'profile', None)
        out.append(
            {
                'client_id': row['client_id'],
                'name': (profile.display_name if profile else '') or token.client.name,
                'logo_url': f'/api/apps/{row["client_id"]}/logo' if profile and profile.logo else None,
                'granted_at': row['first'],
                'last_used_at': row['last'],
                'scopes': token.scopes.split(),
            }
        )
    # Apps the user approved but that hold no refresh token (no offline_access) must stay revocable.
    seen = {g['client_id'] for g in out}
    for consent in ConsentGrant.objects.filter(user=user).exclude(client_id__in=seen).select_related('client'):
        profile = getattr(consent.client, 'profile', None)
        out.append(
            {
                'client_id': consent.client_id,
                'name': (profile.display_name if profile else '') or consent.client.name,
                'logo_url': f'/api/apps/{consent.client_id}/logo' if profile and profile.logo else None,
                'granted_at': consent.created_at,
                'last_used_at': consent.updated_at,
                'scopes': consent.scopes.split(),
            }
        )
    return out


def _sessions(user, current_key) -> list[dict]:
    return [
        {
            'id': s.pk,
            'user_agent': s.user_agent,
            'ip': s.ip,
            'created_at': s.created_at,
            'last_seen_at': s.last_seen_at,
            'is_current': s.session_key == current_key,
        }
        for s in UserSession.objects.purge_and_list(user)
    ]


def _revoke_grant(request, user, client_id: str, *, actor) -> None:
    tokens = Token.objects.filter(user=user, client_id=client_id)
    consent = ConsentGrant.objects.filter(user=user, client_id=client_id).select_related('client').first()
    client = tokens.first().client if tokens.exists() else (consent.client if consent else None)
    if client is None:
        raise HttpError(404, 'Not found')
    tokens.delete()
    ConsentGrant.objects.filter(user=user, client_id=client_id).delete()  # next login asks again
    notify_client(user, client, 'grant_revoked')
    record(T.OIDC_TOKEN_REVOKED, request, actor=actor, subject=user, client=client, via='grant_revoke')


def _revoke_sessions(request, user, ids: list[int] | None, *, actor) -> int:
    qs = UserSession.objects.filter(user=user)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    count = 0
    for s in list(qs):
        s.end()
        count += 1
    record(T.SESSION_REVOKED, request, actor=actor, subject=user, count=count)
    return count


def _target(request, sub: uuid.UUID, *, mutate: bool = False):
    require_perm(request, PERM)
    user = User.objects.filter(sub=sub).first()
    if user is None:
        raise HttpError(404, 'User not found')
    # reads too: sessions/grants of privileged accounts are only visible to Chepri-Admins
    if user.pk != request.user.pk or mutate:
        require_can_manage_account(request, user)
    return user


@api_controller('/me', tags=['Sessions'])
class MyGrantsController:
    @route.get('/grants', response=list[GrantSchema], auth=session_auth)
    def grants(self, request):
        return _grants(request.user)

    @route.delete('/grants/{client_id}', auth=session_auth)
    def revoke(self, request, client_id: str):
        _revoke_grant(request, request.user, client_id, actor=request.user)
        return {'detail': 'ok'}


@api_controller('/users', tags=['Sessions'])
class UserSessionsController:
    @route.get('/{sub}/sessions', response=list[SessionSchema], auth=session_auth)
    def sessions(self, request, sub: uuid.UUID):
        user = _target(request, sub)
        return _sessions(user, request.session.session_key)

    @route.delete('/{sub}/sessions', auth=session_auth)
    def revoke_sessions(self, request, sub: uuid.UUID):
        user = _target(request, sub, mutate=True)
        return {'revoked': _revoke_sessions(request, user, None, actor=request.user)}

    @route.delete('/{sub}/sessions/{session_id}', auth=session_auth)
    def revoke_session(self, request, sub: uuid.UUID, session_id: int):
        user = _target(request, sub, mutate=True)
        if not UserSession.objects.filter(user=user, pk=session_id).exists():
            raise HttpError(404, 'Not found')
        return {'revoked': _revoke_sessions(request, user, [session_id], actor=request.user)}

    @route.get('/{sub}/grants', response=list[GrantSchema], auth=session_auth)
    def grants(self, request, sub: uuid.UUID):
        return _grants(_target(request, sub))

    @route.delete('/{sub}/grants/{client_id}', auth=session_auth)
    def revoke_grant(self, request, sub: uuid.UUID, client_id: str):
        user = _target(request, sub, mutate=True)
        _revoke_grant(request, user, client_id, actor=request.user)
        return {'detail': 'ok'}
