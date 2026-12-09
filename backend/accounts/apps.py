from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from . import checks  # noqa: F401  (registers system checks)
        from .admin_site import install

        install()  # harmless while /django-admin/ is not mounted (ENABLE_DJANGO_ADMIN=False)
