"""Authorize view: remembered consent and per-app required scopes.

allauth shows the consent form on every authorize request unless the client has ``skip_consent``
(Chepri: per-app switch "Zustimmung erforderlich"). When consent is required we remember the
user's approval per (user, client). Required scopes (``ClientProfile.required_scopes`` + ``openid``)
are shown locked on the form and always granted server-side.
"""

from allauth.idp.oidc import views as allauth_views
from allauth.idp.oidc.forms import AuthorizationForm
from django import forms
from django.http import HttpResponseNotAllowed
from django.utils.translation import gettext_lazy as _

from .models import ConsentGrant


class RequiredScopesCheckboxes(forms.CheckboxSelectMultiple):
    """Checkbox list in which required scopes are shown checked, disabled and marked."""

    required_values: frozenset = frozenset()

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value in self.required_values:
            option['attrs']['disabled'] = True
            option['attrs']['checked'] = True
            option['label'] = f'{label} ({_("required")})'
        return option


class ChepriAuthorizationForm(AuthorizationForm):
    def __init__(self, *args, required_scopes=(), **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields['scopes']
        requested = {value for value, _label in field.choices}
        self.required_scopes = sorted(set(required_scopes) & requested)
        widget = RequiredScopesCheckboxes()
        widget.required_values = frozenset(self.required_scopes)
        field.widget = widget
        field.widget.choices = field.choices
        # Disabled checkboxes are not submitted; the required ones are added in clean_scopes.
        field.required = False

    def clean_scopes(self):
        granted = set(self.cleaned_data.get('scopes') or []) | set(self.required_scopes)
        if not granted:
            raise forms.ValidationError(_('Select at least one permission.'), code='required')
        return sorted(granted)


class ChepriAuthorizationView(allauth_views.AuthorizationView):
    form_class = ChepriAuthorizationForm

    def dispatch(self, request, *args, **kwargs):
        # Defense in depth (Issue #27): independent of OIDCAuthorizeHardeningMiddleware.
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        from accounts.auth import session_passed_second_factor
        from backend.middleware import OIDCAuthorizeHardeningMiddleware as policy

        params = request.GET
        if params.get('response_type') != 'code' or (
            not params.get('code_challenge') or params.get('code_challenge_method') != 'S256'
        ):
            return policy._authorize_error(request, 400, 'invalid_request')
        if params.get('response_mode', 'query') != 'query':
            return policy._authorize_error(request, 400, 'invalid_request')  # Issue #31
        if request.user.is_authenticated and not session_passed_second_factor(request, request.user):
            # Defense in depth (Issue #29): no code for a session without 2nd-factor proof.
            return policy._force_login(request)
        if (
            request.user.is_authenticated
            and 'login' not in params.get('prompt', '').split()
            and not policy._user_allowed(request, params)
        ):
            return policy._authorize_error(
                request, 403, 'access_denied', client_id=params.get('client_id')
            )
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

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['required_scopes'] = self._required_scopes()
        return kwargs

    def _required_scopes(self) -> list[str]:
        from apps_registry.models import ClientProfile

        profile = ClientProfile.objects.filter(client_id=self._request_info.get('client_id')).first()
        return ['openid', *(profile.required_scopes if profile else [])]

    def _consent_remembered(self) -> bool:
        grant = ConsentGrant.objects.filter(
            user=self.request.user, client_id=self._request_info['client_id']
        ).first()
        return grant is not None and grant.covers(self._scopes)

    def form_valid(self, form):
        from accounts.auth import session_passed_second_factor
        from allauth.idp.oidc.adapter import get_adapter
        from allauth.idp.oidc.models import Client

        if not session_passed_second_factor(self.request, self.request.user):
            return self._respond_with_access_denied()  # Issue #29 (defense in depth)
        # The signed ``request`` field is not bound to a user and never expires: re-check access
        # at consent time (covers POST and the skip_consent / remembered-consent paths).
        client = Client.objects.filter(pk=self._request_info.get('client_id')).first()
        if client is None or not get_adapter().is_user_allowed(self.request.user, client):
            return self._respond_with_access_denied()
        # The consent POST carries no client_id: expose the client from the signed request so the
        # middleware hooks (ClientSession/sid, audit) can attribute the authorization (Issue #31).
        self.request.chepri_oidc_client = client
        # The consent POST body is unsigned: force the response mode (signed request info takes
        # precedence over body/query parameters) so the code always arrives in the query string.
        self._request_info['response_mode'] = 'query'
        response = super().form_valid(form)
        # Remember only an explicit approval (POST), never the skip_consent / remembered path.
        if (
            self.request.method == 'POST'
            and response.status_code in (301, 302, 303)
            and 'error=' not in response['Location']
        ):
            self._remember(form.cleaned_data['scopes'])
        return response

    def _remember(self, scopes) -> None:
        from allauth.idp.oidc.models import Client

        client = Client.objects.filter(pk=self._request_info['client_id']).first()
        if client is None or client.skip_consent:
            return
        grant, _created = ConsentGrant.objects.get_or_create(user=self.request.user, client=client)
        merged = sorted(set(grant.scopes.split()) | set(scopes))
        grant.scopes = ' '.join(merged)
        grant.save(update_fields=['scopes', 'updated_at'])


authorization = ChepriAuthorizationView.as_view()
