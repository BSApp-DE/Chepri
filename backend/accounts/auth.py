from allauth.account.internal.flows.login import get_authentication_records
from allauth.mfa.utils import is_mfa_enabled
import json

from allauth.mfa.models import Authenticator
from ninja.security import SessionAuth

# Set in AccountAdapter.post_login once the e-mail-code stage finished (users without TOTP/WebAuthn).
EMAIL_CODE_SESSION_KEY = 'chepri_email_code_2fa'
SIGNUP_MARK = 'signup'  # value of the key after signup (verification code replaces the login code)


def has_code_record(request, user):
    return any(r.get('method') == 'code' for r in get_authentication_records(request, user))


def has_second_factor(request, user):
    """Enrolled TOTP/WebAuthn/recovery factor, or a session that passed the mandatory e-mail code."""
    if user is None or not user.is_authenticated:
        return False
    if is_mfa_enabled(user):
        return True
    mark = request.session.get(EMAIL_CODE_SESSION_KEY)
    if mark == SIGNUP_MARK:
        return True
    return bool(mark) and has_code_record(request, user)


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
