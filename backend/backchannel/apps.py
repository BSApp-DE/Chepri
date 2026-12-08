from django.apps import AppConfig


class BackchannelConfig(AppConfig):
    name = 'backchannel'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from . import signals  # noqa: F401  (connects receivers)
