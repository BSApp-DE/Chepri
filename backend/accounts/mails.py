"""Content of the allauth mails (Issue #34), rendered through ``mailing.service``."""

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


def login_code(code):
    return {
        'subject': _('Your Chepri sign-in code'),
        'heading': _('Your sign-in code'),
        'paragraphs': [_('Enter this code in your open browser window to finish signing in.')],
        'code': code,
        'validity': _('The code is valid for 3 minutes. Never share it with anyone.'),
        'reason': _('You are receiving this e-mail because someone is signing in to your Chepri account. If this was not you, you can ignore this message.'),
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
        content['validity'] = _('Never share this code with anyone.')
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
        'validity': _('If you did not request this, you can ignore this message; your password stays unchanged.'),
        'reason': _('You are receiving this e-mail because a password reset was requested for your Chepri account.'),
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
        return password_reset(context['password_reset_url'])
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
