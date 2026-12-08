"""Authorize view with remembered consent (the consent screen only appears on first connect).

allauth shows the consent form on every authorize request unless the client has ``skip_consent``
(a per-client flag). We keep that flag off and remember the user's approval per (user, client).
"""

from allauth.idp.oidc import views as allauth_views

from .models import ConsentGrant


class ChepriAuthorizationView(allauth_views.AuthorizationView):
    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        # Only a rendered-later consent form (TemplateResponse) is replaced; redirects, errors and
        # login redirects pass through untouched.
        if (
            getattr(response, 'template_name', None)
            and request.user.is_authenticated
            and 'consent' not in request.GET.get('prompt', '').split()
            and self._consent_remembered()
        ):
            # get_initial() pops the oauthlib request while building the form; _skip_consent and
            # form_valid need it again, exactly as in allauth's own skip_consent path.
            self._request_info['request'] = self._oauth_request
            return self._skip_consent()
        return response

    def get_initial(self):
        self._oauth_request = self._request_info.get('request')
        return super().get_initial()

    def _consent_remembered(self) -> bool:
        grant = ConsentGrant.objects.filter(
            user=self.request.user, client_id=self._request_info['client_id']
        ).first()
        return grant is not None and grant.covers(self._scopes)

    def form_valid(self, form):
        response = super().form_valid(form)
        if response.status_code in (301, 302, 303) and 'error=' not in response['Location']:
            self._remember(form.cleaned_data['scopes'])
        return response

    def _remember(self, scopes) -> None:
        from allauth.idp.oidc.models import Client

        client = Client.objects.filter(pk=self._request_info['client_id']).first()
        if client is None:
            return
        grant, _ = ConsentGrant.objects.get_or_create(user=self.request.user, client=client)
        merged = sorted(set(grant.scopes.split()) | set(scopes))
        grant.scopes = ' '.join(merged)
        grant.save(update_fields=['scopes', 'updated_at'])


authorization = ChepriAuthorizationView.as_view()
