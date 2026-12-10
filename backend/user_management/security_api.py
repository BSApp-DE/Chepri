"""Admin management of a user's e-mail addresses, authenticators, password and avatar (Issue #25).

Every endpoint needs ``users.change_user`` (or Chepri-Admins). Sensitive actions additionally need
a fresh admin re-authentication and never target the admin themselves; users in ``Chepri-Admins``
can only be touched by Chepri-Admins. Each action is written to the audit log.
"""

import uuid

from allauth.account.adapter import get_adapter
from allauth.account.internal.flows.reauthentication import (
    did_recently_reauthenticate,
    get_reauthentication_flows,
)
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from audit import notifications
from audit.models import AuditEvent
from audit.service import record
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import JsonResponse
from ninja.errors import HttpError
from ninja_extra import api_controller, route

from accounts.auth import session_auth

from .api import (
    _end_sessions_and_tokens,
    _get_user,
    _one,
    _send_invite,
    audit,
)
from .perms import is_privileged_account, require_can_manage_account, require_perm
from .schemas import (
    AddEmailSchema,
    AdminAuthenticatorSchema,
    AdminEmailSchema,
    UserAdminSchema,
)

User = get_user_model()
T = AuditEvent.Type
PERM = 'users.change_user'
EDITABLE_TYPES = (Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN)


def _target(request, sub: uuid.UUID, *, sensitive: bool = False):
    """Load the target user. Privileged accounts are only accessible to Chepri-Admins (reads
    included); ``sensitive`` actions additionally never target oneself."""
    require_perm(request, PERM)
    user = _get_user(sub)
    if sensitive and user.pk == request.user.pk:
        raise HttpError(400, 'cannot_target_self')
    if user.pk != request.user.pk:
        require_can_manage_account(request, user)
    return user


def _reauth_needed(request):
    if did_recently_reauthenticate(request):
        return None
    return JsonResponse(
        {'detail': 'reauth_required', 'flows': get_reauthentication_flows(request.user)},
        status=401,
    )


def _emails(user) -> list[dict]:
    return [
        {'id': e.pk, 'email': e.email, 'primary': e.primary, 'verified': e.verified}
        for e in EmailAddress.objects.filter(user=user).order_by('-primary', 'email')
    ]


def _address(user, email_id: int) -> EmailAddress:
    try:
        return EmailAddress.objects.get(pk=email_id, user=user)
    except EmailAddress.DoesNotExist:
        raise HttpError(404, 'Not found')


def _authenticator_name(a: Authenticator) -> str:
    if a.type == Authenticator.Type.WEBAUTHN:
        try:
            return a.wrap().name or ''
        except Exception:  # corrupt/legacy data must not break the listing
            return ''
    return ''


