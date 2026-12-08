"""Finance : budgets, écarts prévu/réel, taux de change, paramètres."""
from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import BudgetForm, ParametreForm, TauxChangeForm
from ..models import Budget, Departement, OrdreTravail, Parametre, TauxChange
from ..roles import has_perm, requires
from ..services.audit import journaliser
from ..services.devises import Convertisseur, taux_courant
from ._common import entier

ZERO = Decimal(0)


@requires("rapport_voir")
def budget_list(request):
    today = timezone.localdate()
    annee = entier(request.GET.get("annee"), today.year)
    conv = Convertisseur()
    reel_dep, reel_total = defaultdict(lambda: ZERO), ZERO
    for o in OrdreTravail.objects.filter(statut__in=OrdreTravail.TERMINES, date_cloture__year=annee) \
            .select_related("actif"):
        c = conv.en_usd(o.cout_total, o.devise, o.date_cloture)
        reel_dep[o.actif.departement_id] += c
        reel_total += c
    budgets = {b.departement_id: b for b in Budget.objects.filter(annee=annee).select_related("departement")}
    lignes = []
    for dep in [None] + list(Departement.objects.all()):
        b = budgets.get(dep.pk if dep else None)
        prevu = conv.en_usd(b.montant, b.devise) if b else None
        reel = reel_total if dep is None else reel_dep.get(dep.pk, ZERO)
        if dep is None and not b:
            # pas de budget global : le total prévu est la somme des budgets départementaux
            prevu = sum((conv.en_usd(x.montant, x.devise) for x in budgets.values() if x.departement_id), ZERO) or None
        if prevu is None and reel == 0:
            continue
        lignes.append({"dep": dep, "budget": b, "prevu": prevu, "reel": reel,
                       "ecart": (prevu - reel) if prevu is not None else None,
                       "pct": float(reel / prevu * 100) if prevu else None})
    sans = reel_dep.get(None, ZERO)
    if sans:
        lignes.append({"dep": "Sans département", "budget": None, "prevu": None, "reel": sans, "ecart": None, "pct": None})
    return render(request, "maintenance/budget_list.html", {
        "annee": annee, "annees": range(today.year + 1, today.year - 4, -1), "lignes": lignes,
        "form": BudgetForm(initial={"annee": annee}), "peut_gerer": has_perm(request.user, "budget_gerer", request),
        "taux": taux_courant()})


@requires("budget_gerer")
@require_POST
def budget_save(request):
    form = BudgetForm(request.POST)
    if form.is_valid():
        d = form.cleaned_data
        b, _ = Budget.objects.update_or_create(annee=d["annee"], departement=d["departement"],
                                               defaults={"montant": d["montant"], "devise": d["devise"],
                                                         "notes": d["notes"]})
        journaliser(request, "budget enregistré", b, f"{b.montant} {b.devise}")
        messages.success(request, "Budget enregistré.")
        return redirect(f"/budgets/?annee={d['annee']}")
    messages.error(request, "Budget invalide.")
    return redirect("budget_list")


@requires("budget_gerer")
@require_POST
def budget_delete(request, pk):
    b = get_object_or_404(Budget, pk=pk)
    journaliser(request, "budget supprimé", b)
    annee = b.annee
    b.delete()
    return redirect(f"/budgets/?annee={annee}")


@requires("rapport_voir")
def taux_list(request):
    form = TauxChangeForm(request.POST or None, initial={"date": timezone.localdate()})
    if request.method == "POST":
        if not has_perm(request.user, "budget_gerer", request):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        if form.is_valid():
            t, _ = TauxChange.objects.update_or_create(date=form.cleaned_data["date"],
                                                       defaults={"usd_vers_cdf": form.cleaned_data["usd_vers_cdf"],
                                                                 "note": form.cleaned_data["note"]})
            journaliser(request, "taux de change enregistré", t)
            messages.success(request, "Taux enregistré.")
            return redirect("taux_list")
    return render(request, "maintenance/taux_list.html", {
        "form": form, "taux": TauxChange.objects.all()[:30], "courant": taux_courant(),
        "peut_gerer": has_perm(request.user, "budget_gerer", request)})


@requires("parametre_gerer")
def parametres(request):
    form = ParametreForm(request.POST or None, instance=Parametre.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        journaliser(request, "paramètres modifiés")
        messages.success(request, "Paramètres enregistrés.")
        return redirect("parametres")
    return render(request, "maintenance/form.html", {"form": form, "titre": "Paramètres généraux",
                                                      "retour": "dashboard"})
