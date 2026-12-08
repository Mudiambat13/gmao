"""Workflow des demandes d'intervention et des ordres de travail."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import (DemandeIntervention, HistoriqueOT, LignePiece, OrdreTravail, PlanMaintenance,
                      TransitionInvalide)
from .devises import Convertisseur, arrondi
from .notifications import notifier, notifier_permission
from .stock import enregistrer_mouvement


# ---------- Demandes d'intervention ----------
def changer_statut_demande(demande, nouveau, user, texte=""):
    if nouveau not in DemandeIntervention.TRANSITIONS.get(demande.statut, []):
        raise TransitionInvalide(
            f"Passage « {demande.get_statut_display()} » → « {dict(DemandeIntervention.STATUTS)[nouveau]} » interdit.")
    demande.statut = nouveau
    now = timezone.now()
    if nouveau == "analysee":
        demande.analyse, demande.analyse_par = texte, user
    elif nouveau in ("approuvee", "rejetee"):
        demande.decide_par, demande.decide_le = user, now
        if nouveau == "rejetee":
            demande.motif_rejet = texte
    demande.save()
    if nouveau == "soumise":
        notifier_permission("demande_traiter", "demande", f"Nouvelle demande {demande.numero}",
                            f"{demande.actif.code} : {demande.description[:120]}", demande.get_absolute_url(),
                            exclure=user)
    elif nouveau in ("approuvee", "rejetee") and demande.demandeur:
        notifier([demande.demandeur], "validation",
                 f"Demande {demande.numero} {'approuvée' if nouveau == 'approuvee' else 'rejetée'}",
                 texte[:200], demande.get_absolute_url(), exclure=user)
    return demande


def creer_ot_depuis_demande(demande, user, technicien=None, equipe=None, date_prevue=None, type_ot=None):
    """Étape finale du workflow : une demande approuvée devient un ordre de travail."""
    if demande.statut != "approuvee":
        raise TransitionInvalide("Seule une demande approuvée peut devenir un ordre de travail.")
    type_ot = type_ot or ("preventif" if demande.type_demande == "entretien" else "correctif")
    with transaction.atomic():
        ot = OrdreTravail.objects.create(
            actif=demande.actif, titre=f"{demande.get_type_demande_display()} – {demande.actif.nom}"[:200],
            description=demande.description, type_ot=type_ot, priorite=demande.priorite, statut="approuve",
            date_prevue=date_prevue, technicien=technicien, equipe=equipe, cree_par=user,
            date_panne=demande.date_demande if demande.type_demande == "panne" else None)
        HistoriqueOT.objects.create(ordre=ot, utilisateur=user, ancien_statut="", nouveau_statut="approuve",
                                    commentaire=f"Créé depuis la demande {demande.numero}")
        demande.ordre = ot
        demande.statut = "convertie"
        demande.save()
        if ot.date_panne:
            marquer_en_panne(ot.actif)
        if technicien or equipe:
            affecter(ot, technicien, equipe, user)
    return ot


def marquer_en_panne(actif):
    if actif.statut in ("actif", "maintenance"):
        actif.statut = "panne"
        actif.save(update_fields=["statut"])


# ---------- Ordres de travail ----------
def affecter(ot, technicien, equipe, user):
    ot.technicien, ot.equipe = technicien, equipe
    avant = ot.statut
    if avant in ("en_attente", "approuve", "planifie"):
        ot.statut = "affecte"
    ot.save()
    if ot.statut != avant:
        HistoriqueOT.objects.create(ordre=ot, utilisateur=user, ancien_statut=avant, nouveau_statut=ot.statut,
                                    commentaire=f"Affecté à {technicien or equipe}")
    cibles = []
    if technicien and technicien.utilisateur:
        cibles.append(technicien.utilisateur)
    if equipe:
        cibles += [m.utilisateur for m in equipe.membres.select_related("utilisateur") if m.utilisateur]
    notifier(cibles, "affectation", f"Intervention affectée : {ot.numero}", f"{ot.actif.code} – {ot.titre}",
             ot.get_absolute_url(), exclure=user)
    return ot


def M_has_demande(ot):
    from maintenance.models import DemandeIntervention
    return DemandeIntervention.objects.filter(ordre=ot).exists()


def changer_statut_ot(ot, nouveau, user, commentaire=""):
    """Transition contrôlée + notifications associées."""
    if nouveau == "termine":
        _calculer_main_oeuvre(ot)
    ot.changer_statut(nouveau, user, commentaire)
    if nouveau == "termine":
        notifier_permission("ot_valider", "termine", f"Intervention terminée à valider : {ot.numero}",
                            f"{ot.actif.code} – {ot.titre}", ot.get_absolute_url(), exclure=user)
        dem = getattr(ot, "demande", None) if M_has_demande(ot) else None
        if dem and dem.demandeur:
            notifier([dem.demandeur], "termine", f"Votre demande {dem.numero} est traitée",
                     ot.titre, ot.get_absolute_url(), exclure=user)
    elif nouveau == "valide":
        if ot.technicien and ot.technicien.utilisateur:
            notifier([ot.technicien.utilisateur], "validation", f"Intervention validée : {ot.numero}", ot.titre,
                     ot.get_absolute_url(), exclure=user)
    return ot


def _calculer_main_oeuvre(ot):
    """Si aucun coût de main-d'œuvre n'est saisi : durée × taux horaire du technicien."""
    t = ot.technicien
    if ot.cout_main_oeuvre == 0 and t and t.taux_horaire and ot.duree_heures:
        brut = Decimal(ot.duree_heures) * Decimal(t.taux_horaire)
        ot.cout_main_oeuvre = arrondi(Convertisseur().convertir(brut, t.devise_taux, ot.devise))
        ot.save()


STATUTS_PIECES_OK = OrdreTravail.OUVERTS


def ajouter_piece(ot, piece, quantite, user, autoriser_depassement=False):
    if ot.statut not in STATUTS_PIECES_OK:
        raise TransitionInvalide("Cet ordre est clos : impossible de modifier les pièces.")
    with transaction.atomic():
        mv = enregistrer_mouvement(piece, "sortie", quantite, user, ordre=ot, reference=ot.numero,
                                   motif=f"Consommation sur {ot.numero}",
                                   autoriser_depassement=autoriser_depassement)
        prix = arrondi(Convertisseur().convertir(piece.prix_unitaire, piece.devise, ot.devise))
        ligne = LignePiece.objects.create(ordre=ot, piece=piece, quantite=int(quantite), prix_unitaire=prix,
                                          mouvement=mv)
        ot.save()
    return ligne


def retirer_piece(ligne, user):
    ot = ligne.ordre
    if ot.statut not in STATUTS_PIECES_OK:
        raise TransitionInvalide("Cet ordre est clos : impossible de modifier les pièces.")
    with transaction.atomic():
        enregistrer_mouvement(ligne.piece, "entree", ligne.quantite, user, ordre=ot, reference=ot.numero,
                              motif=f"Retour depuis {ot.numero}")
        ligne.delete()
        ot.save()


# ---------- Maintenance préventive ----------
def generer_ots_preventifs(user=None):
    """Crée l'ordre de travail des plans arrivés à échéance (ou en retard) qui n'en ont pas d'ouvert."""
    crees = []
    today = timezone.localdate()
    for plan in PlanMaintenance.objects.filter(actif_plan=True).select_related("actif"):
        if plan.actif.statut in ("hors_service", "reforme") or plan.etat not in ("retard", "bientot"):
            continue
        if plan.ordres.filter(statut__in=OrdreTravail.OUVERTS).exists():
            continue
        prevue = plan.prochaine_date or today
        ot = OrdreTravail.objects.create(
            actif=plan.actif, plan=plan, titre=plan.nom, description=plan.description, type_ot="preventif",
            statut="planifie", priorite="haute" if plan.etat == "retard" else "normale",
            date_debut_prevue=prevue, date_prevue=prevue, cree_par=user)
        HistoriqueOT.objects.create(ordre=ot, utilisateur=user, nouveau_statut="planifie",
                                    commentaire="Généré automatiquement par la planification préventive")
        notifier_permission(["ot_gerer"], "preventif", f"Maintenance préventive planifiée : {ot.numero}",
                            f"{plan.actif.code} – {plan.nom} (échéance {prevue:%d/%m/%Y})", ot.get_absolute_url())
        crees.append(ot)
    return crees
