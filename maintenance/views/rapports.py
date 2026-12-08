"""Rapports (HTML, PDF, Excel, CSV) et page des indicateurs de performance."""
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from ..forms import PeriodeForm
from ..models import Departement, Parametre
from ..roles import requires
from ..services import kpi
from ..services.audit import journaliser
from ..services.exports import fmt, est_nombre, vers_csv, vers_pdf, vers_xlsx
from ..services.rapports import RAPPORTS
from ._common import entier


def _periode(request):
    today = timezone.localdate()
    form = PeriodeForm(request.GET or None, initial={"debut": today.replace(month=1, day=1), "fin": today})
    if request.GET.get("debut") and form.is_valid():
        return form.cleaned_data["debut"], form.cleaned_data["fin"], form
    return today.replace(month=1, day=1), today, form


@requires("rapport_voir")
def rapports_index(request):
    debut, fin, form = _periode(request)
    return render(request, "maintenance/rapports.html", {
        "rapports": [{"slug": k, "titre": v[0], "description": v[1]} for k, v in RAPPORTS.items()],
        "form": form, "debut": debut, "fin": fin})


@requires("rapport_voir")
def rapport_voir(request, slug):
    if slug not in RAPPORTS:
        raise Http404
    debut, fin, form = _periode(request)
    rapport = RAPPORTS[slug][2](debut, fin)
    entreprise = Parametre.get().nom_entreprise
    nom = f"{slug}_{debut:%Y%m%d}_{fin:%Y%m%d}"
    fmt_sortie = request.GET.get("format", "html")
    if fmt_sortie in ("pdf", "xlsx", "csv"):
        journaliser(request, "rapport exporté", detail=f"{rapport.titre} ({fmt_sortie}) {debut} → {fin}")
    if fmt_sortie == "pdf":
        resp = HttpResponse(vers_pdf(rapport, entreprise), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{nom}.pdf"'
        return resp
    if fmt_sortie == "xlsx":
        resp = HttpResponse(vers_xlsx(rapport, entreprise),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="{nom}.xlsx"'
        return resp
    if fmt_sortie == "csv":
        resp = HttpResponse(vers_csv(rapport), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{nom}.csv"'
        return resp
    sections = [{"titre": s.titre, "colonnes": s.colonnes, "total": len(s.lignes),
                 "lignes": [[(fmt(v), est_nombre(v)) for v in l] for l in s.lignes[:300]]} for s in rapport.sections]
    return render(request, "maintenance/rapport_voir.html", {
        "rapport": rapport, "resume": [(l, fmt(v)) for l, v in rapport.resume], "sections": sections, "form": form,
        "debut": debut, "fin": fin, "slug": slug, "qs": request.GET.urlencode()})


@requires("rapport_voir")
def kpi_page(request):
    debut, fin, form = _periode(request)
    dep = Departement.objects.filter(pk=entier(request.GET.get("departement"))).first()
    lignes, glob = kpi.kpi_equipements(debut, fin, dep)
    inter = kpi.kpi_interventions(debut, fin, dep)
    return render(request, "maintenance/kpi.html", {
        "form": form, "debut": debut, "fin": fin, "lignes": sorted(lignes, key=lambda l: (l["dispo"] is None, l["dispo"] or 0)),
        "g": glob, "i": inter, "departements": Departement.objects.all(), "dep": dep,
        "heures_jour": Parametre.get().heures_requises_jour})
