from allauth.idp.oidc.models import Client
from django.http import Http404
from ninja_extra import api_controller, route

from .schemas import ClientInfoSchema


@api_controller('/oidc', tags=['OIDC'], auth=None)
class OIDCController:
    @route.get('/client-info', response=ClientInfoSchema, auth=None)
    def client_info(self, request, client_id: str, redirect_uri: str):
        """Public branding (name, logo) of a client for the login page.

        Answers only if the ``redirect_uri`` is registered exactly for the client, so an
        attacker cannot borrow a real app's identity for a login link to their own URI.
        Everything else gets the same 404 (no client-id oracle)."""
        client = Client.objects.select_related('profile').filter(pk=client_id[:255]).first()
        if client is None or redirect_uri not in client.get_redirect_uris():
            raise Http404()
        profile = getattr(client, 'profile', None)
        return {
            'display_name': (profile.display_name if profile else '') or client.name,
            'logo_url': f'/api/apps/{client.pk}/logo' if profile and profile.logo else None,
        }
