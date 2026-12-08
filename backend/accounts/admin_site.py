"""Django admin behind the allauth login (MFA, rate limits, audit) — never its own password form."""

from urllib.parse import urlencode

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import logout
from django.http import HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme

from .auth import session_passed_second_factor


def _next_url(request):
    target = request.GET.get('next') or request.POST.get('next') or ''
    # Only same-site admin paths; anything else falls back to the admin index.
    if target.startswith('/django-admin/') and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return '/django-admin/'


def allauth_admin_login(request, extra_context=None):
    """Replaces ``admin.site.login``: credentials are never evaluated here (any method).

    A session without the 2nd-factor proof (e.g. left over from a bypass) is ended first, so the
    SPA login (``/login``) is the only way to obtain an admin session.
    """
    if request.user.is_authenticated and session_passed_second_factor(request, request.user):
        return HttpResponseRedirect(_next_url(request))
    if request.user.is_authenticated:
        logout(request)
    return HttpResponseRedirect(f'{settings.LOGIN_URL}?{urlencode({"next": _next_url(request)})}')


class ChepriAdminSite(admin.AdminSite):
    def has_permission(self, request):
        return super().has_permission(request) and session_passed_second_factor(
            request, request.user
        )

    def login(self, request, extra_context=None):
        return allauth_admin_login(request, extra_context)


def install(site=admin.site):
    """Swap the default site's class in place (models are registered on ``admin.site``)."""
    site.__class__ = ChepriAdminSite
