"""Content of the allauth mails (Issue #34), rendered through ``mailing.service``."""

import contextlib
import contextvars

from allauth.account import app_settings as allauth_settings
from django.conf import settings
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django.utils.translation import gettext as _

from mailing.registry import register

CODE_PREFIXES = {
    'account/email/login_code': 'login',
    'account/email/password_reset_code': 'reset',
}
CONFIRM_PREFIXES = {
    'account/email/email_confirmation',
    'account/email/email_confirmation_signup',
    'account/email/email_confirm',
}


# Variant of the password-reset mail (Issue #35). Set server-side only (``mail_kind``), never
# derived from client input; default is the self-service reset.
_MAIL_KIND = contextvars.ContextVar('chepri_reset_mail_kind', default='reset')


@contextlib.contextmanager
def mail_kind(kind):
    """``'invitation'`` or ``'admin_reset'`` for the next ``request_password_reset`` call."""
    token = _MAIL_KIND.set(kind)
    try:
        yield
    finally:
        _MAIL_KIND.reset(token)


def current_kind():
    return _MAIL_KIND.get()


def _duration(seconds):
    """Human readable validity (minutes, hours or days) from a settings value."""
    seconds = int(seconds)
    if seconds % 86400 == 0 and seconds >= 86400:
        n = seconds // 86400
        return (_('%(n)d day') if n == 1 else _('%(n)d days')) % {'n': n}
    if seconds % 3600 == 0 and seconds >= 3600:
        n = seconds // 3600
        return (_('%(n)d hour') if n == 1 else _('%(n)d hours')) % {'n': n}
    n = max(1, round(seconds / 60))
    return (_('%(n)d minute') if n == 1 else _('%(n)d minutes')) % {'n': n}


def login_code(code):
    return {
        'subject': _('Your Chepri sign-in code'),
        'heading': _('Your sign-in code'),
        'paragraphs': [_('Enter this code in your open browser window to finish signing in.')],
        'code': code,
        'validity': _('The code is valid for %(duration)s. Never share it with anyone.')
        % {'duration': _duration(settings.ACCOUNT_LOGIN_BY_CODE_TIMEOUT)},
        'reason': _('You are receiving this e-mail because someone entered the correct password of your Chepri account. If this was not you, ignore this message and change your password.'),
    }


def reset_code(code):
    return {
        'subject': _('Your Chepri password reset code'),
        'heading': _('Reset your password'),
        'paragraphs': [_('Enter this code in your open browser window to choose a new password.')],
        'code': code,
        'validity': _('Never share this code with anyone.'),
        'reason': _('You are receiving this e-mail because a password reset was requested for your Chepri account. If this was not you, you can ignore this message.'),
    }


def email_confirmation(code=None, url=None):
    content = {
        'subject': _('Confirm your e-mail address'),
        'heading': _('Confirm your e-mail address'),
        'reason': _('You are receiving this e-mail because this address was used for a Chepri account. If this was not you, you can ignore this message.'),
    }
    if code:
        content['paragraphs'] = [_('Enter this code in your open browser window to confirm your e-mail address.')]
        content['code'] = code
        content['validity'] = _('The code is valid for %(duration)s. Never share it with anyone.') % {
            'duration': _duration(allauth_settings.EMAIL_VERIFICATION_BY_CODE_TIMEOUT)
        }
    else:
        content['paragraphs'] = [_('Confirm that this address belongs to you.')]
        content['button'] = {'label': _('Confirm e-mail address'), 'url': url}
    return content


def password_reset(url):
    return {
        'subject': _('Reset your Chepri password'),
        'heading': _('Reset your password'),
        'paragraphs': [_('Someone requested a password reset for your account. Use the button to choose a new password.')],
        'button': {'label': _('Choose a new password'), 'url': url},
        'validity': _('The link is valid for %(duration)s. If you did not request this, you can ignore this message; your password stays unchanged.')
        % {'duration': _duration(settings.PASSWORD_RESET_TIMEOUT)},
        'reason': _('You are receiving this e-mail because a password reset was requested for your Chepri account.'),
    }


