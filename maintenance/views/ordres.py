"""Ordres de travail : workflow, affectation, tâches, pièces consommées, historique."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import (AffectationForm, LignePieceForm, OrdreExecutionForm, OrdreForm, PieceJointeForm, TacheForm)
from ..models import (HistoriqueOT, LignePiece, OrdreTravail, TacheOT, Technicien, TransitionInvalide)
from ..roles import has_perm, perms_user, requires
from ..services.audit import journaliser
from ..services.ordres import (affecter, ajouter_piece, changer_statut_ot, marquer_en_panne, retirer_piece)
from ..services.stock import MouvementInvalide, StockInsuffisant
from ._common import paginer, reponse_csv

# action -> (statut cible, permissions suffisantes, libellé, style)
ACTIONS = {
    "approuver": ("approuve", ["ot_gerer"], "Approuver", "sec"),
    "planifier": ("planifie", ["ot_gerer"], "Planifier", "sec"),
    "demarrer": ("en_cours", ["ot_executer", "ot_gerer"], "Démarrer", ""),
    "reprendre": ("en_cours", ["ot_executer", "ot_gerer"], "Reprendre", ""),
    "suspendre": ("suspendu", ["ot_executer", "ot_gerer"], "Suspendre", "sec"),
    "terminer": ("termine", ["ot_executer", "ot_gerer"], "Terminer", "green"),
    "valider": ("valide", ["ot_valider"], "Valider", "green"),
    "rouvrir": ("en_cours", ["ot_valider", "ot_gerer"], "Rouvrir", "sec"),
    "annuler": ("annule", ["ot_gerer"], "Annuler", "red"),
}


def peut_executer(user, ot, request=None):
    """Un responsable gère tout ; un technicien n'agit que sur les ordres qui lui (ou à son équipe) sont affectés."""
    p = perms_user(user, request)
    if "ot_gerer" in p:
        return True
    if "ot_executer" not in p:
        return False
    t = getattr(user, "technicien", None) if hasattr(user, "technicien") else None
    if t is None:
        return False
    return ot.technicien_id == t.pk or (ot.equipe_id and ot.equipe.membres.filter(pk=t.pk).exists())


def _actions_possibles(ot, user, request):
    res = []
    p = perms_user(user, request)
    for code, (cible, perms, libelle, style) in ACTIONS.items():
        if not ot.peut_passer_a(cible):
            continue
        if code == "reprendre" and ot.statut != "suspendu":
            continue
        if code == "demarrer" and ot.statut == "suspendu":
            continue
        if code == "rouvrir" and ot.statut != "termine":
            continue
        if code == "demarrer" and ot.statut == "termine":
            continue
        if not any(c in p for c in perms):
            continue
        if set(perms) <= {"ot_executer", "ot_gerer"} and not peut_executer(user, ot, request):
            continue
        if code == "valider" and ot.statut != "termine":
            continue
        lib = "Valider la remise en service" if code == "valider" and ot.type_ot == "correctif" else libelle
        res.append({"code": code, "libelle": lib, "style": style})
    return res


@requires("consulter")
def ot_list(request):
    qs = OrdreTravail.objects.select_related("actif", "technicien", "equipe")
    g = request.GET
    if g.get("q"):
        q = g["q"].strip()
        qs = qs.filter(Q(numero__icontains=q) | Q(titre__icontains=q) | Q(actif__nom__icontains=q) |
                       Q(actif__code__icontains=q) | Q(technicien__nom__icontains=q))
    if g.get("statut") == "ouverts":
        qs = qs.filter(statut__in=OrdreTravail.OUVERTS)
    elif g.get("statut") == "retard":
        qs = qs.filter(statut__in=OrdreTravail.OUVERTS, date_prevue__lt=timezone.localdate())
    elif g.get("statut"):
        qs = qs.filter(statut=g["statut"])
    for champ in ("type_ot", "priorite", "technicien", "actif"):
        if g.get(champ):
            qs = qs.filter(**{champ: g[champ]})
    if g.get("mes") and hasattr(request.user, "technicien"):
        qs = qs.filter(Q(technicien=request.user.technicien) | Q(equipe__membres=request.user.technicien)).distinct()
    if g.get("export") == "csv":
        return reponse_csv("ordres_de_travail", ["N°", "Équipement", "Titre", "Type", "Priorité", "Statut", "Technicien",
                                                 "Équipe", "Création", "Début prévu", "Fin prévue", "Clôture", "Durée (h)",
                                                 "Devise", "Estimé", "Réel"],
                           [[o.numero, o.actif.code, o.titre, o.get_type_ot_display(), o.get_priorite_display(),
                             o.get_statut_display(), o.technicien or "", o.equipe or "", o.date_creation,
                             o.date_debut_prevue or "", o.date_prevue or "", o.date_cloture or "", o.duree_heures,
                             o.devise, o.cout_estime, o.cout_total] for o in qs])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/ot_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "statuts": OrdreTravail.STATUT_CHOICES,
        "types": OrdreTravail.TYPE_CHOICES, "priorites": OrdreTravail.PRIORITE_CHOICES,
        "techniciens": Technicien.objects.filter(actif=True)})


