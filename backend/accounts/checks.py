from django.conf import settings
from django.core.checks import Warning, register


@register(deploy=True)
def django_admin_in_production(app_configs, **kwargs):
    if settings.ENABLE_DJANGO_ADMIN and not settings.DEBUG:
        return [
            Warning(
                'ENABLE_DJANGO_ADMIN=True in production.',
                hint='Prefer the Chepri admin UI/API; the Django admin enlarges the attack surface.',
                id='chepri.W001',
            )
        ]
    return []
