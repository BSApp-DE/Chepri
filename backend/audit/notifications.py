"""Security e-mails (DE/EN per user locale), sent through ``mailing.service`` in the shared layout.

Deliberately **no links** (Issue #36): nobody should get used to clicking in security mails. The
"was this not you?" box names concrete steps and the Chepri host as plain text. Never any secrets.
"""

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
MAX_VALUE = 200  # dynamic values (user agent, e-mail addresses, …) are cut to this length


def _primary_email(user) -> str:
    from allauth.account.models import EmailAddress

    addr = EmailAddress.objects.filter(user=user, primary=True, verified=True).first()
    return addr.email if addr else user.email


def _clip(value) -> str:
    value = ' '.join(str(value).split())
    return value if len(value) <= MAX_VALUE else value[: MAX_VALUE - 1] + '…'


def _notice():
    return {
        'title': _('Was this not you?'),
        'steps': [
            _('Change your password immediately.'),
            _('Review your passkeys, authenticator apps and active sessions in your security settings and remove anything you do not recognise.'),
            _('Contact your administrator if you cannot sign in any more.'),
        ],
    }


def security_content(subject, lines, when, ip=None, browser=None):
    """Content dict of a security mail (shared by sending and ``preview_mails``)."""
    subject = str(subject)
    heading = subject.removeprefix('Chepri: ').removeprefix('Chepri:').strip()
    details = [(_('Time'), timezone.localtime(when).strftime('%Y-%m-%d %H:%M %Z'))]
    if ip:
        details.append(('IP', _clip(ip)))
    if browser:
        details.append((_('Browser'), _clip(browser)))
    return {
        'subject': subject,
        'heading': heading[:1].upper() + heading[1:],
        'paragraphs': [str(line) for line in lines if line],
        'details': details,
        'notice': _notice(),
        'reason': _('You are receiving this security notice because of an event on your Chepri account.'),
    }


def admin_content(subject, text, target_email, target_sub, actor_email, when):
    """Content dict of the notice to Chepri-Admins about a changed administrator account."""
    subject = str(subject)
    details = [
        (_('Time'), timezone.localtime(when).strftime('%Y-%m-%d %H:%M %Z')),
        (_('Affected account'), _clip(target_email)),
        ('sub', _clip(target_sub)),
    ]
    if actor_email:
        details.append((_('Performed by'), _clip(actor_email)))
    return {
        'subject': subject,
        'heading': subject.removeprefix('Chepri: ').strip().capitalize(),
        'paragraphs': [str(text)],
        'details': details,
        'notice': {
            'title': _('Was this change not expected?'),
            'steps': [
                _('Check with the administrator named above whether the change was intended.'),
                _('If not, review the account and the audit log and secure the account.'),
            ],
        },
        'reason': _('You are receiving this security notice because you are a Chepri administrator.'),
    }


def _deliver(user, to, content_fn):
    to = to or _primary_email(user)
    if not to:
        return
    try:
        mail_service.send(to, content_fn, user=user)
    except Exception:
        log.exception('could not send security e-mail')


def _send(user, subject, lines, to=None, event=None, browser=None):
    """``subject``/``lines`` may be callables (evaluated in the recipient's language) or strings."""
    _deliver(
        user,
        to,
        lambda: security_content(
            subject() if callable(subject) else subject,
            [line() if callable(line) else line for line in lines],
            event.timestamp if event else timezone.now(),
            event.ip if event else None,
            browser,
        ),
    )


def _t(user, fn):
    """Evaluate translated text in the user's language."""
    with translation.override(user.locale or settings.LANGUAGE_CODE):
        return fn()


# --- texts (callables, translated at render time) --------------------------------------------

def _t_new_device():
    return (_('Chepri: new sign-in from an unknown device'),
            _('Your account was signed in to from a device or browser we have not seen in the last 90 days.'))


def _t_password(kind):
    if kind == 'reset':
        return (_('Chepri: your password was reset'), _('The password of your account was reset.'))
    if kind == 'set':
        return (_('Chepri: a password was set'), _('A password was set for your account.'))
    return (_('Chepri: your password was changed'), _('The password of your account was changed.'))


def _t_email_changed():
    return (_('Chepri: your e-mail address was changed'),
            _('The primary e-mail address of your account was changed. This message goes to the previous address.'))


