from allauth.mfa.utils import is_mfa_enabled
from ninja.security import SessionAuth


class MFASessionAuth(SessionAuth):
    """Django session + CSRF (unsafe methods). Denies users who have not enrolled an MFA factor."""

    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is not None and is_mfa_enabled(user):
            return user
        return None


# Every endpoint needs `session_auth` (or stricter); `auth=None` only for deliberately public ones.
session_auth = MFASessionAuth()
# Logged-in session without the MFA requirement (only for /auth/me so the SPA can show enrolment).
session_auth_no_mfa = SessionAuth()
