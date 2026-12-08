from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .services.audit import journaliser


@receiver(user_logged_in)
def _connexion(sender, request, user, **kw):
    journaliser(request, "connexion", utilisateur=user)


@receiver(user_logged_out)
def _deconnexion(sender, request, user, **kw):
    if user:
        journaliser(request, "déconnexion", utilisateur=user)


@receiver(user_login_failed)
def _echec(sender, credentials, request=None, **kw):
    journaliser(request, "échec de connexion", detail=f"identifiant : {credentials.get('username', '')}")


@receiver([post_save, post_delete], sender="maintenance.TauxChange")
def _invalide_cache_taux(sender, **kw):
    from django.core.cache import cache
    cache.delete("gmao_taux")
