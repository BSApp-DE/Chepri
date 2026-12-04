"""Audit capture via allauth/Django signals (Issue #16)."""

from allauth.account import signals as account_signals
from allauth.mfa import signals as mfa_signals
from allauth.mfa.models import Authenticator
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_out
from django.db.models import Q
from django.dispatch import receiver

from . import notifications
from .models import AuditEvent as E
from .service import client_ip, fingerprint, record, user_agent

T = E.Type


@receiver(account_signals.user_logged_in)
def on_login(sender, request, user, **kwargs):
    fp = fingerprint(client_ip(request), user_agent(request))
    event = record(T.LOGIN_SUCCESS, request, actor=user, subject=user, fp=fp)
    if event:
        notifications.notify_new_device(user, event)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        record(T.LOGOUT, request, actor=user, subject=user)


@receiver(account_signals.user_signed_up)
def on_signup(sender, request, user, **kwargs):
    record(T.SIGNUP, request, actor=user, subject=user)


@receiver(account_signals.email_confirmed)
def on_email_confirmed(sender, request, email_address, **kwargs):
    record(T.EMAIL_VERIFIED, request, actor=email_address.user, subject=email_address.user)


@receiver(account_signals.email_changed)
def on_email_changed(sender, request, user, from_email_address, to_email_address, **kwargs):
    event = record(
        T.EMAIL_CHANGED,
        request,
        actor=user,
        subject=user,
        old_email=getattr(from_email_address, 'email', None),
        new_email=getattr(to_email_address, 'email', None),
    )
    old = getattr(from_email_address, 'email', None)
    if event and old:
        notifications.notify_email_changed(user, old, event)


def _password_event(request, user, **data):
    event = record(T.PASSWORD_CHANGED, request, actor=user, subject=user, **data)
    if event:
        notifications.notify_password_changed(user, event)


@receiver(account_signals.password_changed)
def on_password_changed(sender, request, user, **kwargs):
    _password_event(request, user)


@receiver(account_signals.password_set)
def on_password_set(sender, request, user, **kwargs):
    _password_event(request, user, initial=True)


@receiver(account_signals.password_reset)
def on_password_reset(sender, request, user, **kwargs):
    event = record(T.PASSWORD_RESET, request, actor=user, subject=user)
    if event:
        notifications.notify_password_changed(user, event)


@receiver(account_signals.login_code_rejected)
def on_code_rejected(sender, request, user, **kwargs):
    record(T.MFA_FAILURE, request, actor=user, subject=user, method='email_code')


@receiver(account_signals.authentication_step_completed)
def on_step_completed(sender, request, user, method, **kwargs):
    if method == 'code':
        record(T.MFA_SUCCESS, request, actor=user, subject=user, method='email_code')


@receiver(mfa_signals.authentication_failed)
def on_mfa_failed(sender, request, user, authenticator=None, **kwargs):
    record(
        T.MFA_FAILURE,
        request,
        actor=user,
        subject=user,
        method=getattr(authenticator, 'type', None),
        reauthentication=bool(kwargs.get('reauthentication', False)),
    )


@receiver(mfa_signals.authenticator_used)
def on_mfa_used(sender, request, user, authenticator, reauthenticated=False, **kwargs):
    record(
        T.MFA_SUCCESS,
        request,
        actor=user,
        subject=user,
        method=authenticator.type,
        reauthentication=bool(reauthenticated),
    )
    if authenticator.type == Authenticator.Type.RECOVERY_CODES:
        event = record(T.RECOVERY_CODE_USED, request, actor=user, subject=user)
        if event:
            notifications.notify_recovery_code_used(user, event)


@receiver(mfa_signals.authenticator_added)
def on_authenticator_added(sender, request, user, authenticator, **kwargs):
    kind = authenticator.type
    if kind == Authenticator.Type.RECOVERY_CODES:
        event = record(T.RECOVERY_CODES_REGENERATED, request, actor=user, subject=user)
    else:
        event = record(T.AUTHENTICATOR_ADDED, request, actor=user, subject=user, type=kind)
    if event:
        notifications.notify_authenticator(user, True, kind, event)


@receiver(mfa_signals.authenticator_reset)
def on_authenticator_reset(sender, request, user, authenticator, **kwargs):
    event = record(
        T.RECOVERY_CODES_REGENERATED, request, actor=user, subject=user, type=authenticator.type
    )
    if event:
        notifications.notify_authenticator(user, True, Authenticator.Type.RECOVERY_CODES, event)


@receiver(mfa_signals.authenticator_removed)
def on_authenticator_removed(sender, request, user, authenticator, **kwargs):
    event = record(
        T.AUTHENTICATOR_REMOVED, request, actor=user, subject=user, type=authenticator.type
    )
    if event and authenticator.type != Authenticator.Type.RECOVERY_CODES:
        notifications.notify_authenticator(user, False, authenticator.type, event)


def record_login_failure(request, credentials):
    """Called from ``AccountAdapter.authentication_failed``. Never stores the credentials;
    the (possibly unknown) account is only linked when it exists."""
    User = get_user_model()
    ident = credentials.get('email') or credentials.get('username') or ''
    user = None
    if ident:
        user = User.objects.filter(Q(email__iexact=ident) | Q(username=ident)).first()
    record(T.LOGIN_FAILURE, request, subject=user, method='password')
