"""Single send path for every Chepri e-mail (Issue #34).

Layout, logo, sender, subject and language are applied here, so allauth mails
(``accounts.adapters.AccountAdapter``) and own mails (``audit.notifications``) look the same.

A mail is described by a *content* dict (already translated, see ``resolve_locale``):
``subject``, ``heading``, ``paragraphs``, optional ``preheader``, ``code``, ``button``
(``{'label', 'url'}``), ``validity``, ``notice`` (``{'title', 'steps'}``, a "was this not you?" box), ``details`` (list of ``(label, value)``) and ``reason``.
"""

from email.utils import formataddr, parseaddr
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext as _

LOGO_PATH = Path(__file__).resolve().parent / 'assets' / 'logo.png'
LOGO_CID = 'chepri-logo'


def sender() -> str:
    """``Chepri <address>`` if DEFAULT_FROM_EMAIL is a bare address, else keep the configured name."""
    name, address = parseaddr(settings.DEFAULT_FROM_EMAIL)
    return formataddr((name or 'Chepri', address)) if address else settings.DEFAULT_FROM_EMAIL


def host_name(request=None) -> str:
    if settings.CHEPRI_ISSUER:
        return urlparse(settings.CHEPRI_ISSUER).netloc
    if request is not None:
        try:
            return request.get_host()
        except Exception:  # DisallowedHost etc.
            return ''
    return ''


def resolve_locale(*, user=None, email=None, request=None) -> str:
    """Language of the recipient: profile locale (user or lookup by any of their addresses),
    otherwise the request language, otherwise the project default. No HTTP-visible effect."""
    if user is None and email:
        from allauth.account.models import EmailAddress
        from django.contrib.auth import get_user_model

        row = EmailAddress.objects.filter(email__iexact=email).select_related('user').first()
        user = row.user if row else get_user_model().objects.filter(email__iexact=email).first()
    code = getattr(user, 'locale', None)
    if not code:
        code = translation.get_language_from_request(request) if request is not None else None
    return code or settings.LANGUAGE_CODE


def render_parts(content: dict, *, lang: str, host: str = '') -> tuple[str, str, str]:
    """Return ``(subject, text, html)`` for a content dict. Must run inside the right language."""
    context = {
        'lang': lang,
        'host': host,
        'reason': _('You are receiving this e-mail because of an action on your Chepri account.'),
        'paragraphs': [],
        'details': [],
        'preheader': '',
        **content,
    }
    if not context['preheader'] and context['paragraphs']:
        context['preheader'] = context['paragraphs'][0]
    context['subject'] = ' '.join(str(context['subject']).split())
    return (
        context['subject'],
        render_to_string('mail/base.txt', context).strip() + '\n',
        render_to_string('mail/base.html', context),
    )


class ChepriMail(EmailMultiAlternatives):
    """text/plain + (text/html with the inline logo as multipart/related) in multipart/alternative."""

    html = ''

    def _add_bodies(self, msg):
        msg.set_content(self.body, charset='utf-8')
        msg.add_alternative(self.html, subtype='html', charset='utf-8')
        html_part = msg.get_payload()[1]
        html_part.add_related(
            LOGO_PATH.read_bytes(),
            'image',
            'png',
            cid=f'<{LOGO_CID}>',
            disposition='inline',
            filename='chepri.png',
        )
        return msg


def build_message(to, content: dict, *, lang: str, request=None) -> ChepriMail:
    to = [to] if isinstance(to, str) else list(to)
    subject, text, html = render_parts(content, lang=lang, host=host_name(request))
    msg = ChepriMail(subject, text, sender(), to)
    msg.html = html
    return msg


def send(to, content_fn, *, user=None, request=None, fail_silently=False) -> ChepriMail:
    """Render ``content_fn()`` in the recipient's language and hand it to the outbox (Issue #38).

    With ``MAIL_ASYNC=False`` (tests) the mail is sent synchronously instead."""
    primary = to if isinstance(to, str) else to[0]
    lang = resolve_locale(user=user, email=primary, request=request)
    with translation.override(lang):
        msg = build_message(to, content_fn(), lang=translation.get_language() or lang, request=request)
    return dispatch(msg, fail_silently=fail_silently)


def dispatch(msg, *, fail_silently=False):
    """The only way a rendered mail leaves Chepri: the async outbox (Issue #38), or – with
    ``MAIL_ASYNC=False`` (tests) – synchronously. Also used for every allauth mail
    (``AccountAdapter.send_mail``, Issue #43), so an SMTP outage never breaks a request."""
    if not getattr(settings, 'MAIL_ASYNC', True):
        msg.send(fail_silently=fail_silently)
        return msg
    from . import outbox

    try:
        outbox.enqueue(msg)
    except Exception:
        if not fail_silently:
            raise
    return msg