@requires("consulter")
def ot_detail(request, pk):
    ot = get_object_or_404(OrdreTravail.objects.select_related("actif", "plan", "technicien", "equipe", "valide_par",
                                                                "demande"), pk=pk)
    p = perms_user(request.user, request)
    executer = peut_executer(request.user, ot, request)
    return render(request, "maintenance/ot_detail.html", {
        "ot": ot, "lignes": ot.lignes.select_related("piece"), "taches": ot.taches.all(),
        "historique": ot.historique.select_related("utilisateur"), "actions": _actions_possibles(ot, request.user, request),
        "executer": executer, "pieces_ok": executer and ot.statut in OrdreTravail.OUVERTS,
        "ligne_form": LignePieceForm(), "tache_form": TacheForm(), "affect_form": AffectationForm(initial={
            "technicien": ot.technicien, "equipe": ot.equipe}),
        "peut_depasser": "stock_sans_limite" in p, "mouvements": ot.mouvements.select_related("piece")[:20],
        "pjs": ot.pieces_jointes.all(), "pj_form": PieceJointeForm(), "pj_kind": "ordre", "pj_obj": ot,
        "etapes": [("en_attente", "En attente"), ("approuve", "Approuvé"), ("planifie", "Planifié"),
                   ("affecte", "Affecté"), ("en_cours", "En cours"), ("termine", "Terminé"), ("valide", "Validé")]})


