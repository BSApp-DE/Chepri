from django.db import models
from django.utils import timezone


class OutboundMail(models.Model):
    """Outbox: one rendered e-mail, delivered in the background (retried until sent or given up).

    ``payload`` holds the Fernet-encrypted message (codes, links) and is emptied as soon as the
    mail is sent or given up.
    """

    class Status(models.TextChoices):
        PENDING = 'pending'
        SENT = 'sent'
        FAILED = 'failed'

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    payload = models.TextField(blank=True)
    # Never shown with the local part: only for the audit event and diagnostics
    recipient_domain = models.CharField(max_length=255, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['id']
