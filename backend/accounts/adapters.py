from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.mfa.adapter import DefaultMFAAdapter
from django.conf import settings
from django.http import JsonResponse


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return bool(settings.ALLOW_REGISTRATION)

    def pre_login(self, request, user, *, signup, **kwargs):
        response = super().pre_login(request, user, signup=signup, **kwargs)
        if response is not None:
            return response
        # MFA is mandatory: a user without any second factor/passkey cannot start a session.
        # A fresh signup (verified e-mail) may log in once to enrol a factor; until then
        # session_auth (accounts/auth.py) denies every protected API endpoint.
        from allauth.mfa.utils import is_mfa_enabled

        if not signup and not is_mfa_enabled(user):
            raise ImmediateHttpResponse(
                JsonResponse(
                    {'status': 403, 'errors': [{'code': 'mfa_required', 'message': 'MFA required'}]},
                    status=403,
                )
            )
        return None


class MFAAdapter(DefaultMFAAdapter):
    def get_public_key_credential_rp_entity(self):
        entity = super().get_public_key_credential_rp_entity()
        entity['id'] = settings.WEBAUTHN_RP_ID
        return entity
