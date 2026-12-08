"""Pièces jointes : photos et documents liés aux équipements, ordres, demandes et bons de commande."""
import mimetypes

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from ..forms import PieceJointeForm
from ..models import Actif, BonCommande, DemandeIntervention, OrdreTravail, PieceJointe
from ..roles import has_perm, requires
from ..services.audit import journaliser

CIBLES = {"actif": (Actif, "actif"), "ordre": (OrdreTravail, "ordre"), "demande": (DemandeIntervention, "demande"),
          "bon_commande": (BonCommande, "bon_commande")}


@requires("fichier_ajouter")
@require_POST
def pj_add(request, kind, pk):
    if kind not in CIBLES:
        raise Http404
    modele, champ = CIBLES[kind]
    cible = get_object_or_404(modele, pk=pk)
    form = PieceJointeForm(request.POST, request.FILES)
    if form.is_valid():
        pj = form.save(commit=False)
        setattr(pj, champ, cible)
        pj.nom_original = request.FILES["fichier"].name[:255]
        pj.ajoute_par = request.user
        pj.save()
        messages.success(request, "Fichier ajouté.")
    else:
        for erreurs in form.errors.values():
            for e in erreurs:
                messages.error(request, e)
    return redirect(cible.get_absolute_url())


@requires("consulter")
def pj_file(request, pk):
    """Sert le fichier après contrôle de connexion : les médias ne sont jamais publics."""
    pj = get_object_or_404(PieceJointe, pk=pk)
    try:
        f = pj.fichier.open("rb")
    except FileNotFoundError:
        raise Http404("Fichier introuvable")
    ctype = mimetypes.guess_type(pj.fichier.name)[0] or "application/octet-stream"
    resp = FileResponse(f, content_type=ctype, as_attachment=not pj.est_image, filename=pj.nom_original or None)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp


@requires("consulter")
@require_POST
def pj_delete(request, pk):
    pj = get_object_or_404(PieceJointe, pk=pk)
    if not (has_perm(request.user, "fichier_supprimer", request) or
            (has_perm(request.user, "fichier_ajouter", request) and pj.ajoute_par_id == request.user.id)):
        raise PermissionDenied
    retour = pj.cible_url
    journaliser(request, "fichier supprimé", detail=pj.nom_original)
    pj.delete()
    messages.success(request, "Fichier supprimé.")
    return redirect(retour)
