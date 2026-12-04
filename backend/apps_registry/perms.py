from .models import MANAGE_ALL


def can_manage_all(user) -> bool:
    return bool(user and user.is_active and user.has_perm(MANAGE_ALL))


def can_manage(user, profile) -> bool:
    """Chepri-Admin (``manage_all_clients``) or owner of this app. Object-level IDOR guard."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return can_manage_all(user) or profile.owners.filter(pk=user.pk).exists()


def manages_apps(user) -> bool:
    """Chepri-Admin or owner of at least one app (drives the navigation entry and user lookup)."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return can_manage_all(user) or user.owned_apps.exists()
