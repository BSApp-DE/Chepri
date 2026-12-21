"""Delete abandoned self-registrations (Issue #42).

Only accounts that are certainly unused: created by the self-service signup (audit event
``signup`` – never admin-created users, whose invitation is pending without a verified address),
older than the cutoff, never logged in, no verified e-mail address, no authenticator, no groups,
permissions, app ownership or app roles, not staff/superuser.
"""

from datetime import timedelta

from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps_registry.models import AppRoleAssignment
from audit.models import AuditEvent
from audit.service import record


def candidates(hours: int):
    User = get_user_model()
    cutoff = timezone.now() - timedelta(hours=max(1, hours))
    signed_up = AuditEvent.objects.filter(event_type='signup', subject_sub__isnull=False).values(
        'subject_sub'
    )
    return (
        User.objects.filter(
            date_joined__lt=cutoff,
            last_login__isnull=True,
            is_staff=False,
            is_superuser=False,
            sub__in=signed_up,
        )
        .exclude(pk__in=EmailAddress.objects.filter(verified=True).values('user_id'))
        .exclude(pk__in=Authenticator.objects.values('user_id'))
        .exclude(groups__isnull=False)
        .exclude(user_permissions__isnull=False)
        .exclude(owned_apps__isnull=False)
        .exclude(pk__in=AppRoleAssignment.objects.filter(user__isnull=False).values('user_id'))
        .distinct()
    )


def prune(hours: int) -> int:
    """Delete qualifying accounts; returns the count (audited without personal data)."""
    deleted = 0
    for user in candidates(hours).iterator():
        with transaction.atomic():
            # Re-check inside the transaction: the person may have verified meanwhile.
            if not candidates(hours).filter(pk=user.pk).exists():
                continue
            user.delete()
            deleted += 1
    if deleted:
        record('unverified_users_pruned', None, count=deleted, hours=hours)
    return deleted
