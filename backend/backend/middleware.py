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
