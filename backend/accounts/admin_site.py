from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model, login as auth_login
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache

_ADMIN_DEFAULT = '/django-admin/'


def _safe_next(request, default: str = _ADMIN_DEFAULT) -> str:
    """Return the `next` URL only if it is safe (same host, no open redirect)."""
    url = request.POST.get('next') or request.GET.get('next') or default
    if not url_has_allowed_host_and_scheme(
        url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return default
    return url


class MFAAdminSite(AdminSite):

    @method_decorator(never_cache)
    def login(self, request, extra_context=None):
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(_safe_next(request))

        # Allow user to restart login by going back
        if request.GET.get('back') and 'admin_mfa_user_id' in request.session:
            self._clear_mfa_session(request)

        # ── Step 2: MFA pending ───────────────────────────────────────────────
        if 'admin_mfa_user_id' in request.session:
            if request.method == 'POST':
                if request.POST.get('action') == 'resend':
                    return self._resend_admin_mfa(request)
                return self._verify_admin_mfa(request)
            return render(request, 'admin/mfa_login.html', self._mfa_context(request))

        # ── Step 1: credential submission ────────────────────────────────────
        if request.method == 'POST' and 'username' in request.POST:
            from django.contrib.auth import authenticate as auth_authenticate

            user = auth_authenticate(
                request,
                username=request.POST.get('username', ''),
                password=request.POST.get('password', ''),
            )
            if user is not None and user.is_active and (user.is_staff or user.is_superuser):
                from .mfa import create_email_challenge, create_totp_challenge, get_mfa_method

                method = get_mfa_method(user)
                challenge = (
                    create_email_challenge(user)
                    if method == 'email'
                    else create_totp_challenge(user)
                )
                request.session['admin_mfa_user_id'] = user.id
                request.session['admin_mfa_token'] = challenge.token
                request.session['admin_mfa_method'] = method
                request.session['admin_mfa_next'] = _safe_next(request)
                return render(request, 'admin/mfa_login.html', self._mfa_context(request))

        return super().login(request, extra_context)

    # ── helpers ──────────────────────────────────────────────────────────────

    def _mfa_context(self, request, error=None, info=None):
        return {
            'method': request.session.get('admin_mfa_method', 'email'),
            'error': error,
            'info': info,
            **self.each_context(request),
        }

    def _verify_admin_mfa(self, request):
        from .mfa import verify_mfa_challenge

        token = request.session.get('admin_mfa_token')
        user_id = request.session.get('admin_mfa_user_id')
        next_url = request.session.get('admin_mfa_next', _ADMIN_DEFAULT)
        pin = request.POST.get('pin', '').strip()

        user = verify_mfa_challenge(token, pin)
        # Re-verify staff status in case it was revoked between step 1 and step 2
        if user and user.id == user_id and user.is_active and (user.is_staff or user.is_superuser):
            self._clear_mfa_session(request)
            user.backend = 'django.contrib.auth.backends.ModelBackend'
            auth_login(request, user)
            return redirect(next_url)

        error = (
            'Ungültiger oder abgelaufener Code.'
            if user is None
            else 'Zugriff verweigert.'
        )
        return render(
            request,
            'admin/mfa_login.html',
            self._mfa_context(request, error=error),
        )

    def _resend_admin_mfa(self, request):
        from .mfa import create_email_challenge

        user_id = request.session.get('admin_mfa_user_id')
        method = request.session.get('admin_mfa_method', 'email')
        if method != 'email':
            return render(request, 'admin/mfa_login.html', self._mfa_context(request))

        User = get_user_model()
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return redirect(_ADMIN_DEFAULT + 'login/')

        challenge = create_email_challenge(user)
        request.session['admin_mfa_token'] = challenge.token
        return render(
            request,
            'admin/mfa_login.html',
            self._mfa_context(request, info='Ein neuer Code wurde an Ihre E-Mail gesendet.'),
        )

    @staticmethod
    def _clear_mfa_session(request):
        for key in ['admin_mfa_user_id', 'admin_mfa_token', 'admin_mfa_method', 'admin_mfa_next']:
            request.session.pop(key, None)
