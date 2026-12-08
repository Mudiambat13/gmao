"""Notifications internes (cloche + page) et e-mails optionnels."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail

from ..roles import get_role, permissions_du_role


def utilisateurs_avec(*codes):
    """Utilisateurs actifs dont le rôle possède au moins une des permissions."""
    cache, res = {}, []
    for u in get_user_model().objects.filter(is_active=True).prefetch_related("groups"):
        r = get_role(u)
        if r not in cache:
            cache[r] = permissions_du_role(r)
        if any(c in cache[r] for c in codes):
            res.append(u)
    return res


def notifier(destinataires, type_notif, titre, message="", lien="", exclure=None):
    """Crée une notification par destinataire (sans doublon tant que la précédente n'est pas lue)."""
    from ..models import Notification, Parametre
    emails_actifs = Parametre.get().emails_actifs
    crees = 0
    for u in {d.pk: d for d in destinataires if d}.values():
        if exclure and u.pk == exclure.pk:
            continue
        if Notification.objects.filter(destinataire=u, type_notif=type_notif, titre=titre, lien=lien,
                                       lue=False).exists():
            continue
        Notification.objects.create(destinataire=u, type_notif=type_notif, titre=titre[:160],
                                    message=message[:300], lien=lien[:200])
        crees += 1
        profil = getattr(u, "profil", None)
        if emails_actifs and u.email and profil and profil.email_notif:
            send_mail(f"[GMAO] {titre}", f"{message}\n\n{lien}", settings.DEFAULT_FROM_EMAIL, [u.email],
                      fail_silently=True)
    return crees


def notifier_permission(codes, type_notif, titre, message="", lien="", exclure=None):
    if isinstance(codes, str):
        codes = [codes]
    return notifier(utilisateurs_avec(*codes), type_notif, titre, message, lien, exclure)
