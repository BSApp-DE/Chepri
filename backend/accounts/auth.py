import json

from allauth.account.internal.flows.login import get_authentication_records

from allauth.mfa.models import Authenticator
from ninja.security import SessionAuth

# Set in AccountAdapter.post_login once the e-mail-code stage finished (users without TOTP/WebAuthn).
EMAIL_CODE_SESSION_KEY = 'chepri_email_code_2fa'
# Set in AccountAdapter.post_login: this very session completed an allauth login incl. 2nd factor
# (TOTP/WebAuthn/recovery via the MFA stage, or the e-mail code). Logins that bypass allauth
# (e.g. Django admin's own login form) never set it.
SECOND_FACTOR_SESSION_KEY = 'chepri_2fa_passed'
SIGNUP_MARK = 'signup'  # value of the key after signup (verification code replaces the login code)


def has_code_record(request, user):
    return any(r.get('method') == 'code' for r in get_authentication_records(request, user))


def has_factor_record(request, user):
    """allauth recorded a completed 2nd factor (MFA stage incl. passkey, or e-mail code) this login."""
    return any(
        r.get('method') in ('mfa', 'code') for r in get_authentication_records(request, user)
    )


def session_passed_second_factor(request, user):
    """True only if *this session* went through the 2nd-factor stage (not merely: user enrolled one)."""
    if user is None or not user.is_authenticated:
        return False
    session = getattr(request, 'session', None)
    return session is not None and session.get(SECOND_FACTOR_SESSION_KEY) is True


def has_enrolled_factor(user) -> bool:
    """User has a TOTP or WebAuthn authenticator set up (recovery codes alone do not count)."""
    return Authenticator.objects.filter(
        user=user, type__in=(Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN)
    ).exists()


def has_second_factor(request, user):
    """Session proof of a completed 2nd factor (TOTP/WebAuthn/recovery or the mandatory e-mail code)."""
    return session_passed_second_factor(request, user)


class MFASessionAuth(SessionAuth):
    """Django session + CSRF (unsafe methods). Denies users who have not enrolled an MFA factor."""

    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is not None and has_second_factor(request, user):
            return user
        return None


# Every endpoint needs `session_auth` (or stricter); `auth=None` only for deliberately public ones.
session_auth = MFASessionAuth()
# Logged-in session without the MFA requirement (only for /auth/me so the SPA can show enrolment).
session_auth_no_mfa = SessionAuth()


def would_lose_last_login_method(request) -> bool:
    """True if deleting the passkeys named in the request body leaves no password and no passkey."""
    user = request.user
    if not user.is_authenticated:
        return False  # allauth answers 401 itself
    if user.has_usable_password():
        return False
    try:
        ids = json.loads(request.body or b'{}').get('authenticators') or []
        ids = {int(i) for i in ids}
    except (ValueError, TypeError, AttributeError):
        return False  # malformed: allauth rejects it with 400
    remaining = Authenticator.objects.filter(user=user, type=Authenticator.Type.WEBAUTHN).exclude(
        pk__in=ids
    )
    return not remaining.exists()
