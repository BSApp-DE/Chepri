from django.db.models import Q

from .models import CREATE_CLIENTS, MANAGE_ALL


def can_manage_all(user) -> bool:
    return bool(user and user.is_active and user.has_perm(MANAGE_ALL))


def can_create_apps(user) -> bool:
    """Chepri-Admin or developer (``create_clients``): may register new apps (and then owns them)."""
    return bool(user and user.is_active and (user.has_perm(CREATE_CLIENTS) or can_manage_all(user)))


def can_manage(user, profile) -> bool:
    """Chepri-Admin (``manage_all_clients``) or owner of this app. Object-level IDOR guard."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return can_manage_all(user) or profile.owners.filter(pk=user.pk).exists()


def manages_apps(user) -> bool:
    """Chepri-Admin or owner of at least one app (drives the navigation entry and user lookup)."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return can_create_apps(user) or user.owned_apps.exists()


def user_may_access(user, profile) -> bool:
    """Active user and, if the app is restricted to groups, member of one of them."""
    if not (user and user.is_active):
        return False
    restricted = profile.restrict_to_groups.all()
    return not restricted.exists() or user.groups.filter(pk__in=restricted).exists()


def accessible_profiles(user):
    """Profiles the user may access (same rule as :func:`user_may_access`, as a queryset)."""
    from .models import ClientProfile

    if not (user and user.is_active):
        return ClientProfile.objects.none()
    return ClientProfile.objects.filter(
        Q(restrict_to_groups__isnull=True) | Q(restrict_to_groups__in=user.groups.all())
    ).distinct()