@requires("ot_gerer", "ot_executer")
def ot_form(request, pk=None):
    ot = get_object_or_404(OrdreTravail, pk=pk) if pk else None
    gerer = has_perm(request.user, "ot_gerer", request)
    if ot is None and not gerer:
        raise PermissionDenied
    if ot is not None:
        if ot.statut in ("valide", "annule"):
            messages.error(request, "Cet ordre est clos : il n'est plus modifiable.")
            return redirect("ot_detail", pk=pk)
        if not peut_executer(request.user, ot, request):
            raise PermissionDenied
    classe = OrdreForm if gerer else OrdreExecutionForm
    initial = {}
    if not ot and request.GET.get("actif"):
        initial["actif"] = request.GET["actif"]
    if not ot and request.GET.get("type") in dict(OrdreTravail.TYPE_CHOICES):
        initial["type_ot"] = request.GET["type"]
    form = classe(request.POST or None, instance=ot, initial=initial)
    if request.method == "POST" and form.is_valid():
        nouveau = ot is None
        o = form.save(commit=False)
        if nouveau:
            o.cree_par = request.user
        o.save()
        if nouveau:
            HistoriqueOT.objects.create(ordre=o, utilisateur=request.user, nouveau_statut=o.statut,
                                        commentaire="Ordre créé")
            if o.technicien or o.equipe:
                affecter(o, o.technicien, o.equipe, request.user)
        if o.type_ot == "correctif" and o.date_panne and o.statut in OrdreTravail.OUVERTS:
            marquer_en_panne(o.actif)
        journaliser(request, "ordre de travail créé" if nouveau else "ordre de travail modifié", o)
        messages.success(request, f"Ordre {o.numero} enregistré.")
        return redirect("ot_detail", pk=o.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": f"Modifier {ot.numero}" if ot else "Nouvel ordre de travail", "retour": "ot_list"})


@requires("consulter")
@require_POST
def ot_action(request, pk, action):
    ot = get_object_or_404(OrdreTravail, pk=pk)
    if action not in ACTIONS or action not in [a["code"] for a in _actions_possibles(ot, request.user, request)]:
        raise PermissionDenied
    cible = ACTIONS[action][0]
    if action == "terminer" and ot.type_ot == "correctif" and not ot.cause_panne:
        messages.error(request, "Renseignez la cause de la panne (modifier l'ordre) avant de terminer un correctif.")
        return redirect("ot_detail", pk=pk)
    try:
        changer_statut_ot(ot, cible, request.user, request.POST.get("commentaire", "").strip()[:255])
    except TransitionInvalide as e:
        messages.error(request, str(e))
    else:
        journaliser(request, f"ordre de travail : {action}", ot)
        messages.success(request, f"{ot.numero} : « {ot.get_statut_display()} ».")
    return redirect("ot_detail", pk=pk)


@requires("ot_gerer")
@require_POST
def ot_affecter(request, pk):
    ot = get_object_or_404(OrdreTravail, pk=pk)
    if ot.statut not in OrdreTravail.OUVERTS:
        messages.error(request, "Cet ordre est clos.")
        return redirect("ot_detail", pk=pk)
    form = AffectationForm(request.POST)
    if form.is_valid():
        affecter(ot, form.cleaned_data["technicien"], form.cleaned_data["equipe"], request.user)
        journaliser(request, "ordre de travail affecté", ot, f"{ot.technicien or ''} {ot.equipe or ''}")
        messages.success(request, "Affectation enregistrée.")
    else:
        messages.error(request, "Choisissez un technicien et/ou une équipe.")
    return redirect("ot_detail", pk=pk)


# ---------- Pièces ----------
@requires("consulter")
@require_POST
def ligne_add(request, pk):
    ot = get_object_or_404(OrdreTravail, pk=pk)
    if not peut_executer(request.user, ot, request):
        raise PermissionDenied
    form = LignePieceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Pièce ou quantité invalide.")
        return redirect("ot_detail", pk=pk)
    d = form.cleaned_data
    depasser = d["autoriser_depassement"] and has_perm(request.user, "stock_sans_limite", request)
    try:
        ajouter_piece(ot, d["piece"], d["quantite"], request.user, depasser)
    except (StockInsuffisant, MouvementInvalide, TransitionInvalide) as e:
        messages.error(request, str(e))
    else:
        if depasser:
            journaliser(request, "sortie de stock avec dépassement", ot, f"{d['piece']} x{d['quantite']}")
        messages.success(request, "Pièce ajoutée et stock mis à jour.")
    return redirect("ot_detail", pk=pk)


@requires("consulter")
@require_POST
def ligne_delete(request, pk):
    ligne = get_object_or_404(LignePiece.objects.select_related("ordre"), pk=pk)
    if not peut_executer(request.user, ligne.ordre, request):
        raise PermissionDenied
    ot = ligne.ordre
    try:
        retirer_piece(ligne, request.user)
    except TransitionInvalide as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "Pièce retirée, stock rétabli.")
    return redirect("ot_detail", pk=ot.pk)


# ---------- Tâches ----------
@requires("consulter")
@require_POST
def tache_add(request, pk):
    ot = get_object_or_404(OrdreTravail, pk=pk)
    if not peut_executer(request.user, ot, request):
        raise PermissionDenied
    form = TacheForm(request.POST)
    if form.is_valid() and ot.statut in OrdreTravail.OUVERTS:
        t = form.save(commit=False)
        t.ordre, t.position = ot, ot.taches.count()
        t.save()
    return redirect("ot_detail", pk=pk)


@requires("consulter")
@require_POST
def tache_toggle(request, pk):
    t = get_object_or_404(TacheOT.objects.select_related("ordre"), pk=pk)
    if not peut_executer(request.user, t.ordre, request):
        raise PermissionDenied
    if t.ordre.statut in OrdreTravail.OUVERTS:
        t.fait = not t.fait
        t.save(update_fields=["fait"])
    return redirect("ot_detail", pk=t.ordre_id)


@requires("consulter")
@require_POST
def tache_delete(request, pk):
    t = get_object_or_404(TacheOT.objects.select_related("ordre"), pk=pk)
    if not peut_executer(request.user, t.ordre, request):
        raise PermissionDenied
    ot = t.ordre
    if ot.statut in OrdreTravail.OUVERTS:
        t.delete()
    return redirect("ot_detail", pk=ot.pk)
