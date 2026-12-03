from django.contrib.auth import get_user_model
from ninja_extra import api_controller, route

from users.api import avatar_url

from .auth import has_second_factor, session_auth, session_auth_no_mfa
from .schemas import UpdateProfileSchema, UserSchema

User = get_user_model()


def _user_schema(request, user) -> dict:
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
    }


@api_controller('/auth', tags=['Auth'])
class AuthController:
    """Profile endpoints. Login, signup, e-mail, password and MFA live in allauth headless
    (`/api/_allauth/browser/v1/...`)."""

    @route.get('/me', response=UserSchema, auth=session_auth_no_mfa)
    def me(self, request):
        return _user_schema(request, request.user)

    @route.patch('/profile', response=UserSchema, auth=session_auth)
    def update_profile(self, request, data: UpdateProfileSchema):
        user = request.user
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        for field, value in changes.items():
            setattr(user, field, value)
        if changes:
            user.save(update_fields=list(changes))
        return _user_schema(request, user)
