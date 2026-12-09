from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings

from .auth import (
    EMAIL_CODE_SESSION_KEY,
    SECOND_FACTOR_SESSION_KEY,
    SIGNUP_MARK,
    has_code_record,
    has_factor_record,
)


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return bool(settings.ALLOW_REGISTRATION)

    def is_login_by_code_required(self, login):
        """E-mail code is the mandatory 2nd factor iff the user has no TOTP/WebAuthn.

        Users with TOTP/WebAuthn get allauth's MFA stage instead (never downgraded to an
        e-mail code). A fresh signup needs no further code: its mandatory e-mail verification
        (by code) already is the e-mail-code factor, see ``post_login``.
        """
        user = login.user
        if user is None or getattr(login, 'signup', False):
            return False
        addresses = EmailAddress.objects.filter(user=user)
        primary = addresses.filter(primary=True).first()
        # allauth aims every e-mail stage (this one *and* the verification stage that follows) at
        # the address typed into the login form – which may be an unverified side address or
        # ``User.email``. Pin it to the primary address so that password + proof of mailbox
        # ownership of the primary address is always required (Issue #29).
        if primary is not None:
            login.email = primary.email
        if is_mfa_enabled(user, [Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN]):
            return False
        if primary is None:
            # No primary address on record: fall back to any verified one, never password-only.
            fallback = addresses.filter(verified=True).order_by('pk').first()
            if fallback is None:
                return False
            login.email = fallback.email
        elif not primary.verified:
            # The (mandatory) e-mail verification of the primary address runs instead; that
            # session has no 2nd-factor mark, so session_auth keeps protected endpoints closed
            # until the next full login.
            return False
        # Passwordless e-mail-code login cannot start (blocked in middleware), so this stage
        # is only reached after a password authentication.
        return super().is_login_by_code_required(login)

    def authentication_failed(self, request, **credentials):
        from audit.signals import record_login_failure

        record_login_failure(request, credentials)
        super().authentication_failed(request, **credentials)

    def post_login(self, request, user, *, signup, **kwargs):
        # Reached only after every login stage (incl. the e-mail-code stage) completed.
        # Mark the session so session_auth accepts it without TOTP/WebAuthn.
        if signup:
            # Mandatory e-mail verification (by code) completed before this login, so a fresh signup
            # is password + e-mail code: the same 2nd factor as any login without TOTP/WebAuthn.
            if EmailAddress.objects.filter(user=user, primary=True, verified=True).exists():
                request.session[EMAIL_CODE_SESSION_KEY] = SIGNUP_MARK
                request.session[SECOND_FACTOR_SESSION_KEY] = True
        else:
            if has_code_record(request, user):
                request.session[EMAIL_CODE_SESSION_KEY] = True
            if has_factor_record(request, user):
                request.session[SECOND_FACTOR_SESSION_KEY] = True
        return super().post_login(request, user, signup=signup, **kwargs)


class MFAAdapter(DefaultMFAAdapter):
    def get_public_key_credential_rp_entity(self):
        entity = super().get_public_key_credential_rp_entity()
        entity['id'] = settings.WEBAUTHN_RP_ID
        return entity
