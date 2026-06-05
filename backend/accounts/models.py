import base64
import hashlib

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import models
from django.utils import timezone


def _fernet() -> Fernet:
    # 32-byte key derived from SECRET_KEY — changing SECRET_KEY invalidates all TOTP secrets
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


class MFAConfig(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_config'
    )
    # Fernet-encrypted TOTP seed; access via the .totp_secret property
    totp_secret_enc = models.BinaryField(blank=True, default=b'')
    totp_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def totp_secret(self) -> str:
        raw = bytes(self.totp_secret_enc)
        if not raw:
            return ''
        return _fernet().decrypt(raw).decode()

    @totp_secret.setter
    def totp_secret(self, value: str) -> None:
        self.totp_secret_enc = _fernet().encrypt(value.encode()) if value else b''

    def __str__(self):
        return f'MFAConfig({self.user.username}, totp={self.totp_enabled})'


class MFAChallenge(models.Model):
    METHOD_EMAIL = 'email'
    METHOD_TOTP = 'totp'
    MAX_ATTEMPTS = 3

    token = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mfa_challenges'
    )
    pin = models.CharField(max_length=6, blank=True)
    method = models.CharField(max_length=5, default=METHOD_EMAIL)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        return not self.used and timezone.now() < self.expires_at

    def __str__(self):
        return f'MFAChallenge({self.user.username}, {self.method}, expires={self.expires_at})'
