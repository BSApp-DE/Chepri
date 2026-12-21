"""Custom allauth signup form (``ACCOUNT_SIGNUP_FORM_CLASS``, Issue #42).

allauth's headless ``SignupInput`` (password) and ``SignupWebAuthnInput`` (passkey) both derive
from ``BaseSignupForm``, which derives from this class – so one check covers both signup paths.
Order: proof of work → honeypot → limits (only counted for requests that passed the bot check).
Error codes are generic and never say whether the address exists (ACCOUNT_PREVENT_ENUMERATION).
"""

import hashlib

from allauth.core import context
from django import forms
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from audit.service import client_ip, record

from . import challenge, limits

BOT_CHECK_FAILED = 'bot_check_failed'
SIGNUP_LIMITED = 'signup_limited'
AUDIT_THROTTLE_SECONDS = 60


def _audit_blocked(request, reason: str) -> None:
    """Audit a blocked signup, at most once per minute per IP and reason (no log flooding)."""
    ip = client_ip(request) or ''
    key = 'chepri:signup_blocked:' + hashlib.sha256(f'{ip}|{reason}'.encode()).hexdigest()
    if cache.add(key, 1, timeout=AUDIT_THROTTLE_SECONDS):
        record('signup_blocked', request, reason=reason)


class ChepriSignupForm(forms.Form):
    # Base64 ALTCHA payload ({challenge, solution}) from the browser's proof-of-work worker.
    altcha = forms.CharField(required=False, max_length=4096)
    # Honeypot: hidden in the UI, must stay empty.
    website = forms.CharField(required=False, max_length=200)

    def clean(self):
        cleaned = super().clean()
        request = context.request
        if not challenge.verify(cleaned.get('altcha') or ''):
            self._block(request, 'bot_check', 'altcha', BOT_CHECK_FAILED)
            return cleaned
        if cleaned.get('website'):
            self._block(request, 'honeypot', 'altcha', BOT_CHECK_FAILED)
            return cleaned
        email = cleaned.get('email')
        if email and request is not None and not limits.consume_signup(request, email):
            self._block(request, 'rate_limit', 'email', SIGNUP_LIMITED)
        return cleaned

    def _block(self, request, reason: str, field: str, code: str) -> None:
        message = (
            _('Too many signup attempts. Please try again later.')
            if code == SIGNUP_LIMITED
            else _('The automatic browser check failed. Please try again.')
        )
        self.add_error(field, forms.ValidationError(message, code=code))
        _audit_blocked(request, reason)

    def signup(self, request, user):
        """Required by allauth for custom signup forms; nothing to store."""
