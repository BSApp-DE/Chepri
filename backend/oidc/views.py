"""Authorize view: remembered consent and per-app required scopes.

allauth shows the consent form on every authorize request unless the client has ``skip_consent``
(Chepri: per-app switch "Zustimmung erforderlich"). When consent is required we remember the
user's approval per (user, client). Required scopes (``ClientProfile.required_scopes`` + ``openid``)
are shown locked on the form and always granted server-side.
"""

from allauth.idp.oidc import views as allauth_views
from allauth.idp.oidc.forms import AuthorizationForm
from django import forms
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
