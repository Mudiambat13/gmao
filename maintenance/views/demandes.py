"""Demandes d'intervention : créée → soumise → analysée → approuvée/rejetée → ordre de travail."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import ConversionForm, DemandeForm, PieceJointeForm, TexteDecisionForm
from ..models import Actif, DemandeIntervention, PieceJointe, TransitionInvalide
from ..roles import has_perm, requires
from ..services.audit import journaliser
from ..services.ordres import changer_statut_demande, creer_ot_depuis_demande
from ._common import paginer

ETAPES = [("creee", "Créée"), ("soumise", "Soumise"), ("analysee", "Analysée"), ("approuvee", "Approuvée"),
          ("convertie", "Ordre créé")]


@requires("consulter")
def demande_list(request):
    qs = DemandeIntervention.objects.select_related("actif", "demandeur")
    g = request.GET
    if g.get("q"):
        q = g["q"].strip()
        qs = qs.filter(Q(numero__icontains=q) | Q(description__icontains=q) | Q(actif__code__icontains=q) |
                       Q(actif__nom__icontains=q))
    if g.get("statut") == "attente":
        qs = qs.filter(statut__in=["soumise", "analysee", "approuvee"])
    elif g.get("statut"):
        qs = qs.filter(statut=g["statut"])
    for champ in ("type_demande", "priorite"):
        if g.get(champ):
            qs = qs.filter(**{champ: g[champ]})
    if g.get("mes"):
        qs = qs.filter(demandeur=request.user)
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/demande_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "statuts": DemandeIntervention.STATUTS,
        "types": DemandeIntervention.TYPES, "priorites": [("basse", "Basse"), ("normale", "Normale"),
                                                           ("haute", "Haute"), ("urgente", "Urgente")]})


@requires("demande_creer")
def demande_new(request):
    initial = {}
    if request.GET.get("actif"):
        initial["actif"] = Actif.objects.filter(pk=request.GET["actif"]).first()
    if request.GET.get("type") in dict(DemandeIntervention.TYPES):
        initial["type_demande"] = request.GET["type"]
        if request.GET["type"] in ("panne", "securite"):
            initial["priorite"] = "haute"
    form = DemandeForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.save(commit=False)
        d.demandeur = request.user
        d.save()
        for f in form.cleaned_data.get("photos", []):
            PieceJointe.objects.create(demande=d, fichier=f, categorie="photo", nom_original=f.name[:255],
                                       ajoute_par=request.user)
        if "soumettre" in request.POST:
            changer_statut_demande(d, "soumise", request.user)
            messages.success(request, f"Demande {d.numero} soumise.")
        else:
            messages.success(request, f"Demande {d.numero} enregistrée en brouillon.")
        return redirect("demande_detail", pk=d.pk)
    return render(request, "maintenance/demande_form.html", {"form": form})


@requires("consulter")
def demande_detail(request, pk):
    d = get_object_or_404(DemandeIntervention.objects.select_related("actif", "demandeur", "ordre", "analyse_par",
                                                                      "decide_par"), pk=pk)
    traiter = has_perm(request.user, "demande_traiter", request)
    index = [e[0] for e in ETAPES]
    return render(request, "maintenance/demande_detail.html", {
        "d": d, "etapes": ETAPES, "index": index.index(d.statut) if d.statut in index else -1,
        "peut_soumettre": d.statut == "creee" and (d.demandeur_id == request.user.pk or traiter),
        "peut_traiter": traiter, "decision_form": TexteDecisionForm(),
        "conversion_form": ConversionForm(initial={"type_ot": "preventif" if d.type_demande == "entretien" else "correctif"}),
        "pjs": d.pieces_jointes.all(), "pj_form": PieceJointeForm(), "pj_kind": "demande", "pj_obj": d})


@requires("consulter")
@require_POST
def demande_action(request, pk, action):
    d = get_object_or_404(DemandeIntervention, pk=pk)
    traiter = has_perm(request.user, "demande_traiter", request)
    cible = {"soumettre": "soumise", "analyser": "analysee", "approuver": "approuvee", "rejeter": "rejetee"}.get(action)
    if not cible:
        raise PermissionDenied
    if action == "soumettre":
        if not (d.demandeur_id == request.user.pk or traiter):
            raise PermissionDenied
    elif not traiter:
        raise PermissionDenied
    texte = request.POST.get("texte", "").strip()
    if action == "rejeter" and not texte:
        messages.error(request, "Indiquez le motif du rejet.")
        return redirect("demande_detail", pk=pk)
    try:
        changer_statut_demande(d, cible, request.user, texte)
    except TransitionInvalide as e:
        messages.error(request, str(e))
    else:
        journaliser(request, f"demande {action}", d, texte)
        messages.success(request, f"Demande {d.numero} : « {d.get_statut_display()} ».")
    return redirect("demande_detail", pk=pk)


@requires("ot_gerer")
@require_POST
def demande_convertir(request, pk):
    d = get_object_or_404(DemandeIntervention, pk=pk)
    form = ConversionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Formulaire invalide.")
        return redirect("demande_detail", pk=pk)
    try:
        ot = creer_ot_depuis_demande(d, request.user, form.cleaned_data["technicien"], form.cleaned_data["equipe"],
                                     form.cleaned_data["date_prevue"], form.cleaned_data["type_ot"])
    except TransitionInvalide as e:
        messages.error(request, str(e))
        return redirect("demande_detail", pk=pk)
    journaliser(request, "ordre créé depuis une demande", ot, d.numero)
    messages.success(request, f"Ordre de travail {ot.numero} créé.")
    return redirect("ot_detail", pk=ot.pk)