def _t_authenticator(added, kind):
    names = {
        'totp': _('authenticator app (TOTP)'),
        'webauthn': _('passkey'),
        'recovery_codes': _('recovery codes'),
    }
    name = names.get(kind) or _('security method')
    if kind == 'recovery_codes':
        return _('Chepri: recovery codes regenerated'), _('Your recovery codes were regenerated.')
    if added:
        return _('Chepri: sign-in method added'), _('A sign-in method was added: %(name)s.') % {'name': name}
    return _('Chepri: sign-in method removed'), _('A sign-in method was removed: %(name)s.') % {'name': name}


def _t_recovery_used():
    return (_('Chepri: a recovery code was used'), _('A recovery code was used to sign in to your account.'))


ADMIN_TEXTS = {
    'reactivated': lambda: _('An administrator account was reactivated.'),
    'mfa_reset': lambda: _('The second factors of an administrator account were reset.'),
    'email_changed': lambda: _('The primary e-mail address of an administrator account was changed.'),
}


def _t_admin_subject():
    return _('Chepri: administrator account changed')


# --- triggers (recipients and conditions unchanged) ------------------------------------------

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
    _send(user, lambda: _t_new_device()[0], [lambda: _t_new_device()[1]], event=event,
          browser=event.user_agent or '-')


def notify_password_changed(user, event):
    if event.event_type == AuditEvent.Type.PASSWORD_RESET:
        kind = 'reset'
    elif event.data.get('initial'):
        kind = 'set'
    else:
        kind = 'changed'
    _send(user, lambda: _t_password(kind)[0], [lambda: _t_password(kind)[1]], event=event)


def notify_email_changed(user, old_address, event):
    _send(user, lambda: _t_email_changed()[0], [lambda: _t_email_changed()[1]], to=old_address, event=event)


def notify_admins_account_change(target, action, actor):
    """Tell every active Chepri-Admin that an admin account was reactivated / reset (Issue #28)."""
    from apps_registry.models import ADMIN_GROUP
    from django.contrib.auth import get_user_model

    log.warning('admin account %s: sub=%s by user=%s', action, target.sub, getattr(actor, 'pk', None))
    when = timezone.now()
    for admin in get_user_model().objects.filter(is_active=True, groups__name=ADMIN_GROUP).distinct():
        _deliver(
            admin,
            None,
            lambda: admin_content(
                _t_admin_subject(), ADMIN_TEXTS[action](), target.email, target.sub,
                getattr(actor, 'email', ''), when,
            ),
        )


def notify_authenticator(user, added, kind, event):
    _send(user, lambda: _t_authenticator(added, kind)[0], [lambda: _t_authenticator(added, kind)[1]], event=event)


def notify_recovery_code_used(user, event):
    _send(user, lambda: _t_recovery_used()[0], [lambda: _t_recovery_used()[1]], event=event)


# --- preview command (dummy data only) -------------------------------------------------------

_DUMMY_UA = 'Mozilla/5.0 (X11; Linux x86_64) <b>Preview</b>'


def _preview(texts, browser=None):
    return lambda: security_content(texts()[0], [texts()[1]], timezone.now(), '203.0.113.7', browser)


register('security_new_device')(_preview(_t_new_device, _DUMMY_UA))
register('security_password_changed')(_preview(lambda: _t_password('changed')))
register('security_password_set')(_preview(lambda: _t_password('set')))
register('security_password_reset')(_preview(lambda: _t_password('reset')))
register('security_email_changed')(_preview(_t_email_changed))
register('security_authenticator_added')(_preview(lambda: _t_authenticator(True, 'webauthn')))
register('security_authenticator_removed')(_preview(lambda: _t_authenticator(False, 'totp')))
register('security_recovery_codes_regenerated')(_preview(lambda: _t_authenticator(True, 'recovery_codes')))
register('security_recovery_code_used')(_preview(_t_recovery_used))


def _admin_preview(action):
    return lambda: admin_content(
        _t_admin_subject(), ADMIN_TEXTS[action](), 'admin2@example.com',
        '00000000-0000-0000-0000-000000000000', 'admin1@example.com', timezone.now(),
    )


for _action in ADMIN_TEXTS:
    register(f'security_admin_{_action}')(_admin_preview(_action))
