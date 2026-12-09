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
                if pattern.match(request.path_info):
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
        if request.path_info.rstrip('/') in self.BLOCKED:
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
        if request.method == 'DELETE' and request.path_info.rstrip('/') == self.PATH:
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


class SecondFactorProofMiddleware:
    """Ends logged-in sessions without proof of a completed 2nd factor for users who enrolled one
    (Issue #29). Such a session can only stem from a login that bypassed allauth (e.g. the former
    Django-admin login form); allauth's headless endpoints (reauth, authenticators, e-mail) do not
    know the proof flag, so the session must not stay usable there either."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            from accounts.auth import has_enrolled_factor, session_passed_second_factor

            if not session_passed_second_factor(request, user) and has_enrolled_factor(user):
                from django.contrib.auth import logout

                logout(request)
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
    def _authorize_error(request, status, key, client_id=None):
        """Browser navigation to authorize: a Chepri-styled page (never a redirect: the
        redirect_uri is not validated yet). Only a fixed, translated message is shown."""
        from allauth.idp.oidc.models import Client
        from django.shortcuts import render

        from oidc.templatetags.idp_ui import app_identity

        client = Client.objects.filter(pk=client_id).first() if client_id else None
        response = render(
            request,
            'idp/oidc/error.html',
            {'error_key_override': key, 'app': app_identity(client)},
            status=status,
        )
        response['Cache-Control'] = 'no-store'
        return response

    @staticmethod
    def _valid_client_request(params) -> bool:
        """client_id exists and redirect_uri is registered exactly (anything else gets allauth's
        own error page; a forced re-login must not be triggerable by arbitrary links)."""
        from allauth.idp.oidc.models import Client

        client = Client.objects.filter(pk=params.get('client_id', '')[:255]).first()
        return client is not None and params.get('redirect_uri') in client.get_redirect_uris()

    @staticmethod
    def _force_login(request):
        """``prompt=login``: allauth would redirect to its (non-mounted, headless-only) account
        views and crash. Instead end the Chepri session and send the user to the SPA login with
        the authorize URL (minus ``login`` from ``prompt``) as ``next`` — full re-authentication
        incl. 2nd factor."""
        from urllib.parse import parse_qsl, urlencode

        from django.contrib.auth import logout
        from django.http import HttpResponseRedirect

        pairs = []
        for key, value in parse_qsl(request.META.get('QUERY_STRING', ''), keep_blank_values=True):
            if key == 'prompt':
                value = ' '.join(p for p in value.split() if p != 'login')
                if not value:
                    continue
            pairs.append((key, value))
        next_url = f'{request.path}?{urlencode(pairs)}'
        if request.user.is_authenticated:
            logout(request)
        return HttpResponseRedirect(f'/login?{urlencode({"next": next_url})}')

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

    @staticmethod
    def _code_allowed(request) -> bool:
        """Re-check the access hook when the authorization code is redeemed."""
        from allauth.idp.oidc.adapter import get_adapter
        from allauth.idp.oidc.models import Token

        value = request.POST.get('code')
        if not value:
            return True  # allauth/oauthlib reject the malformed request themselves
        token = Token.objects.all().lookup(Token.Type.AUTHORIZATION_CODE, value)
        if token is None:
            return True  # unknown/expired/used: allauth answers invalid_grant
        return bool(token.user) and get_adapter().is_user_allowed(token.user, token.client)

    def __call__(self, request):
        from accounts.auth import session_passed_second_factor

        path = request.path_info.rstrip('/')
        if path in self.DISABLED:
            return self._error(404, 'not_found', 'Not found')
        if path == self.AUTHORIZE:
            # Django maps HEAD to get(): the policy must apply to it as well (Issue #27).
            if request.method not in ('GET', 'HEAD', 'POST'):
                return self._authorize_error(request, 405, 'invalid_request')
            if (
                request.method == 'POST'
                and request.user.is_authenticated
                and not session_passed_second_factor(request, request.user)
            ):
                return self._authorize_error(request, 403, 'access_denied')
            if request.method in ('GET', 'HEAD'):
                params = request.GET
                if params.get('response_type') != 'code':
                    return self._authorize_error(request, 400, 'invalid_request')
                if params.get('response_mode', 'query') != 'query':
                    # fragment/form_post: the code would bypass ClientSession/sid + audit (Issue #31)
                    return self._authorize_error(request, 400, 'invalid_request')
                if (
                    not params.get('code_challenge')
                    or params.get('code_challenge_method') != 'S256'
                ):
                    return self._authorize_error(request, 400, 'invalid_request')
                if 'login' in params.get('prompt', '').split():
                    if not self._valid_client_request(params):
                        # allauth would crash on its non-mounted reauth URLs before validating
                        return self._authorize_error(request, 400, 'invalid_redirect_uri')
                    return self._force_login(request)
                if request.user.is_authenticated and not session_passed_second_factor(
                    request, request.user
                ):
                    # Session without proof of a completed 2nd factor (Issue #29): log in again.
                    return self._force_login(request)
                if request.user.is_authenticated and not self._user_allowed(request, params):
                    return self._authorize_error(
                        request, 403, 'access_denied', client_id=params.get('client_id')
                    )
        if path == self.TOKEN and request.method == 'POST':
            grant = request.POST.get('grant_type')
            if grant not in self.GRANTS:
                return self._error(400, 'unsupported_grant_type', 'Unsupported grant_type')
            if grant == 'refresh_token' and not self._refresh_allowed(request):
                from audit.hooks import refresh_denied

                refresh_denied(request)
                return self._error(400, 'invalid_grant', 'The refresh token is no longer valid')
            if grant == 'authorization_code' and not self._code_allowed(request):
                return self._error(400, 'invalid_grant', 'The authorization code is no longer valid')
        from audit import hooks

        revoked = hooks.lookup_token_for_revoke(request) if (
            path == hooks.REVOKE and request.method == 'POST'
        ) else None
        sessions_user = None
        sessions_count = 0
        if path == hooks.SESSIONS and request.method == 'DELETE' and request.user.is_authenticated:
            from django.contrib.auth import get_user_model

            sessions_user = get_user_model().objects.filter(pk=request.user.pk).first()
            sessions_count = hooks.session_count(request)
        response = self.get_response(request)
        if path in (self.AUTHORIZE, self.LOGOUT) and response.status_code in (301, 302, 303):
            self._allow_form_action_redirect(response)
        if request.method == 'GET' and response.status_code == 200:
            self._allow_form_action_for_form_page(path, request.GET, response)
        if path == self.AUTHORIZE and response.status_code in (301, 302, 303):
            hooks.authorization_granted(request, response)
            from backchannel.service import register_authorization

            register_authorization(request, response)
        if path == hooks.REVOKE and request.method == 'POST':
            hooks.token_revoked(request, revoked, response)
        if sessions_user is not None:
            hooks.sessions_revoked(request, sessions_user, sessions_count, response)
        return response

    def _allow_form_action_for_form_page(self, path, params, response):
        """Chromium checks the redirect that follows a form POST against the CSP of the page that
        contains the form (not the POST response's). So the consent / logout-confirmation page
        itself must allow the origin of the *registered* (post-logout) redirect URI."""
        from allauth.idp.oidc.models import Client

        uri = None
        if path == self.AUTHORIZE and self._valid_client_request(params):
            uri = params.get('redirect_uri')
        elif path == self.LOGOUT:
            wanted = params.get('post_logout_redirect_uri')
            if wanted and any(
                wanted in c.get_post_logout_redirect_uris() for c in Client.objects.all()
            ):
                uri = wanted
        if uri:
            self._add_form_action_origin(response, uri)

    @staticmethod
    def _add_form_action_origin(response, url):
        from urllib.parse import urlsplit

        from django.conf import settings

        parts = urlsplit(url)
        if parts.scheme in ('http', 'https') and parts.netloc:
            csp = dict(getattr(response, '_csp_config', None) or settings.SECURE_CSP)
            csp['form-action'] = [*csp.get('form-action', []), f'{parts.scheme}://{parts.netloc}']
            response._csp_config = csp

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
