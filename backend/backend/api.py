from django.conf import settings
from ninja_extra import NinjaExtraAPI
from ninja_jwt.controller import NinjaJWTDefaultController

from accounts.api import AuthController
from user_management.api import GroupController, PermissionController, UserController

api = NinjaExtraAPI(
    title='WebApp API',
    version='1.0.0',
    description='WebApp Template API',
)

api.register_controllers(NinjaJWTDefaultController)
api.register_controllers(AuthController)
api.register_controllers(UserController)
api.register_controllers(GroupController)
api.register_controllers(PermissionController)


@api.get('/config', auth=None, tags=['Config'])
def get_config(request):
    return {'allow_registration': getattr(settings, 'ALLOW_REGISTRATION', False)}
