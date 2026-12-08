from django.apps import AppConfig
from django.db.models.signals import post_migrate


class MaintenanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "maintenance"
    verbose_name = "Gestion de maintenance"

    def ready(self):
        from . import signals  # noqa: F401
        from .roles import seed_defaults
        post_migrate.connect(seed_defaults, sender=self)
