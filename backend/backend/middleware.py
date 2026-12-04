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
    """Reject oversized avatar uploads by Content-Length before the body is parsed/spooled."""

    PATH = '/api/me/avatar'
    MAX_BODY = 2 * 1024 * 1024 + 64 * 1024  # 2 MB file + multipart overhead

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'POST' and request.path == self.PATH:
            try:
                length = int(request.META.get('CONTENT_LENGTH') or 0)
            except ValueError:
                length = 0
            if length > self.MAX_BODY:
                from django.http import JsonResponse

                return JsonResponse({'detail': 'Image too large (max 2 MB)'}, status=413)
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
