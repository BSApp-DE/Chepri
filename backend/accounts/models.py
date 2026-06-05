import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class MFAConfig(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_config'
    )
    totp_secret = models.CharField(max_length=64, blank=True, default='')
    totp_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'MFAConfig({self.user.username}, totp={self.totp_enabled})'


class MFAChallenge(models.Model):
    METHOD_EMAIL = 'email'
    METHOD_TOTP = 'totp'

    token = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_challenges'
    )
    pin = models.CharField(max_length=6, blank=True)
    method = models.CharField(max_length=5, default=METHOD_EMAIL)
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        return not self.used and timezone.now() < self.expires_at

    def __str__(self):
        return f'MFAChallenge({self.user.username}, {self.method}, expires={self.expires_at})'