@api_controller('/users', tags=['Users'])
class UserSecurityController:
    # ── e-mail addresses ────────────────────────────────────────────────────

    @route.get('/{user_sub}/emails', response=list[AdminEmailSchema], auth=session_auth)
    def list_emails(self, request, user_sub: uuid.UUID):
        return _emails(_target(request, user_sub))

    @route.post('/{user_sub}/emails', response=list[AdminEmailSchema], auth=session_auth)
    def add_email(self, request, user_sub: uuid.UUID, data: AddEmailSchema):
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        email = data.email.strip()
        try:
            validate_email(email)
        except DjangoValidationError:
            raise HttpError(400, 'invalid_email')
        if (
            User.objects.filter(email__iexact=email).exists()
            or EmailAddress.objects.filter(email__iexact=email).exists()
        ):
            raise HttpError(400, 'email_in_use')
        EmailAddress.objects.create(
            user=user,
            email=email,
            primary=not EmailAddress.objects.filter(user=user, primary=True).exists(),
            verified=False,
        )
        record(T.USER_UPDATED, request, actor=request.user, subject=user, fields=['email_added'])
        audit.info('email added sub=%s by user=%s', user.sub, request.user.pk)
        return _emails(user)

    @route.post('/{user_sub}/emails/{email_id}/verify', response=list[AdminEmailSchema], auth=session_auth)
    def verify_email(self, request, user_sub: uuid.UUID, email_id: int):
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        address = _address(user, email_id)
        if not address.verified:
            if not address.set_verified():
                raise HttpError(400, 'email_in_use')
            record(
                T.EMAIL_VERIFIED, request, actor=request.user, subject=user, via='admin'
            )
        return _emails(user)

    @route.post('/{user_sub}/emails/{email_id}/primary', response=list[AdminEmailSchema], auth=session_auth)
    def make_primary(self, request, user_sub: uuid.UUID, email_id: int):
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        address = _address(user, email_id)
        if address.primary:
            return _emails(user)
        if not address.verified:
            raise HttpError(400, 'email_not_verified')
        old = EmailAddress.objects.filter(user=user, primary=True).first()
        with transaction.atomic():
            address.set_as_primary()
        event = record(
            T.EMAIL_CHANGED,
            request,
            actor=request.user,
            subject=user,
            old_email=old.email if old else None,
            new_email=address.email,
            via='admin',
        )
        if event and old:
            notifications.notify_email_changed(user, old.email, event)
        if is_privileged_account(user):
            notifications.notify_admins_account_change(user, 'email_changed', request.user)
        audit.warning('primary email changed sub=%s by user=%s', user.sub, request.user.pk)
        return _emails(user)

    @route.delete('/{user_sub}/emails/{email_id}', response=list[AdminEmailSchema], auth=session_auth)
    def delete_email(self, request, user_sub: uuid.UUID, email_id: int):
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        address = _address(user, email_id)
        if address.primary:
            raise HttpError(400, 'cannot_delete_primary')
        address.delete()
        record(T.USER_UPDATED, request, actor=request.user, subject=user, fields=['email_removed'])
        return _emails(user)

    # ── authenticators ──────────────────────────────────────────────────────

    @route.get(
        '/{user_sub}/authenticators', response=list[AdminAuthenticatorSchema], auth=session_auth
    )
    def list_authenticators(self, request, user_sub: uuid.UUID):
        user = _target(request, user_sub)
        return [
            {
                'id': a.pk,
                'type': a.type,
                'name': _authenticator_name(a),
                'created_at': a.created_at,
                'last_used_at': a.last_used_at,
            }
            for a in Authenticator.objects.filter(user=user).order_by('type', 'created_at')
        ]

    @route.delete('/{user_sub}/authenticators/{authenticator_id}', response={204: None}, auth=session_auth)
    def delete_authenticator(self, request, user_sub: uuid.UUID, authenticator_id: int):
        """Remove a single passkey or the TOTP device (recovery codes: use *reset MFA*)."""
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        try:
            authenticator = Authenticator.objects.get(
                pk=authenticator_id, user=user, type__in=EDITABLE_TYPES
            )
        except Authenticator.DoesNotExist:
            raise HttpError(404, 'Not found')
        kind = authenticator.type
        authenticator.delete()
        event = record(
            T.AUTHENTICATOR_REMOVED, request, actor=request.user, subject=user, type=kind, via='admin'
        )
        if event:
            notifications.notify_authenticator(user, False, kind, event)
        audit.warning('authenticator removed sub=%s type=%s by user=%s', user.sub, kind, request.user.pk)
        return 204, None

    # ── password & avatar ───────────────────────────────────────────────────

    @route.post('/{user_sub}/force-password-reset', response={204: None}, auth=session_auth)
    def force_password_reset(self, request, user_sub: uuid.UUID):
        """Invalidate the password, end all sessions/tokens and send a set-password link."""
        user = _target(request, user_sub, sensitive=True)
        if (denied := _reauth_needed(request)) is not None:
            return denied
        if not user.is_active or not user.email:
            raise HttpError(400, 'user_not_invitable')
        with transaction.atomic():
            user.set_unusable_password()
            user.save(update_fields=['password'])
            _end_sessions_and_tokens(user, 'password_reset_forced')
        _send_invite(request, user, 'admin_reset')
        event = record(T.PASSWORD_RESET, request, actor=request.user, subject=user, via='admin')
        if event:
            notifications.notify_password_changed(user, event)
        audit.warning('password reset forced sub=%s by user=%s', user.sub, request.user.pk)
        return 204, None

    # not DELETE …/avatar: that path belongs to the public avatar controller (method clash)
    @route.post('/{user_sub}/avatar/remove', response=UserAdminSchema, auth=session_auth)
    def delete_avatar(self, request, user_sub: uuid.UUID):
        user = _target(request, user_sub, sensitive=True)
        user.delete_avatar_file()
        user.avatar = None
        user.save(update_fields=['avatar'])
        record(T.USER_UPDATED, request, actor=request.user, subject=user, fields=['avatar'])
        return _one(user.pk, request.user)
