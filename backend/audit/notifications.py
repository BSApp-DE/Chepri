"""Security e-mails (DE/EN per user locale), sent through ``mailing.service``. No links, never any secrets."""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from mailing import service as mail_service
from mailing.registry import register

from .models import AuditEvent

log = logging.getLogger('chepri.audit')
KNOWN_DEVICE_DAYS = 90


def _primary_email(user) -> str:
    from allauth.account.models import EmailAddress

    addr = EmailAddress.objects.filter(user=user, primary=True, verified=True).first()
    return addr.email if addr else user.email


def security_content(subject, lines, when, ip=None, browser=None):
    """Content dict of a security mail (shared by sending and ``preview_mails``)."""
    subject = str(subject)
    heading = subject.removeprefix('Chepri: ').removeprefix('Chepri:').strip()
    details = [(_('Time'), timezone.localtime(when).strftime('%Y-%m-%d %H:%M'))]
    if ip:
        details.append(('IP', ip))
    if browser:
        details.append((_('Browser'), browser))
    return {
        'subject': subject,
        'heading': heading[:1].upper() + heading[1:],
        'paragraphs': [str(line) for line in lines]
        + [_('If this was not you, change your password immediately and review your security settings. Do not reply to this message.')],
        'details': details,
        'reason': _('You are receiving this security notice because of an event on your Chepri account.'),
    }


def _send(user, subject, lines, to=None, event=None, browser=None):
    to = to or _primary_email(user)
    if not to:
        return
    try:
        mail_service.send(
            to,
            lambda: security_content(
                subject,
                lines,
                event.timestamp if event else timezone.now(),
                event.ip if event else None,
                browser,
            ),
            user=user,
        )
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
        [_t(user, lambda: _('Your account was signed in to from a device or browser we have not seen in the last 90 days.'))],
        event=event,
        browser=event.user_agent or '-',
    )


def notify_password_changed(user, event):
    _send(user, _t(user, lambda: _('Chepri: your password was changed')),
          [_t(user, lambda: _('The password of your account was changed.'))], event=event)


def notify_email_changed(user, old_address, event):
    _send(user, _t(user, lambda: _('Chepri: your e-mail address was changed')),
          [_t(user, lambda: _('The primary e-mail address of your account was changed. This message goes to the previous address.'))],
          to=old_address, event=event)


def notify_admins_account_change(target, action, actor):
    """Tell every active Chepri-Admin that an admin account was reactivated / reset (Issue #28)."""
    from apps_registry.models import ADMIN_GROUP
    from django.contrib.auth import get_user_model

    log.warning('admin account %s: sub=%s by user=%s', action, target.sub, getattr(actor, 'pk', None))
    for admin in get_user_model().objects.filter(is_active=True, groups__name=ADMIN_GROUP).distinct():
        text = {
            'reactivated': _t(admin, lambda: _('An administrator account was reactivated.')),
            'mfa_reset': _t(admin, lambda: _('The second factors of an administrator account were reset.')),
            'email_changed': _t(admin, lambda: _('The primary e-mail address of an administrator account was changed.')),
        }[action]
        _send(admin, _t(admin, lambda: _('Chepri: administrator account changed')),
              [text, f'{target.email} (sub {target.sub})', f'{getattr(actor, "email", "")}'])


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




def _preview(subject, line, browser=None):
    """Registry builder; texts are passed as callables so they are translated at render time."""
    return lambda: security_content(subject(), [line()], timezone.now(), '203.0.113.7', browser)


register('security_new_device')(_preview(
    lambda: _('Chepri: new sign-in from an unknown device'),
    lambda: _('Your account was signed in to from a device or browser we have not seen in the last 90 days.'),
    'Mozilla/5.0 (X11; Linux x86_64) <b>Preview</b>'))
register('security_password_changed')(_preview(
    lambda: _('Chepri: your password was changed'), lambda: _('The password of your account was changed.')))
register('security_recovery_code_used')(_preview(
    lambda: _('Chepri: a recovery code was used'), lambda: _('A recovery code was used to sign in to your account.')))
