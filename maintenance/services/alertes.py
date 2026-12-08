"""Génération des alertes (maintenance à venir/en retard, retards d'OT, stock faible, garanties)."""
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from ..models import Actif, OrdreTravail, Piece, PlanMaintenance
from .notifications import notifier, notifier_permission


def verifier_alertes():
    n, today = 0, timezone.localdate()
    for plan in PlanMaintenance.objects.filter(actif_plan=True).select_related("actif"):
        if plan.actif.statut in ("hors_service", "reforme"):
            continue
        if plan.etat == "retard":
            n += notifier_permission(["ot_gerer", "plan_gerer"], "retard",
                                     f"Maintenance en retard : {plan.nom} ({plan.actif.code})",
                                     "L'échéance est dépassée.", plan.actif.get_absolute_url())
        elif plan.etat == "bientot":
            n += notifier_permission(["ot_gerer", "plan_gerer"], "preventif",
                                     f"Maintenance à venir : {plan.nom} ({plan.actif.code})",
                                     "Échéance proche.", plan.actif.get_absolute_url())
    for ot in OrdreTravail.objects.filter(statut__in=OrdreTravail.OUVERTS, date_prevue__lt=today) \
            .select_related("actif", "technicien__utilisateur"):
        cibles = [ot.technicien.utilisateur] if ot.technicien and ot.technicien.utilisateur else []
        n += notifier(cibles, "retard", f"Intervention en retard : {ot.numero}", ot.titre, ot.get_absolute_url())
        n += notifier_permission("ot_gerer", "retard", f"Intervention en retard : {ot.numero}", ot.titre,
                                 ot.get_absolute_url())
    for p in Piece.objects.filter(quantite__lte=F("seuil_alerte")):
        n += notifier_permission(["stock_mouvement", "piece_gerer"], "stock", f"Stock faible : {p.nom}",
                                 f"Il reste {p.quantite} (minimum {p.seuil_alerte}).", p.get_absolute_url())
    for a in Actif.objects.filter(garantie_fin__range=(today, today + timedelta(days=30))):
        n += notifier_permission("actif_gerer", "info", f"Garantie bientôt expirée : {a.code}",
                                 f"Fin de garantie le {a.garantie_fin:%d/%m/%Y}.", a.get_absolute_url())
    return n
