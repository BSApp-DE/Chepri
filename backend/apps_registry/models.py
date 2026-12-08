from allauth.idp.oidc.models import Client
from django.conf import settings
from django.contrib.auth.models import Group
from django.db import models
from django.db.models import Q

MANAGE_ALL = 'apps_registry.manage_all_clients'
CREATE_CLIENTS = 'apps_registry.create_clients'
ADMIN_GROUP = 'Chepri-Admins'
DEVELOPER_GROUP = 'Chepri-Entwickler'


class ClientProfile(models.Model):
    """Portal/management data for an OIDC client (allauth ``Client``)."""

    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name='profile')
    display_name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, blank=True)
    launch_url = models.URLField(max_length=500, blank=True)
    logo = models.ImageField(upload_to='app-logos/', null=True, blank=True)
    show_in_portal = models.BooleanField(default=True)
    # empty = every active user may use the app
    restrict_to_groups = models.ManyToManyField(Group, blank=True, related_name='restricted_apps')
    owners = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='owned_apps')
    offline_grace_hours = models.PositiveIntegerField(default=12)
    backchannel_logout_uri = models.URLField(max_length=500, blank=True)
    # RP requires a ``sid`` claim in logout tokens (OIDC Back-Channel Logout 1.0, 2.2)
    backchannel_logout_session_required = models.BooleanField(default=False)
    # Scopes the user cannot deselect on the consent screen (``openid`` is always required and not
    # stored). Consent itself is switched per app via allauth's ``Client.skip_consent``.
    required_scopes = models.JSONField(default=list, blank=True)

    class Meta:
        permissions = [
            ('manage_all_clients', 'Can manage all apps (OIDC clients)'),
            ('create_clients', 'Can register new apps (OIDC clients) and manage own apps'),
        ]

    def delete_logo_file(self) -> None:
        if self.logo:
            self.logo.delete(save=False)

    def __str__(self):
        return self.display_name


class AppRole(models.Model):
    profile = models.ForeignKey(ClientProfile, on_delete=models.CASCADE, related_name='roles')
    key = models.SlugField(max_length=64)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['profile', 'key'], name='approle_key_unique_per_app')
        ]

    def __str__(self):
        return f'{self.profile_id}:{self.key}'


class AppRoleAssignment(models.Model):
    role = models.ForeignKey(AppRole, on_delete=models.CASCADE, related_name='assignments')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='+'
    )
    group = models.ForeignKey(
        Group, null=True, blank=True, on_delete=models.CASCADE, related_name='+'
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(user__isnull=False) & Q(group__isnull=True))
                | (Q(user__isnull=True) & Q(group__isnull=False)),
                name='roleassignment_exactly_one_target',
            ),
            models.UniqueConstraint(
                fields=['role', 'user'], condition=Q(user__isnull=False), name='roleassign_user_uq'
            ),
            models.UniqueConstraint(
                fields=['role', 'group'], condition=Q(group__isnull=False), name='roleassign_group_uq'
            ),
        ]
