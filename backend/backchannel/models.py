import hashlib
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def new_sid() -> str:
    return uuid.uuid4().hex


def hash_value(value: str) -> str:
    """Session keys and authorization codes are never stored in clear text."""
    return hashlib.sha256((value or '').encode()).hexdigest()


class ClientSession(models.Model):
    """Which app was signed in from which Chepri browser session (source of the ``sid`` claim)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    client = models.ForeignKey('allauth_idp_oidc.Client', on_delete=models.CASCADE, related_name='+')
    sid = models.CharField(max_length=64, unique=True, default=new_sid)
    session_hash = models.CharField(max_length=64, db_index=True)
    code_hash = models.CharField(max_length=64, blank=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=['user', 'client', '-created_at'])]


class LogoutDelivery(models.Model):
    """Outbox: one back-channel logout notification for one app (retried until sent or given up)."""

    class Status(models.TextChoices):
        PENDING = 'pending'
        SENT = 'sent'
        FAILED = 'failed'

    client = models.ForeignKey('allauth_idp_oidc.Client', on_delete=models.CASCADE, related_name='+')
    user_sub = models.UUIDField()
    sid = models.CharField(max_length=64, blank=True)
    reason = models.CharField(max_length=40)
    # Captured while a request exists (DEV derives the issuer from the request; the worker has none)
    issuer = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['id']
