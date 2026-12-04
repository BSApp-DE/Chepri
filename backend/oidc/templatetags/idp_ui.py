"""Helpers for the server-rendered OIDC pages (consent, logout, error; Issue #12)."""

from django import template

register = template.Library()

# Whitelist: only these keys ever select a message; nothing from the request is rendered.
ERROR_KEYS = ('invalid_client', 'invalid_redirect_uri', 'access_denied', 'invalid_request')


@register.simple_tag
def app_identity(client):
    """Name and logo URL of a registered client (``None`` if there is no client)."""
    if client is None:
        return None
    profile = getattr(client, 'profile', None)
    name = (profile.display_name if profile else '') or client.name
    logo = f'/api/apps/{client.pk}/logo' if profile and profile.logo else None
    return {'name': name, 'logo_url': logo, 'initial': (name[:1] or '?').upper()}


@register.simple_tag
def error_key(error=None, form=None, key=None):
    """Map an oauthlib error / invalid logout form / explicit key to a whitelisted key."""
    if key in ERROR_KEYS:
        return key
    if error is not None:
        name = type(error).__name__
        if name in ('InvalidClientIdError', 'MissingClientIdError', 'InvalidClientError'):
            return 'invalid_client'
        if name in (
            'InvalidRedirectURIError',
            'MissingRedirectURIError',
            'MismatchingRedirectURIError',
        ):
            return 'invalid_redirect_uri'
        if getattr(error, 'error', None) == 'access_denied':
            return 'access_denied'
    if form is not None:
        fields = set(form.errors)
        if 'client_id' in fields:
            return 'invalid_client'
        if 'post_logout_redirect_uri' in fields:
            return 'invalid_redirect_uri'
    return 'invalid_request'
