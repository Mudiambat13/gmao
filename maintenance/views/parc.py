"""Parc : équipements, QR codes, relevés, plans préventifs, calendrier, référentiels."""
import calendar
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import (ActifForm, CategorieForm, CategoriePieceForm, DepartementForm, PieceJointeForm, PlanForm,
                     ReleveForm, SiteForm)
from ..models import (Actif, Categorie, CategoriePiece, Departement, OrdreTravail, PlanMaintenance, Site)
from ..roles import has_perm, requires
from ..services.audit import journaliser
from ..services.ordres import generer_ots_preventifs
from ..services.qr import qr_svg
from ._common import paginer, reponse_csv


# ---------- Équipements ----------
@requires("consulter")
def actif_list(request):
    qs = Actif.objects.select_related("categorie", "site", "departement")
    g = request.GET
    q = g.get("q", "").strip()
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(nom__icontains=q) | Q(marque__icontains=q) | Q(modele__icontains=q) |
                       Q(immatriculation__icontains=q) | Q(numero_serie__icontains=q))
    for champ in ("type_actif", "statut", "criticite", "departement", "categorie", "site"):
        if g.get(champ):
            qs = qs.filter(**{champ: g[champ]})
    if g.get("export") == "csv":
        return reponse_csv("equipements", ["Code", "Désignation", "Type", "Catégorie", "Département", "Localisation",
                                           "Marque", "Modèle", "Immatriculation", "État", "Criticité", "Compteur"],
                           [[a.code, a.nom, a.get_type_actif_display(), a.categorie or "", a.departement or "",
                             a.site or "", a.marque, a.modele, a.immatriculation, a.get_statut_display(),
                             a.get_criticite_display(), a.compteur] for a in qs])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/actif_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "types": Actif.TYPE_CHOICES, "statuts": Actif.STATUT_CHOICES,
        "criticites": Actif.CRITICITE_CHOICES, "departements": Departement.objects.all(),
        "categories": Categorie.objects.all(), "sites": Site.objects.all()})


@requires("consulter")
def actif_detail(request, pk):
    actif = get_object_or_404(Actif.objects.select_related("categorie", "site", "departement", "fournisseur"), pk=pk)
    if request.method == "POST" and "valeur" in request.POST:
        if not has_perm(request.user, "releve_saisir", request):
            raise PermissionDenied
        form = ReleveForm(request.POST)
        if form.is_valid():
            r = form.save(commit=False)
            r.actif = actif
            r.save()
            messages.success(request, "Relevé de compteur enregistré.")
            return redirect("actif_detail", pk=pk)
    else:
        form = ReleveForm()
    return render(request, "maintenance/actif_detail.html", {
        "actif": actif, "plans": actif.plans.all(), "ordres": actif.ordres.select_related("technicien")[:12],
        "demandes": actif.demandes.all()[:6], "releves": actif.releves.all()[:8], "releve_form": form,
        "pjs": actif.pieces_jointes.all(), "pj_form": PieceJointeForm(), "pj_kind": "actif", "pj_obj": actif,
        "scan_url": request.build_absolute_uri(reverse("qr_scan", args=[actif.uid]))})