def invitation(url):
    return {
        'subject': _('You have been invited to Chepri'),
        'heading': _('Welcome to Chepri'),
        'paragraphs': [
            _('An administrator created a Chepri account for you. Chepri is the central sign-in for your organisation\'s apps.'),
            _('Use the button to set your password. Afterwards you can sign in and set up a passkey or an authenticator app.'),
        ],
        'button': {'label': _('Set password'), 'url': url},
        'validity': _('The link is valid for %(duration)s. After that, ask an administrator to send you a new invitation.')
        % {'duration': _duration(settings.PASSWORD_RESET_TIMEOUT)},
        'reason': _('You are receiving this e-mail because an administrator invited you to Chepri. If you do not expect this, you can ignore it.'),
    }


def admin_reset(url):
    return {
        'subject': _('Your Chepri password was reset by an administrator'),
        'heading': _('Your password was reset'),
        'paragraphs': [
            _('An administrator reset your password. Your old password no longer works and you were signed out of all devices.'),
            _('Use the button to choose a new password.'),
        ],
        'button': {'label': _('Choose a new password'), 'url': url},
        'validity': _('The link is valid for %(duration)s. After that, ask an administrator to send you a new link.')
        % {'duration': _duration(settings.PASSWORD_RESET_TIMEOUT)},
        'reason': _('You are receiving this e-mail because an administrator reset the password of your Chepri account.'),
    }


def unknown_account(signup_url=None):
    content = {
        'subject': _('Password reset requested'),
        'heading': _('No account found'),
        'paragraphs': [_('A password reset was requested for this e-mail address, but there is no Chepri account for it.')],
        'reason': _('You are receiving this e-mail because this address was entered in a password reset form. If this was not you, you can ignore this message.'),
    }
    if signup_url and settings.ALLOW_REGISTRATION:
        content['paragraphs'].append(_('If you want to create an account, you can sign up.'))
        content['button'] = {'label': _('Sign up'), 'url': signup_url}
    return content


def account_already_exists(password_reset_url):
    return {
        'subject': _('Chepri account already exists'),
        'heading': _('You already have an account'),
        'paragraphs': [_('Someone tried to sign up with this e-mail address, but a Chepri account already exists for it. If it was you, you can reset your password.')],
        'button': {'label': _('Reset password'), 'url': password_reset_url},
        'reason': _('You are receiving this e-mail because this address was used to sign up. If this was not you, you can ignore this message.'),
    }


def generic(template_prefix, context, request, subject):
    """Any other allauth mail: its plain-text body is split into paragraphs inside the layout."""
    try:
        body = render_to_string(f'{template_prefix}_message.txt', context, request).strip()
    except TemplateDoesNotExist:
        body = ''
    return {
        'subject': subject,
        'heading': subject,
        'paragraphs': [p.strip() for p in body.split('\n\n') if p.strip()],
    }


def content_for(template_prefix, context, request, subject):
    if template_prefix in CODE_PREFIXES and context.get('code'):
        build = login_code if CODE_PREFIXES[template_prefix] == 'login' else reset_code
        return build(context['code'])
    if template_prefix in CONFIRM_PREFIXES and (context.get('code') or context.get('activate_url')):
        return email_confirmation(context.get('code'), context.get('activate_url'))
    if template_prefix == 'account/email/password_reset_key' and context.get('password_reset_url'):
        build = {'invitation': invitation, 'admin_reset': admin_reset}.get(context.get('chepri_kind'), password_reset)
        return build(context['password_reset_url'])
    if template_prefix == 'account/email/unknown_account':
        return unknown_account(context.get('signup_url'))
    if template_prefix == 'account/email/account_already_exists':
        return account_already_exists(context.get('password_reset_url'))
    return generic(template_prefix, context, request, subject)


@register('login_code')
def _preview_login_code():
    return login_code('ABCD-EFGH')


@register('reset_code')
def _preview_reset_code():
    return reset_code('ABCD-EFGH')


@register('email_confirmation_code')
def _preview_confirm_code():
    return email_confirmation(code='ABCD-EFGH')


@register('email_confirmation_link')
def _preview_confirm_link():
    return email_confirmation(url='https://chepri.example.com/verify-email/KEY')


@register('password_reset')
def _preview_password_reset():
    return password_reset('https://chepri.example.com/reset-password/KEY')


@register('invitation')
def _preview_invitation():
    return invitation('https://chepri.example.com/reset-password/KEY')


@register('admin_reset')
def _preview_admin_reset():
    return admin_reset('https://chepri.example.com/reset-password/KEY')


@register('unknown_account')
def _preview_unknown_account():
    return unknown_account('https://chepri.example.com/signup')


@register('account_already_exists')
def _preview_account_already_exists():
    return account_already_exists('https://chepri.example.com/reset-password')
