from allauth.usersessions.models import UserSession
from django.contrib.auth.signals import user_logged_out
from django.db.models.signals import post_delete
from django.dispatch import receiver

from . import service


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    """Chepri logout (the signal fires before Django flushes the session)."""
    key = getattr(getattr(request, 'session', None), 'session_key', None)
    if user is not None and key:
        service.notify_sessions([key], 'logout')


@receiver(post_delete, sender=UserSession)
def on_session_deleted(sender, instance, **kwargs):
    """Session revoked (own, by an admin, deactivation, ...) or expired and purged."""
    service.notify_sessions([instance.session_key], 'session_ended')