@requires("actif_gerer")
def actif_form(request, pk=None):
    actif = get_object_or_404(Actif, pk=pk) if pk else None
    form = ActifForm(request.POST or None, instance=actif)
    if request.method == "POST" and form.is_valid():
        a = form.save()
        journaliser(request, "équipement modifié" if actif else "équipement créé", a)
        messages.success(request, "Équipement enregistré.")
        return redirect("actif_detail", pk=a.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier l'équipement" if actif else "Nouvel équipement", "retour": "actif_list"})


@requires("actif_gerer")
@require_POST
def actif_delete(request, pk):
    actif = get_object_or_404(Actif, pk=pk)
    if actif.ordres.exists() or actif.demandes.exists():
        messages.error(request, "Suppression impossible : cet équipement a un historique. Passez-le plutôt en « Réformé ».")
        return redirect("actif_detail", pk=pk)
    journaliser(request, "équipement supprimé", actif)
    actif.delete()
    messages.success(request, "Équipement supprimé.")
    return redirect("actif_list")


# ---------- QR code ----------
@requires("consulter")
def actif_qr(request, pk):
    actif = get_object_or_404(Actif, pk=pk)
    url = request.build_absolute_uri(reverse("qr_scan", args=[actif.uid]))
    return HttpResponse(qr_svg(url), content_type="image/svg+xml")


@requires("consulter")
def etiquettes(request):
    """Planche d'étiquettes QR imprimable (un équipement ou tous les équipements filtrés)."""
    qs = Actif.objects.exclude(statut="reforme")
    if request.GET.get("actif"):
        qs = qs.filter(pk=request.GET["actif"])
    elif request.GET.get("departement"):
        qs = qs.filter(departement=request.GET["departement"])
    items = [{"actif": a, "svg": qr_svg(request.build_absolute_uri(reverse("qr_scan", args=[a.uid])), 6).decode()}
             for a in qs]
    return render(request, "maintenance/etiquettes.html", {"items": items})


@requires("consulter")
def qr_scan(request, uid):
    """Page ouverte en scannant le QR code : état, historique et actions selon les permissions."""
    actif = Actif.objects.filter(uid=uid).select_related("categorie", "site", "departement").first()
    if not actif:
        raise Http404
    return render(request, "maintenance/qr_scan.html", {
        "actif": actif, "ordres": actif.ordres.all()[:5], "plans": actif.plans.filter(actif_plan=True),
        "ouverts": actif.ordres.filter(statut__in=OrdreTravail.OUVERTS).count()})


# ---------- Plans préventifs ----------
@requires("consulter")
def plan_list(request):
    plans = list(PlanMaintenance.objects.select_related("actif"))
    etat = request.GET.get("etat")
    if etat:
        plans = [p for p in plans if p.etat == etat]
    ordre = {"retard": 0, "bientot": 1, "ok": 2}
    plans.sort(key=lambda p: (ordre[p.etat], p.prochaine_date or date.max))
    page, base_qs = paginer(request, plans, 20)
    return render(request, "maintenance/plan_list.html", {"page": page, "base_qs": base_qs, "etat": etat})


@requires("consulter")
def plan_detail(request, pk):
    plan = get_object_or_404(PlanMaintenance.objects.select_related("actif"), pk=pk)
    return render(request, "maintenance/plan_detail.html", {"plan": plan, "ordres": plan.ordres.all()[:15]})


@requires("plan_gerer")
def plan_form(request, pk=None):
    plan = get_object_or_404(PlanMaintenance, pk=pk) if pk else None
    initial = {"actif": request.GET.get("actif")} if not plan else None
    form = PlanForm(request.POST or None, instance=plan, initial=initial)
    if request.method == "POST" and form.is_valid():
        p = form.save()
        journaliser(request, "plan préventif modifié" if plan else "plan préventif créé", p)
        messages.success(request, "Plan de maintenance enregistré.")
        return redirect("plan_list")
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier le plan" if plan else "Nouveau plan préventif", "retour": "plan_list"})


@requires("plan_gerer")
@require_POST
def plan_delete(request, pk):
    plan = get_object_or_404(PlanMaintenance, pk=pk)
    journaliser(request, "plan préventif supprimé", plan)
    plan.delete()
    messages.success(request, "Plan supprimé.")
    return redirect("plan_list")


@requires("ot_gerer")
@require_POST
def plan_generer_ot(request, pk):
    from ..models import HistoriqueOT
    plan = get_object_or_404(PlanMaintenance, pk=pk)
    deja = plan.ordres.filter(statut__in=OrdreTravail.OUVERTS).first()
    if deja:
        messages.info(request, f"Un ordre est déjà ouvert pour ce plan : {deja.numero}.")
        return redirect("ot_detail", pk=deja.pk)
    prevue = plan.prochaine_date or timezone.localdate()
    ot = OrdreTravail.objects.create(
        actif=plan.actif, plan=plan, titre=plan.nom, description=plan.description, type_ot="preventif",
        statut="planifie", priorite="haute" if plan.etat == "retard" else "normale", date_debut_prevue=prevue,
        date_prevue=prevue, cree_par=request.user)
    HistoriqueOT.objects.create(ordre=ot, utilisateur=request.user, nouveau_statut="planifie",
                                commentaire="Généré depuis le plan préventif")
    messages.success(request, f"Ordre de travail {ot.numero} créé.")
    return redirect("ot_detail", pk=ot.pk)


@requires("ot_gerer")
@require_POST
def plans_generer_tous(request):
    crees = generer_ots_preventifs(request.user)
    if crees:
        journaliser(request, "génération des préventifs", detail=f"{len(crees)} ordre(s) créé(s)")
        messages.success(request, f"{len(crees)} ordre(s) de travail préventif(s) généré(s).")
    else:
        messages.info(request, "Aucun plan à échéance sans ordre ouvert.")
    return redirect("plan_list")


@requires("consulter")
def calendrier(request):
    """Calendrier mensuel : ordres prévus + échéances des plans préventifs."""
    today = timezone.localdate()
    try:
        a, m = [int(x) for x in request.GET.get("mois", f"{today.year}-{today.month}").split("-")]
        date(a, m, 1)
    except (ValueError, TypeError):
        a, m = today.year, today.month
    semaines = calendar.Calendar(firstweekday=0).monthdatescalendar(a, m)
    debut, fin = semaines[0][0], semaines[-1][-1]
    events = {}

    def ajoute(d, label, url, classe):
        events.setdefault(d, []).append({"label": label, "url": url, "classe": classe})

    for ot in OrdreTravail.objects.filter(date_prevue__range=(debut, fin)).exclude(statut="annule") \
            .select_related("actif"):
        classe = "retard" if ot.en_retard else ("fait" if ot.statut in OrdreTravail.TERMINES else ot.type_ot)
        ajoute(ot.date_prevue, f"{ot.actif.code} · {ot.titre[:24]}", ot.get_absolute_url(), classe)
    for p in PlanMaintenance.objects.filter(actif_plan=True).select_related("actif"):
        d = p.prochaine_date
        if d and debut <= d <= fin and not p.ordres.filter(statut__in=OrdreTravail.OUVERTS).exists():
            ajoute(d, f"Échéance · {p.actif.code} · {p.nom[:20]}", p.get_absolute_url(), "echeance")
    prev = date(a - 1, 12, 1) if m == 1 else date(a, m - 1, 1)
    suiv = date(a + 1, 1, 1) if m == 12 else date(a, m + 1, 1)
    from ..services.kpi import MOIS_FR
    return render(request, "maintenance/calendrier.html", {
        "semaines": semaines, "events": events, "mois": m, "annee": a, "titre": f"{MOIS_FR[m - 1].capitalize()} {a}",
        "prev": f"{prev.year}-{prev.month}", "suiv": f"{suiv.year}-{suiv.month}", "today": today,
        "jours": ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]})


