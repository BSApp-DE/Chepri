from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from ninja.errors import HttpError
from ninja_extra import api_controller, route
from ninja_jwt.authentication import JWTAuth

from .schemas import ChangePasswordSchema, RegisterSchema, UpdateProfileSchema, UserSchema

User = get_user_model()


@api_controller('/auth', tags=['Auth'])
class AuthController:

    @route.post('/register', response=UserSchema, auth=None)
    def register(self, request, data: RegisterSchema):
        if not getattr(settings, 'ALLOW_REGISTRATION', True):
            raise HttpError(403, 'Registration is disabled')

        if User.objects.filter(username=data.username).exists():
            raise HttpError(400, 'Username already taken')

        if User.objects.filter(email=data.email).exists():
            raise HttpError(400, 'Email already in use')

        try:
            validate_password(data.password)
        except DjangoValidationError as e:
            raise HttpError(400, ' '.join(e.messages))

        user = User.objects.create_user(
            username=data.username,
            email=data.email,
            password=data.password,
        )
        return {'id': user.id, 'username': user.username, 'email': user.email,
                'is_staff': user.is_staff, 'groups': [], 'permissions': []}

    @route.get('/me', response=UserSchema, auth=JWTAuth())
    def me(self, request):
        user = request.user
        return {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_staff': user.is_staff,
            'groups': list(user.groups.values_list('name', flat=True)),
            'permissions': sorted(user.get_all_permissions()),
        }

    @route.patch('/profile', response=UserSchema, auth=JWTAuth())
    def update_profile(self, request, data: UpdateProfileSchema):
        user = request.user
        if data.email and data.email != user.email:
            if User.objects.filter(email=data.email).exclude(pk=user.pk).exists():
                raise HttpError(400, 'Email already in use')
            user.email = data.email
            user.save()
        return {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_staff': user.is_staff,
            'groups': list(user.groups.values_list('name', flat=True)),
            'permissions': sorted(user.get_all_permissions()),
        }

    @route.post('/change-password', auth=JWTAuth())
    def change_password(self, request, data: ChangePasswordSchema):
        user = request.user
        if not user.check_password(data.current_password):
            raise HttpError(400, 'Current password is incorrect')
        try:
            validate_password(data.new_password)
        except DjangoValidationError as e:
            raise HttpError(400, ' '.join(e.messages))
        user.set_password(data.new_password)
        user.save()
        return {'detail': 'ok'}
