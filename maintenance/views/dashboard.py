"""Tableau de bord, API JSON, recherche globale, notifications."""
from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import (Actif, DemandeIntervention, Fournisseur, Notification, OrdreTravail, Piece)
from ..roles import has_perm, requires
from ..services import kpi
from ..services.alertes import verifier_alertes
from ..services.ordres import generer_ots_preventifs
from ._common import entier, paginer


def _masquer_couts(js):
    g = js["graphiques"]
    for cle in ("depenses", "dep_mo", "dep_pieces", "dep_ext"):
        g[cle] = []
    g["budget_mensuel"] = None
    g["cout_equip"] = {"labels": [], "noms": [], "valeurs": []}
    js["cartes"]["depenses_mois"] = None
    js["kpi"]["cout"] = None
    return js


@requires("consulter")
def dashboard(request):
    if getattr(settings, "GMAO_AUTO_PLANIFICATION", True) and cache.add("gmao_auto_prev", 1, 3600):
        generer_ots_preventifs()
        verifier_alertes()
    today = timezone.localdate()
    annee = entier(request.GET.get("annee"), today.year)
    data = kpi.donnees_dashboard(annee)
    js = kpi.donnees_json(data)
    voir_couts = has_perm(request.user, "rapport_voir", request)
    if not voir_couts:
        js = _masquer_couts(js)
    return render(request, "maintenance/dashboard.html", {
        "d": data, "js": js, "voir_couts": voir_couts, "annee": data["annee"],
        "annees": range(today.year, today.year - 5, -1)})


@requires("consulter")
def api_dashboard(request):
    """Données actualisées pour les graphiques (appelé périodiquement par la page)."""
    annee = entier(request.GET.get("annee"), timezone.localdate().year)
    js = kpi.donnees_json(kpi.donnees_dashboard(annee))
    if not has_perm(request.user, "rapport_voir", request):
        js = _masquer_couts(js)
    return JsonResponse(js)


@requires("consulter")
def recherche(request):
    q = request.GET.get("q", "").strip()
    res = {}
    if len(q) >= 2:
        res["actifs"] = Actif.objects.filter(
            Q(code__icontains=q) | Q(nom__icontains=q) | Q(numero_serie__icontains=q) |
            Q(immatriculation__icontains=q) | Q(marque__icontains=q))[:10]
        res["ordres"] = OrdreTravail.objects.filter(
            Q(numero__icontains=q) | Q(titre__icontains=q)).select_related("actif")[:10]
        res["demandes"] = DemandeIntervention.objects.filter(
            Q(numero__icontains=q) | Q(description__icontains=q)).select_related("actif")[:10]
        res["pieces"] = Piece.objects.filter(Q(reference__icontains=q) | Q(nom__icontains=q))[:10]
        res["fournisseurs"] = Fournisseur.objects.filter(nom__icontains=q)[:10]
    total = sum(len(v) for v in res.values())
    return render(request, "maintenance/recherche.html", {"q": q, "res": res, "total": total})


# ---------- Notifications ----------
@requires("consulter")
def notifications_liste(request):
    qs = Notification.objects.filter(destinataire=request.user)
    if request.GET.get("non_lues"):
        qs = qs.filter(lue=False)
    page, base_qs = paginer(request, qs, 20)
    return render(request, "maintenance/notifications.html", {"page": page, "base_qs": base_qs,
                                                              "non_lues": request.GET.get("non_lues")})


@requires("consulter")
def notifications_compte(request):
    """Interrogé toutes les 30 s par le navigateur : met à jour la cloche et affiche les nouveautés."""
    qs = Notification.objects.filter(destinataire=request.user, lue=False)
    derniere = entier(request.GET.get("apres"), 0)
    nouvelles = qs.filter(pk__gt=derniere).order_by("pk")[:5]
    return JsonResponse({
        "n": qs.count(),
        "dernier_id": (qs.order_by("-pk").values_list("pk", flat=True).first() or 0),
        "nouvelles": [{"id": n.pk, "titre": n.titre, "message": n.message, "type": n.type_notif,
                       "lien": f"/notifications/{n.pk}/lire/"} for n in nouvelles]})


@requires("consulter")
@require_POST
def notification_lire(request, pk):
    n = get_object_or_404(Notification, pk=pk, destinataire=request.user)
    n.lue = True
    n.save(update_fields=["lue"])
    return redirect(n.lien or "notifications")


@requires("consulter")
def notification_ouvrir(request, pk):
    """Lien direct depuis une alerte : marque comme lue puis ouvre la cible."""
    n = get_object_or_404(Notification, pk=pk, destinataire=request.user)
    if not n.lue:
        n.lue = True
        n.save(update_fields=["lue"])
    return redirect(n.lien or "notifications")


@requires("consulter")
@require_POST
def notifications_tout_lire(request):
    Notification.objects.filter(destinataire=request.user, lue=False).update(lue=True)
    return redirect("notifications")
