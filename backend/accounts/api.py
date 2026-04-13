from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from ninja.errors import HttpError
from ninja_extra import api_controller, route
from ninja_jwt.authentication import JWTAuth

from .schemas import RegisterSchema, UserSchema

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
        return user

    @route.get('/me', response=UserSchema, auth=JWTAuth())
    def me(self, request):
        return request.user
