from apps_registry.models import ADMIN_GROUP
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models import Q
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


def is_privileged_account(user) -> bool:
    """Chepri-Admin, Superuser/Staff, app owner, developer or holder of privileged permissions (via
    group **or** directly) – active or deactivated. Runs on the DB: ``has_perm`` is empty for inactive users."""
    if user.is_superuser or user.is_staff or is_admin_account(user):
        return True
    # App owners and developers (``create_clients``) steer apps – and thereby SSO into them –
    # so their accounts need the same protection although the right itself is delegable.
    if user.pk and user.owned_apps.exists():
        return True
    privileged = Permission.objects.filter(
        PRIVILEGED_PERMISSIONS | Q(content_type__app_label='apps_registry', codename='create_clients')
    )
    return (
        user.groups.filter(permissions__in=privileged).exists()
        or user.user_permissions.filter(pk__in=privileged).exists()
    )


def require_can_manage_account(request, target) -> None:
    """Privileged accounts (also deactivated ones) may only be handled by active Chepri-Admins
    (Issues #28/#30)."""
    if is_privileged_account(target) and not is_chepri_admin(request.user):
        raise HttpError(403, 'Forbidden')


def admin_group() -> Group | None:
    return Group.objects.filter(name=ADMIN_GROUP).first()


# ── Rechteausweitung über Gruppen (Issue #30) ────────────────────────────────

# Rechte, mit denen man Konten, Gruppen oder Apps global verwaltet: nur Chepri-Admins vergeben sie.
PRIVILEGED_PERMISSIONS = Q(content_type__app_label__in=('users', 'auth')) | Q(
    content_type__app_label='apps_registry', codename='manage_all_clients'
)


def _perm_label(p) -> str:
    return f'{p.content_type.app_label}.{p.codename}'


def is_privileged_group(group: Group) -> bool:
    return (
        group.name == ADMIN_GROUP or group.permissions.filter(PRIVILEGED_PERMISSIONS).exists()
    )


def require_can_grant_permissions(request, permissions) -> None:
    """Non-admins may only hand out non-privileged permissions they hold themselves."""
    if is_chepri_admin(request.user):
        return
    for p in permissions.select_related('content_type'):
        if (
            p.content_type.app_label in ('users', 'auth')
            or p.codename == 'manage_all_clients'
            or not request.user.has_perm(_perm_label(p))
        ):
            raise HttpError(403, 'Forbidden')


def apps_bound_to_group(group: Group):
    """Apps that use ``group`` as access restriction or as target of an app-role assignment."""
    from apps_registry.models import ClientProfile

    return ClientProfile.objects.filter(
        Q(restrict_to_groups=group) | Q(roles__assignments__group=group)
    ).distinct()


def require_can_assign_group(request, group: Group) -> None:
    """Membership of ``group`` may only be changed by admins, or for a non-privileged group
    whose permissions the actor holds himself."""
    if is_chepri_admin(request.user):
        return
    if is_privileged_group(group):
        raise HttpError(403, 'Forbidden')
    # A group without Django rights can still carry an app role or an app's access: only the
    # owners of every such app (or admins) may hand it out (Issue #30).
    from apps_registry.perms import can_manage

    for profile in apps_bound_to_group(group):
        if not can_manage(request.user, profile):
            raise HttpError(403, 'Forbidden')
    require_can_grant_permissions(request, group.permissions.all())


def require_can_change_memberships(request, target, old_ids: set[int], new_ids: set[int]) -> None:
    """Checks the *difference* of a user's groups; no self-service group changes for non-admins."""
    changed = old_ids ^ new_ids
    if not changed or is_chepri_admin(request.user):
        return
    if target.pk == request.user.pk:
        raise HttpError(403, 'Forbidden')
    for group in Group.objects.filter(pk__in=changed):
        require_can_assign_group(request, group)


def require_can_edit_group(request, group: Group) -> None:
    """Changing a group's permissions: not for privileged groups, not for one's own groups."""
    if is_chepri_admin(request.user):
        return
    if is_privileged_group(group) or request.user.groups.filter(pk=group.pk).exists():
        raise HttpError(403, 'Forbidden')
