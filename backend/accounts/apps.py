from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from django.contrib import admin
        from .admin_site import MFAAdminSite

        admin.site.__class__ = MFAAdminSite
