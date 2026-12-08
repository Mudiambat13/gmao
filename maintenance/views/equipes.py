"""Techniciens, équipes, évaluations."""
from django.contrib import messages
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import EquipeForm, EvaluationForm, TechnicienForm
from ..models import Equipe, OrdreTravail, Technicien
from ..roles import requires
from ..services import kpi
from ..services.audit import journaliser
from ._common import paginer


@requires("consulter")
def technicien_list(request):
    qs = Technicien.objects.select_related("departement", "utilisateur")
    g = request.GET
    if g.get("q"):
        qs = qs.filter(Q(nom__icontains=g["q"]) | Q(specialites__icontains=g["q"]) | Q(competences__icontains=g["q"]))
    if g.get("dispo"):
        qs = qs.filter(disponible=True, actif=True)
    debut, fin = kpi.periode_annee()
    perf = {p["technicien"].pk: p for p in kpi.performance_techniciens(debut, fin)}
    page, base_qs = paginer(request, qs)
    for t in page:
        t.perf = perf.get(t.pk)
        t.nb_ouverts = t.ordres.filter(statut__in=OrdreTravail.OUVERTS).count()
    return render(request, "maintenance/technicien_list.html", {"page": page, "base_qs": base_qs, "g": g})


@requires("consulter")
def technicien_detail(request, pk):
    t = get_object_or_404(Technicien.objects.select_related("departement", "utilisateur"), pk=pk)
    debut, fin = kpi.periode_annee()
    perf = next((p for p in kpi.performance_techniciens(debut, fin) if p["technicien"].pk == t.pk), None)
    ots = t.ordres.select_related("actif")
    heures_total = ots.filter(statut__in=OrdreTravail.TERMINES).aggregate(h=Sum("duree_heures"))["h"] or 0
    return render(request, "maintenance/technicien_detail.html", {
        "t": t, "perf": perf, "ordres": ots[:15], "evaluations": t.evaluations.select_related("ordre")[:10],
        "heures_total": heures_total, "equipes": t.equipes.all(),
        "eval_form": EvaluationForm(), "annee": fin.year})


@requires("technicien_gerer")
def technicien_form(request, pk=None):
    t = get_object_or_404(Technicien, pk=pk) if pk else None
    form = TechnicienForm(request.POST or None, instance=t)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        journaliser(request, "technicien modifié" if t else "technicien créé", obj)
        messages.success(request, "Fiche technicien enregistrée.")
        return redirect("technicien_detail", pk=obj.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier le technicien" if t else "Nouveau technicien", "retour": "technicien_list"})


@requires("technicien_gerer")
@require_POST
def technicien_dispo(request, pk):
    t = get_object_or_404(Technicien, pk=pk)
    t.disponible = not t.disponible
    t.save(update_fields=["disponible"])
    messages.success(request, f"{t.nom} : {'disponible' if t.disponible else 'indisponible'}.")
    return redirect("technicien_detail", pk=pk)


@requires("evaluer")
@require_POST
def evaluation_add(request, pk):
    t = get_object_or_404(Technicien, pk=pk)
    form = EvaluationForm(request.POST)
    if form.is_valid():
        e = form.save(commit=False)
        e.technicien, e.evaluateur = t, request.user
        e.save()
        journaliser(request, "technicien évalué", t, f"note {e.note}/5")
        messages.success(request, "Évaluation enregistrée.")
    else:
        messages.error(request, "Évaluation invalide (note de 1 à 5).")
    return redirect("technicien_detail", pk=pk)


@requires("consulter")
def equipe_list(request):
    return render(request, "maintenance/equipe_list.html", {
        "equipes": Equipe.objects.select_related("chef").prefetch_related("membres")})


@requires("consulter")
def equipe_detail(request, pk):
    e = get_object_or_404(Equipe.objects.select_related("chef"), pk=pk)
    return render(request, "maintenance/equipe_detail.html", {
        "e": e, "membres": e.membres.all(), "ordres": e.ordres.select_related("actif")[:15]})


@requires("technicien_gerer")
def equipe_form(request, pk=None):
    e = get_object_or_404(Equipe, pk=pk) if pk else None
    form = EquipeForm(request.POST or None, instance=e)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        journaliser(request, "équipe modifiée" if e else "équipe créée", obj)
        messages.success(request, "Équipe enregistrée.")
        return redirect("equipe_detail", pk=obj.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier l'équipe" if e else "Nouvelle équipe", "retour": "equipe_list"})


@requires("technicien_gerer")
@require_POST
def equipe_delete(request, pk):
    e = get_object_or_404(Equipe, pk=pk)
    journaliser(request, "équipe supprimée", e)
    e.delete()
    messages.success(request, "Équipe supprimée.")
    return redirect("equipe_list")
