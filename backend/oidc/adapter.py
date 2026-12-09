from allauth.idp.oidc.adapter import DefaultOIDCAdapter
from django.conf import settings
from django.contrib.auth import get_user_model
from apps_registry.models import AppRole, ClientProfile
from apps_registry.perms import user_may_access
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from backchannel.service import sid_for_id_token


def _picture_url(request, user):
    if not user.avatar:
        return None
    path = f'/api/users/{user.sub}/avatar'
    return request.build_absolute_uri(path) if request else path


class ChepriOIDCAdapter(DefaultOIDCAdapter):
    """Chepri claims. ``sub`` is always ``User.sub`` (UUID), never the database id."""

    # What the consent screen shows: plain-language descriptions instead of raw scope names.
    SCOPE_LABELS = {
        'openid': _('Identify you with your Chepri account'),
        'profile': _('Your name, display name, profile picture and language'),
        'email': _('Your email address'),
        'groups': _('The groups you belong to'),
        'roles': _('Your roles in this app'),
        'offline_access': _('Keep you signed in without asking again'),
    }

    def get_scope_choices(self):
        return [(scope, self.SCOPE_LABELS.get(scope, label)) for scope, label in super().get_scope_choices()]

    def get_issuer(self):
        return settings.CHEPRI_ISSUER or super().get_issuer()

    def get_user_sub(self, client, user):
        return str(user.sub)

    def get_user_by_sub(self, client, sub):
        try:
            user = get_user_model().objects.filter(sub=sub).first()
        except (ValueError, ValidationError):  # malformed UUID
            return None
        return user if user and self.is_user_allowed(user, client) else None

    def is_user_allowed(self, user, client):
        """Active users; if the app is restricted to groups, only members of one of them."""
        profile = ClientProfile.objects.filter(client_id=client.pk).first()
        if profile is None:
            return bool(user and user.is_active)
        return user_may_access(user, profile)

    def get_app_roles(self, user, client):
        """Direct + group-derived app roles of the user for THIS client only."""
        keys = AppRole.objects.filter(profile__client_id=client.pk).filter(
            Q(assignments__user=user) | Q(assignments__group__user=user)
        )
        return sorted(set(keys.values_list('key', flat=True)))

    def get_claims(self, purpose, user, client, scopes, email=None, **kwargs):
        claims = super().get_claims(purpose, user, client, scopes, email=email, **kwargs)
        scopes = set(scopes)
        if 'profile' in scopes:
            claims['name'] = user.display_name or user.get_full_name() or user.email
            claims['preferred_username'] = user.email or user.username
            if user.locale:
                claims['locale'] = user.locale
            picture = _picture_url(self.request, user)
            if picture:
                claims['picture'] = picture
        if 'groups' in scopes:
            claims['groups'] = sorted(user.groups.values_list('name', flat=True))
        if 'roles' in scopes:
            claims['roles'] = self.get_app_roles(user, client)
        if purpose == 'id_token':
            sid = sid_for_id_token(self.request, user, client)
            if sid:
                claims['sid'] = sid
        return claims

    def populate_server_metadata(self, data):
        super().populate_server_metadata(data)
        data['response_modes_supported'] = ['query']  # fragment/form_post are rejected (Issue #31)
        data['backchannel_logout_supported'] = True
        data['backchannel_logout_session_supported'] = True
