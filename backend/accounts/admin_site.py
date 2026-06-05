from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model, login as auth_login
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache


class MFAAdminSite(AdminSite):

    @method_decorator(never_cache)
    def login(self, request, extra_context=None):
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(request.POST.get('next', request.GET.get('next', '/django-admin/')))

        # Allow user to restart login by going back
        if request.GET.get('back') and 'admin_mfa_user_id' in request.session:
            self._clear_mfa_session(request)

        # ── Step 2: MFA pending ───────────────────────────────────────────────
        if 'admin_mfa_user_id' in request.session:
            if request.method == 'POST':
                # Resend email code
                if request.POST.get('action') == 'resend':
                    return self._resend_admin_mfa(request)
                # Verify submitted PIN
                return self._verify_admin_mfa(request)
            # GET – show PIN form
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
                request.session['admin_mfa_next'] = request.POST.get('next', '/django-admin/')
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
        next_url = request.session.get('admin_mfa_next', '/django-admin/')
        pin = request.POST.get('pin', '').strip()

        user = verify_mfa_challenge(token, pin)
        if user and user.id == user_id:
            self._clear_mfa_session(request)
            user.backend = 'django.contrib.auth.backends.ModelBackend'
            auth_login(request, user)
            return redirect(next_url)

        return render(
            request,
            'admin/mfa_login.html',
            self._mfa_context(request, error='Ungültiger oder abgelaufener Code.'),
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
            return redirect('/django-admin/login/')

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
