import re

class PermissionsPolicyMiddleware:
    """Set a restrictive Permissions-Policy header.

    publickey-credentials-get/create are deliberately NOT blocked (WebAuthn/passkeys).
    """

    POLICY = 'camera=(), microphone=(), geolocation=(), payment=()'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault('Permissions-Policy', self.POLICY)
        return response


class AvatarUploadLimitMiddleware:
    """Reject oversized image uploads (avatar 2 MB, app logo 1 MB) by Content-Length before the
    body is parsed/spooled."""

    LIMITS = (
        (re.compile(r'^/api/me/avatar$'), 2 * 1024 * 1024, 'Image too large (max 2 MB)'),
        (re.compile(r'^/api/apps/[^/]+/logo$'), 1024 * 1024, 'Image too large (max 1 MB)'),
    )
    OVERHEAD = 64 * 1024  # multipart overhead

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'POST':
            for pattern, limit, message in self.LIMITS:
                if pattern.match(request.path):
                    try:
                        length = int(request.META.get('CONTENT_LENGTH') or 0)
                    except ValueError:
                        length = 0
                    if length > limit + self.OVERHEAD:
                        from django.http import JsonResponse

                        return JsonResponse({'detail': message}, status=413)
        return self.get_response(request)


class BlockStandaloneCodeLoginMiddleware:
    """A mailed code alone is one factor: forbid passwordless login-by-code and code reauth.

    The e-mail code stays available as 2nd factor after the password (confirm/resend endpoints).
    """

    BLOCKED = (
        '/api/_allauth/browser/v1/auth/code/request',
        '/api/_allauth/browser/v1/auth/reauthenticate/code/request',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.rstrip('/') in self.BLOCKED:
            from django.http import JsonResponse

            return JsonResponse(
                {'status': 404, 'errors': [{'code': 'not_found', 'message': 'Not found'}]},
                status=404,
            )
        return self.get_response(request)


class LastLoginMethodMiddleware:
    """Never let an account end up without any way to sign in.

    allauth headless does not consult ``MFAAdapter.can_delete_authenticator`` when removing
    passkeys, so the check is enforced here: deleting passkeys is refused when the user would
    afterwards have neither a usable password nor a remaining passkey.
    """

    PATH = '/api/_allauth/browser/v1/account/authenticators/webauthn'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'DELETE' and request.path.rstrip('/') == self.PATH:
            from accounts.auth import would_lose_last_login_method

            if would_lose_last_login_method(request):
                from django.http import JsonResponse

                return JsonResponse(
                    {
                        'status': 400,
                        'errors': [
                            {
                                'code': 'last_login_method',
                                'message': 'The last login method cannot be removed.',
                            }
                        ],
                    },
                    status=400,
                )
        return self.get_response(request)


class OIDCAuthorizeHardeningMiddleware:
    """OIDC policy that allauth only enforces partially (Issue #10).

    - Authorize: ``response_type`` must be exactly ``code`` (no implicit/hybrid) and PKCE with
      ``S256`` is mandatory for EVERY client (allauth requires PKCE for public clients only,
      and accepts missing challenges for confidential ones).
    - Token: only ``authorization_code`` and ``refresh_token`` grants (no password,
      client_credentials, device_code).
    - Device flow endpoints are disabled (404).
    Errors are rendered locally (never redirected) because the redirect_uri is not yet validated.
    """

    AUTHORIZE = '/identity/o/authorize'
    LOGOUT = '/identity/o/logout'
    TOKEN = '/identity/o/api/token'
    DISABLED = ('/identity/o/device', '/identity/o/api/device/code')
    GRANTS = ('authorization_code', 'refresh_token')

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _error(status, error, description):
        from django.http import JsonResponse

        response = JsonResponse({'error': error, 'error_description': description}, status=status)
        response['Cache-Control'] = 'no-store'
        return response

    @staticmethod
    def _user_allowed(request, params):
        """Access-control hook (adapter.is_user_allowed): deny inactive / not permitted users."""
        from allauth.idp.oidc.adapter import get_adapter
        from allauth.idp.oidc.models import Client

        client = Client.objects.filter(pk=params.get('client_id', '')).first()
        return client is not None and get_adapter().is_user_allowed(request.user, client)

    @staticmethod
    def _refresh_allowed(request) -> bool:
        """Re-check the access hook at refresh time (e.g. user left a required group)."""
        from allauth.idp.oidc.adapter import get_adapter
        from allauth.idp.oidc.models import Token

        value = request.POST.get('refresh_token')
        if not value:
            return True  # allauth/oauthlib reject the malformed request themselves
        token = Token.objects.all().lookup(Token.Type.REFRESH_TOKEN, value)
        if token is None:
            return True  # unknown/expired: allauth answers invalid_grant
        return bool(token.user) and get_adapter().is_user_allowed(token.user, token.client)

    def __call__(self, request):
        path = request.path.rstrip('/')
        if path in self.DISABLED:
            return self._error(404, 'not_found', 'Not found')
        if path == self.AUTHORIZE and request.method == 'GET':
            params = request.GET
            if params.get('response_type') != 'code':
                return self._error(
                    400, 'unsupported_response_type', 'Only response_type=code is supported'
                )
            if not params.get('code_challenge') or params.get('code_challenge_method') != 'S256':
                return self._error(
                    400, 'invalid_request', 'PKCE with code_challenge_method=S256 is required'
                )
            if request.user.is_authenticated and not self._user_allowed(request, params):
                return self._error(403, 'access_denied', 'User is not allowed to use this client')
        if path == self.TOKEN and request.method == 'POST':
            grant = request.POST.get('grant_type')
            if grant not in self.GRANTS:
                return self._error(400, 'unsupported_grant_type', 'Unsupported grant_type')
            if grant == 'refresh_token' and not self._refresh_allowed(request):
                return self._error(400, 'invalid_grant', 'The refresh token is no longer valid')
        response = self.get_response(request)
        if path in (self.AUTHORIZE, self.LOGOUT) and response.status_code in (301, 302, 303):
            self._allow_form_action_redirect(response)
        return response

    @staticmethod
    def _allow_form_action_redirect(response):
        """Browsers apply ``form-action`` to the redirect that follows a form POST (consent /
        logout confirmation). The Location here was validated against the client's registered
        (post-logout) redirect URIs by allauth, so allow exactly its origin for this response."""
        from urllib.parse import urlsplit

        from django.conf import settings

        parts = urlsplit(response['Location'])
        if parts.scheme in ('http', 'https') and parts.netloc:
            csp = dict(settings.SECURE_CSP)
            csp['form-action'] = [*csp.get('form-action', []), f'{parts.scheme}://{parts.netloc}']
            response._csp_config = csp
