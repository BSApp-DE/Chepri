from apps_registry.models import ADMIN_GROUP
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from ninja.errors import HttpError


def is_chepri_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and user.groups.filter(name=ADMIN_GROUP).exists()
    )


def has_admin_perm(user, perm: str) -> bool:
    """Django permission (e.g. ``users.view_user``) or membership in ``Chepri-Admins``."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return user.has_perm(perm) or is_chepri_admin(user)


def require_perm(request, *perms: str) -> None:
    if not any(has_admin_perm(request.user, p) for p in perms):
        raise HttpError(403, 'Forbidden')


def active_admin_count(exclude_pk=None) -> int:
    qs = get_user_model().objects.filter(is_active=True, groups__name=ADMIN_GROUP)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.distinct().count()


def is_active_admin(user) -> bool:
    return user.is_active and user.groups.filter(name=ADMIN_GROUP).exists()


def is_admin_account(user) -> bool:
    """Member of ``Chepri-Admins`` – active **or** deactivated."""
    return user.groups.filter(name=ADMIN_GROUP).exists()


def require_can_manage_account(request, target) -> None:
    """Admin accounts (also deactivated ones) may only be changed by active Chepri-Admins."""
    if is_admin_account(target) and not is_chepri_admin(request.user):
        raise HttpError(403, 'Forbidden')


def admin_group() -> Group | None:
    return Group.objects.filter(name=ADMIN_GROUP).first()
