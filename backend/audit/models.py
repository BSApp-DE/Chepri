import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AppendOnlyError(RuntimeError):
    pass


class AuditQuerySet(models.QuerySet):
    """No bulk mutation through the ORM. The only deletion path is ``prune_before``."""

    def update(self, **kwargs):
        raise AppendOnlyError('Audit events are append-only')

    def bulk_update(self, *args, **kwargs):
        raise AppendOnlyError('Audit events are append-only')

    def delete(self):
        raise AppendOnlyError('Audit events are append-only')

    def prune_before(self, cutoff) -> int:
        """Retention (``prune_audit`` command): the single sanctioned way to remove events."""
        return self.filter(timestamp__lt=cutoff)._raw_delete(self.db)


class AuditEvent(models.Model):
    class Type(models.TextChoices):
        LOGIN_SUCCESS = 'login_success'
        LOGIN_FAILURE = 'login_failure'
        MFA_SUCCESS = 'mfa_success'
        MFA_FAILURE = 'mfa_failure'
        LOGOUT = 'logout'
        SIGNUP = 'signup'
        EMAIL_VERIFIED = 'email_verified'
        EMAIL_CHANGED = 'email_changed'
        PASSWORD_CHANGED = 'password_changed'
        PASSWORD_RESET = 'password_reset'
        AUTHENTICATOR_ADDED = 'authenticator_added'
        AUTHENTICATOR_REMOVED = 'authenticator_removed'
        RECOVERY_CODES_REGENERATED = 'recovery_codes_regenerated'
        RECOVERY_CODE_USED = 'recovery_code_used'
        SESSION_REVOKED = 'session_revoked'
        OIDC_AUTHORIZATION_GRANTED = 'oidc_authorization_granted'
        OIDC_TOKEN_REFRESH_DENIED = 'oidc_token_refresh_denied'
        OIDC_TOKEN_REVOKED = 'oidc_token_revoked'
        OIDC_TOKEN_REUSE_DETECTED = 'oidc_token_reuse_detected'
        USER_CREATED = 'user_created'
        USER_UPDATED = 'user_updated'
        USER_DEACTIVATED = 'user_deactivated'
        USER_DELETED = 'user_deleted'
        MFA_RESET = 'mfa_reset'
        GROUP_CHANGED = 'group_changed'
        APP_CREATED = 'app_created'
        APP_CHANGED = 'app_changed'
        APP_DELETED = 'app_deleted'
        APP_SECRET_ROTATED = 'app_secret_rotated'
        APP_OWNERS_CHANGED = 'app_owners_changed'
        APP_GROUPS_CHANGED = 'app_groups_changed'
        APP_ROLES_CHANGED = 'app_roles_changed'
        BACKCHANNEL_LOGOUT_SENT = 'backchannel_logout_sent'
        BACKCHANNEL_LOGOUT_FAILED = 'backchannel_logout_failed'
        MAIL_DELIVERY_FAILED = 'mail_delivery_failed'
        SIGNUP_BLOCKED = 'signup_blocked'
        UNVERIFIED_USERS_PRUNED = 'unverified_users_pruned'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True, editable=False)
    # Soft references without DB constraint: deleting a user/app must never touch (update) the
    # log. ``*_sub`` survive the deletion of the user.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='+',
    )
    actor_sub = models.UUIDField(null=True)
    subject_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='+',
    )
    subject_sub = models.UUIDField(null=True)
    event_type = models.CharField(max_length=50, choices=Type.choices, db_index=True)
    client = models.ForeignKey(
        'allauth_idp_oidc.Client',
        null=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='+',
    )
    ip = models.GenericIPAddressField(null=True)
    user_agent = models.CharField(max_length=255, blank=True)
    data = models.JSONField(default=dict, blank=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ['-timestamp', '-id']
        indexes = [models.Index(fields=['subject_user', '-timestamp'])]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError('Audit events are append-only')
        kwargs['force_insert'] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError('Audit events are append-only')

    def __str__(self):
        return f'{self.timestamp:%Y-%m-%d %H:%M:%S} {self.event_type}'
