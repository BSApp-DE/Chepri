from allauth.idp.oidc.models import Client
from django.conf import settings
from django.db import models
from django.utils import timezone


class RotatedRefreshToken(models.Model):
    """A refresh token that was already rotated (Issue #24, RFC 9700 §4.14).

    Only the SHA-256 hash is stored (same as allauth). ``response`` holds the token response of
    the rotation, Fernet-encrypted, and only for the grace window; afterwards it is emptied and
    a reappearing token counts as reuse (→ whole token family is revoked).
    """

    hash = models.CharField(max_length=255, unique=True)
    new_hash = models.CharField(max_length=255)
    grant_id = models.CharField(max_length=255, blank=True, default='', db_index=True)
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    response = models.TextField(blank=True, default='')
    rotated_at = models.DateTimeField(default=timezone.now, db_index=True)

    def __str__(self) -> str:
        return f'rotated refresh token of {self.client_id} ({self.rotated_at:%Y-%m-%d %H:%M:%S})'


class ConsentGrant(models.Model):
    """Remembered consent: the user already approved this app for these scopes, so the consent
    screen is not shown again (only when the app asks for more scopes or ``prompt=consent``).
    Removed when the user (or an admin) revokes the app's access; cascades with user/client."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    scopes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'client'], name='uniq_consent_user_client')]

    def covers(self, requested) -> bool:
        return set(requested) <= set(self.scopes.split())
