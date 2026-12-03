from django.conf import settings
from ninja import Schema
from ninja.errors import HttpError
from ninja_extra import NinjaExtraAPI
from ninja_jwt.tokens import RefreshToken

from accounts.api import AuthController
from users.api import AvatarController, MeController
from user_management.api import GroupController, PermissionController, UserController

api = NinjaExtraAPI(
    title='Chepri API',
    version='1.0.0',
    description='Chepri Identity Provider API',
)

api.register_controllers(AuthController)
api.register_controllers(UserController)
api.register_controllers(GroupController)
api.register_controllers(PermissionController)
api.register_controllers(MeController)
api.register_controllers(AvatarController)


class _RefreshIn(Schema):
    refresh: str


class _TokenPair(Schema):
    access: str
    refresh: str


@api.post('/token/refresh', auth=None, response=_TokenPair, tags=['Auth'])
def token_refresh(request, data: _RefreshIn):
    try:
        old_token = RefreshToken(data.refresh)
        access = str(old_token.access_token)
        # Rotate: mint a new refresh token with a new JTI
        old_token.set_jti()
        old_token.set_exp()
        try:
            old_token.set_iat()
        except AttributeError:
            pass
        new_refresh = str(old_token)
        # Blacklist the original token so a stolen copy cannot be reused
        try:
            RefreshToken(data.refresh).blacklist()
        except Exception:
            pass
        return {'access': access, 'refresh': new_refresh}
    except Exception:
        raise HttpError(401, 'Token invalid or expired')


@api.get('/config', auth=None, tags=['Config'])
def get_config(request):
    return {'allow_registration': getattr(settings, 'ALLOW_REGISTRATION', False)}
