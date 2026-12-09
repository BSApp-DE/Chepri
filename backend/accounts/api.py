from django.contrib.auth import get_user_model
from ninja_extra import api_controller, route

from apps_registry.perms import manages_apps
from users.api import avatar_url

from .auth import has_second_factor, session_auth_no_mfa
from .schemas import UserSchema

User = get_user_model()


def user_schema(request, user) -> dict:
    return {
        'id': user.id,
        'sub': str(user.sub),
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'display_name': user.display_name,
        'locale': user.locale,
        'avatar_url': avatar_url(user),
        'is_staff': user.is_staff,
        'groups': list(user.groups.values_list('name', flat=True)),
        'permissions': sorted(user.get_all_permissions()),
        'mfa_enabled': has_second_factor(request, user),
        'has_usable_password': user.has_usable_password(),
        'manages_apps': manages_apps(user),
    }


@api_controller('/auth', tags=['Auth'])
class AuthController:
    """Profile endpoints. Login, signup, e-mail, password and MFA live in allauth headless
    (`/api/_allauth/browser/v1/...`)."""

    @route.get('/me', response=UserSchema, auth=session_auth_no_mfa)
    def me(self, request):
        return user_schema(request, request.user)