# ---------- Référentiels ----------
REFERENTIELS = {
    "departement": (Departement, DepartementForm, "Département", "Départements", "actifs"),
    "categorie": (Categorie, CategorieForm, "Catégorie d'équipement", "Catégories d'équipements", "actif"),
    "site": (Site, SiteForm, "Localisation", "Localisations", "actif"),
    "categoriepiece": (CategoriePiece, CategoriePieceForm, "Catégorie de pièce", "Catégories de pièces", "pieces"),
}


@requires("consulter")
def referentiels(request):
    forms = {k: v[1](prefix=k) for k, v in REFERENTIELS.items()}
    if request.method == "POST":
        if not has_perm(request.user, "actif_gerer", request):
            raise PermissionDenied
        for k, (model, formclass, lib, _, _) in REFERENTIELS.items():
            if f"{k}-nom" in request.POST:
                f = formclass(request.POST, prefix=k)
                if f.is_valid():
                    obj = f.save()
                    journaliser(request, "référentiel ajouté", obj, lib)
                    messages.success(request, f"{lib} ajouté(e).")
                    return redirect("referentiels")
                forms[k] = f
    blocs = [{"cle": k, "titre": pluriel, "form": forms[k], "objets": model.objects.annotate(n=Count(rel))}
             for k, (model, _, _, pluriel, rel) in REFERENTIELS.items()]
    return render(request, "maintenance/referentiels.html", {"blocs": blocs})


@requires("actif_gerer")
@require_POST
def referentiel_delete(request, kind, pk):
    if kind not in REFERENTIELS:
        raise Http404
    obj = get_object_or_404(REFERENTIELS[kind][0], pk=pk)
    journaliser(request, "référentiel supprimé", obj)
    obj.delete()
    messages.success(request, "Élément supprimé.")
    return redirect("referentiels")
