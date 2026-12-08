"""Magasin : catalogue, mouvements (entrées, sorties, transferts), inventaires."""
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import MouvementForm, PieceForm
from ..models import CategoriePiece, MouvementStock, Piece
from ..roles import has_perm, requires
from ..services.audit import journaliser
from ..services.devises import Convertisseur
from ..services.stock import MouvementInvalide, StockInsuffisant, enregistrer_mouvement
from ._common import paginer, reponse_csv


@requires("consulter")
def piece_list(request):
    qs = Piece.objects.select_related("categorie", "fournisseur")
    g = request.GET
    if g.get("q"):
        q = g["q"].strip()
        qs = qs.filter(Q(reference__icontains=q) | Q(nom__icontains=q) | Q(fournisseur__nom__icontains=q) |
                       Q(emplacement__icontains=q))
    if g.get("categorie"):
        qs = qs.filter(categorie=g["categorie"])
    if g.get("bas"):
        qs = qs.filter(quantite__lte=F("seuil_alerte"))
    conv = Convertisseur()
    valeur = sum((conv.en_usd(p.prix_unitaire * max(p.quantite, 0), p.devise) for p in qs), 0)
    if g.get("export") == "csv":
        return reponse_csv("pieces", ["Référence", "Désignation", "Catégorie", "Unité", "Stock", "Min.", "Max.",
                                      "Prix unitaire", "Devise", "Emplacement"],
                           [[p.reference, p.nom, p.categorie or "", p.get_unite_display(), p.quantite, p.seuil_alerte,
                             p.stock_max or "", p.prix_unitaire, p.devise, p.emplacement] for p in qs])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/piece_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "categories": CategoriePiece.objects.all(), "valeur": valeur,
        "nb_bas": Piece.objects.filter(quantite__lte=F("seuil_alerte")).count()})


@requires("consulter")
def piece_detail(request, pk):
    piece = get_object_or_404(Piece.objects.select_related("categorie", "fournisseur"), pk=pk)
    mouvements = piece.mouvements.select_related("utilisateur", "ordre")[:30]
    return render(request, "maintenance/piece_detail.html", {
        "piece": piece, "mouvements": mouvements, "offres": piece.offres.select_related("fournisseur"),
        "form": MouvementForm(initial={"piece": piece, "type_mouvement": "entree", "quantite": 1}),
        "peut_depasser": has_perm(request.user, "stock_sans_limite", request)})


@requires("piece_gerer")
def piece_form(request, pk=None):
    piece = get_object_or_404(Piece, pk=pk) if pk else None
    form = PieceForm(request.POST or None, instance=piece)
    if request.method == "POST" and form.is_valid():
        initial = 0 if piece else form.cleaned_data.get("quantite") or 0
        p = form.save(commit=False)
        if not piece:
            p.quantite = 0
        p.save()
        if initial:
            enregistrer_mouvement(p, "entree", initial, request.user, motif="Stock initial")
        journaliser(request, "pièce modifiée" if piece else "pièce créée", p)
        messages.success(request, "Pièce enregistrée.")
        return redirect("piece_detail", pk=p.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier la pièce" if piece else "Nouvelle pièce", "retour": "piece_list"})


@requires("piece_gerer")
@require_POST
def piece_delete(request, pk):
    piece = get_object_or_404(Piece, pk=pk)
    if piece.lignepiece_set.exists() or piece.mouvements.filter(~Q(motif="Stock initial")).exists():
        messages.error(request, "Pièce déjà utilisée ou mouvementée : suppression impossible.")
        return redirect("piece_detail", pk=pk)
    journaliser(request, "pièce supprimée", piece)
    piece.mouvements.all().delete()
    piece.delete()
    messages.success(request, "Pièce supprimée.")
    return redirect("piece_list")


@requires("consulter")
def mouvement_list(request):
    qs = MouvementStock.objects.select_related("piece", "utilisateur", "ordre")
    g = request.GET
    for champ in ("piece", "type_mouvement", "ordre"):
        if g.get(champ):
            qs = qs.filter(**{champ: g[champ]})
    if g.get("debut"):
        qs = qs.filter(date__date__gte=g["debut"])
    if g.get("fin"):
        qs = qs.filter(date__date__lte=g["fin"])
    if g.get("q"):
        qs = qs.filter(Q(piece__nom__icontains=g["q"]) | Q(piece__reference__icontains=g["q"]) |
                       Q(reference__icontains=g["q"]))
    if g.get("export") == "csv":
        return reponse_csv("mouvements_stock", ["Date", "Pièce", "Type", "Quantité", "Variation", "Avant", "Après",
                                                "Ordre de travail", "Référence", "Motif", "Utilisateur"],
                           [[timezone.localtime(m.date).strftime("%d/%m/%Y %H:%M"), m.piece.reference,
                             m.get_type_mouvement_display(), m.quantite, m.delta, m.stock_avant, m.stock_apres,
                             m.ordre or "", m.reference, m.motif, m.utilisateur or ""] for m in qs])
    page, base_qs = paginer(request, qs, 25)
    return render(request, "maintenance/mouvement_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "types": MouvementStock.TYPES})


@requires("stock_mouvement")
def mouvement_new(request, piece_pk=None):
    initial = {}
    if piece_pk or request.GET.get("piece"):
        initial["piece"] = piece_pk or request.GET["piece"]
    form = MouvementForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        depasser = d["autoriser_depassement"] and has_perm(request.user, "stock_sans_limite", request)
        try:
            mv = enregistrer_mouvement(d["piece"], d["type_mouvement"], d["quantite"], request.user, ordre=d["ordre"],
                                       reference=d["reference"], motif=d["motif"],
                                       emplacement_dest=d["emplacement_dest"], autoriser_depassement=depasser)
        except (StockInsuffisant, MouvementInvalide) as e:
            form.add_error(None, str(e))
        else:
            if mv.depassement_autorise or d["type_mouvement"] == "inventaire":
                journaliser(request, f"stock : {d['type_mouvement']}", d["piece"],
                            f"{mv.stock_avant} → {mv.stock_apres}")
            messages.success(request, f"Mouvement enregistré : stock {mv.stock_avant} → {mv.stock_apres}.")
            return redirect("piece_detail", pk=d["piece"].pk)
    return render(request, "maintenance/mouvement_form.html", {
        "form": form, "peut_depasser": has_perm(request.user, "stock_sans_limite", request)})


@requires("stock_mouvement")
def inventaire(request):
    """Inventaire physique : on saisit les quantités comptées, les écarts génèrent des mouvements."""
    qs = Piece.objects.select_related("categorie").order_by("emplacement", "nom")
    if request.GET.get("categorie"):
        qs = qs.filter(categorie=request.GET["categorie"])
    if request.method == "POST":
        ecarts, date = 0, timezone.localdate()
        for p in qs:
            brut = request.POST.get(f"compte_{p.pk}", "").strip()
            if brut == "":
                continue
            try:
                compte = int(brut)
            except ValueError:
                continue
            if compte >= 0 and compte != p.quantite:
                enregistrer_mouvement(p, "inventaire", compte, request.user, reference=f"INV-{date:%Y%m%d}",
                                      motif="Inventaire physique")
                ecarts += 1
        journaliser(request, "inventaire validé", detail=f"{ecarts} écart(s) corrigé(s)")
        messages.success(request, f"Inventaire enregistré : {ecarts} écart(s) corrigé(s).")
        return redirect("piece_list")
    return render(request, "maintenance/inventaire.html", {"pieces": qs, "categories": CategoriePiece.objects.all(),
                                                           "cat": request.GET.get("categorie", "")})
