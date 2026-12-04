"""Security e-mails (DE/EN per user locale). Plain text, no links, never any secrets."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from .models import AuditEvent

log = logging.getLogger('chepri.audit')
KNOWN_DEVICE_DAYS = 90


def _primary_email(user) -> str:
    from allauth.account.models import EmailAddress

    addr = EmailAddress.objects.filter(user=user, primary=True, verified=True).first()
    return addr.email if addr else user.email


def _send(user, subject, lines, to=None, event=None):
    to = to or _primary_email(user)
    if not to:
        return
    try:
        with translation.override(user.locale or settings.LANGUAGE_CODE):
            body = render_to_string(
                'audit/mail/security.txt',
                {
                    'lines': [str(line) for line in lines],
                    'when': timezone.localtime(event.timestamp if event else timezone.now()),
                    'ip': event.ip if event else None,
                },
            )
        send_mail(str(subject), body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
    except Exception:
        log.exception('could not send security e-mail')


def _t(user, fn):
    """Evaluate translated text in the user's language."""
    with translation.override(user.locale or settings.LANGUAGE_CODE):
        return fn()


def notify_new_device(user, event):
    fp = event.data.get('fp')
    if not fp:
        return
    previous = AuditEvent.objects.filter(
        subject_user=user, event_type=AuditEvent.Type.LOGIN_SUCCESS
    ).exclude(pk=event.pk)
    if not previous.exists():
        return  # first login ever (fresh account): nothing to compare with
    since = timezone.now() - timedelta(days=KNOWN_DEVICE_DAYS)
    if previous.filter(timestamp__gte=since, data__fp=fp).exists():
        return
    _send(
        user,
        _t(user, lambda: _('Chepri: new sign-in from an unknown device')),
        [_t(user, lambda: _('Your account was signed in to from a device or browser we have not seen in the last 90 days.')),
         _t(user, lambda: _('Browser: %(ua)s') % {'ua': event.user_agent or '-'})],
        event=event,
    )


def notify_password_changed(user, event):
    _send(user, _t(user, lambda: _('Chepri: your password was changed')),
          [_t(user, lambda: _('The password of your account was changed.'))], event=event)


def notify_email_changed(user, old_address, event):
    _send(user, _t(user, lambda: _('Chepri: your e-mail address was changed')),
          [_t(user, lambda: _('The primary e-mail address of your account was changed. This message goes to the previous address.'))],
          to=old_address, event=event)


def notify_authenticator(user, added, kind, event):
    names = {
        'totp': lambda: _('authenticator app (TOTP)'),
        'webauthn': lambda: _('passkey'),
        'recovery_codes': lambda: _('recovery codes'),
    }
    name = _t(user, names.get(kind, lambda: _('security method')))
    if kind == 'recovery_codes':
        line = _t(user, lambda: _('Your recovery codes were regenerated.'))
        subject = _t(user, lambda: _('Chepri: recovery codes regenerated'))
    elif added:
        line = _t(user, lambda: _('A sign-in method was added: %(name)s.') % {'name': name})
        subject = _t(user, lambda: _('Chepri: sign-in method added'))
    else:
        line = _t(user, lambda: _('A sign-in method was removed: %(name)s.') % {'name': name})
        subject = _t(user, lambda: _('Chepri: sign-in method removed'))
    _send(user, subject, [line], event=event)


def notify_recovery_code_used(user, event):
    _send(user, _t(user, lambda: _('Chepri: a recovery code was used')),
          [_t(user, lambda: _('A recovery code was used to sign in to your account.'))], event=event)


