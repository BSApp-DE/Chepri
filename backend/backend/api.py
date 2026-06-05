from django.conf import settings
from ninja import Schema
from ninja.errors import HttpError
from ninja_extra import NinjaExtraAPI
from ninja_jwt.tokens import RefreshToken

from accounts.api import AuthController
from user_management.api import GroupController, PermissionController, UserController

api = NinjaExtraAPI(
    title='WebApp API',
    version='1.0.0',
    description='WebApp Template API',
)

api.register_controllers(AuthController)
api.register_controllers(UserController)
api.register_controllers(GroupController)
api.register_controllers(PermissionController)


class _RefreshIn(Schema):
    refresh: str


class _TokenPair(Schema):
    access: str
    refresh: str


@api.post('/token/refresh', auth=None, response=_TokenPair, tags=['Auth'])
def token_refresh(request, data: _RefreshIn):
    try:
        token = RefreshToken(data.refresh)
        access = str(token.access_token)
        token.set_jti()
        token.set_exp()
        try:
            token.set_iat()
        except AttributeError:
            pass
        return {'access': access, 'refresh': str(token)}
    except Exception:
        raise HttpError(401, 'Token invalid or expired')


@api.get('/config', auth=None, tags=['Config'])
def get_config(request):
    return {'allow_registration': getattr(settings, 'ALLOW_REGISTRATION', False)}
