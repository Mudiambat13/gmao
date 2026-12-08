"""Journalisation des actions sensibles."""


def _ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")) or None


def journaliser(request, action, objet=None, detail="", utilisateur=None):
    """Enregistre une ligne d'audit. `request` peut être None (commandes, tâches planifiées)."""
    from ..models import AuditLog
    user = utilisateur or (getattr(request, "user", None) if request is not None else None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    AuditLog.objects.create(
        utilisateur=user, nom_utilisateur=(user.get_username() if user else ""),
        action=action, objet=str(objet)[:160] if objet is not None else "",
        objet_id=str(getattr(objet, "pk", "") or "")[:40], detail=detail[:2000], ip=_ip(request))
