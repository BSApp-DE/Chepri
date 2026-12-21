from django.conf import settings
from ninja_extra import NinjaExtraAPI

from accounts.api import AuthController
from accounts.auth import session_auth
from apps_registry.api import AppController
from audit.api import AuditController, MyAuditController
from oidc.api import OIDCController
from portal.api import PortalController
from sessions_mgmt.api import MyGrantsController, UserSessionsController
from signup_protection.api import SignupProtectionController
from users.api import AvatarController, MeController
from user_management.api import GroupController, PermissionController, UserController
from user_management.security_api import UserSecurityController

# Secure by default: session cookie + CSRF + enrolled MFA. Public endpoints must say auth=None.
api = NinjaExtraAPI(
    title='Chepri API',
    version='1.0.0',
    description='Chepri Identity Provider API',
    auth=session_auth,
)

api.register_controllers(AuthController)
api.register_controllers(UserController)
api.register_controllers(UserSecurityController)
api.register_controllers(GroupController)
api.register_controllers(PermissionController)
api.register_controllers(MeController)
api.register_controllers(AvatarController)
api.register_controllers(AppController)
api.register_controllers(OIDCController)
api.register_controllers(PortalController)
api.register_controllers(MyAuditController)
api.register_controllers(AuditController)
api.register_controllers(MyGrantsController)
api.register_controllers(UserSessionsController)
api.register_controllers(SignupProtectionController)


@api.get('/config', auth=None, tags=['Config'])
def get_config(request):
    return {'allow_registration': settings.ALLOW_REGISTRATION}
