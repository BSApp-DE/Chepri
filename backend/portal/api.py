from accounts.auth import session_auth
from apps_registry.perms import accessible_profiles
from ninja_extra import api_controller, route

from .schemas import PortalAppSchema


@api_controller('/portal', tags=['Portal'], auth=session_auth)
class PortalController:
    @route.get('/apps', response=list[PortalAppSchema], auth=session_auth)
    def apps(self, request):
        """Launchable apps the user may access. Display data only (no secrets, no redirect URIs)."""
        profiles = (
            accessible_profiles(request.user)
            .filter(show_in_portal=True)
            .exclude(launch_url='')
            .order_by('display_name')
        )
        return [
            {
                'id': p.client_id,
                'display_name': p.display_name,
                'description': p.description,
                'launch_url': p.launch_url,
                'logo_url': f'/api/apps/{p.client_id}/logo' if p.logo else None,
            }
            for p in profiles
        ]
