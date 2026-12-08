"""Fournisseurs et achats : demande d'achat → validation → bon de commande → réception → facture."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import (ArticleFournisseurForm, BonCommandeForm, DemandeAchatForm, FactureForm, FournisseurForm,
                     LigneBCForm, LigneDAForm, PieceJointeForm)
from ..models import (ArticleFournisseur, BonCommande, DemandeAchat, FactureFournisseur, Fournisseur,
                      LigneBonCommande, LigneDemandeAchat, LigneReception, Reception)
from ..roles import has_perm, perms_user, requires
from ..services.audit import journaliser
from ..services.notifications import notifier, notifier_permission
from ..services.stock import enregistrer_mouvement
from ._common import paginer


def _peut_valider(user, createur, request):
    """Séparation des tâches : on ne valide pas ce qu'on a soi-même créé (sauf administrateur)."""
    p = perms_user(user, request)
    return "achat_valider" in p and (createur is None or createur.pk != user.pk or "utilisateur_gerer" in p)


# ---------- Fournisseurs ----------
@requires("consulter")
def fournisseur_list(request):
    qs = Fournisseur.objects.all()
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(nom__icontains=q) | Q(contact__icontains=q) | Q(telephone__icontains=q))
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/fournisseur_list.html", {"page": page, "base_qs": base_qs, "q": q})


@requires("consulter")
def fournisseur_detail(request, pk):
    f = get_object_or_404(Fournisseur, pk=pk)
    return render(request, "maintenance/fournisseur_detail.html", {
        "f": f, "catalogue": f.catalogue.select_related("piece"), "commandes": f.commandes.all()[:15],
        "factures": f.factures.all()[:15], "pieces": f.pieces.all()[:15], "art_form": ArticleFournisseurForm()})


@requires("fournisseur_gerer")
def fournisseur_form(request, pk=None):
    f = get_object_or_404(Fournisseur, pk=pk) if pk else None
    form = FournisseurForm(request.POST or None, instance=f)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        journaliser(request, "fournisseur modifié" if f else "fournisseur créé", obj)
        messages.success(request, "Fournisseur enregistré.")
        return redirect("fournisseur_detail", pk=obj.pk)
    return render(request, "maintenance/form.html", {
        "form": form, "titre": "Modifier le fournisseur" if f else "Nouveau fournisseur", "retour": "fournisseur_list"})


@requires("fournisseur_gerer")
@require_POST
def fournisseur_delete(request, pk):
    f = get_object_or_404(Fournisseur, pk=pk)
    if f.commandes.exists() or f.factures.exists():
        messages.error(request, "Ce fournisseur a un historique d'achats : désactivez-le plutôt.")
        return redirect("fournisseur_detail", pk=pk)
    journaliser(request, "fournisseur supprimé", f)
    f.delete()
    messages.success(request, "Fournisseur supprimé.")
    return redirect("fournisseur_list")


@requires("fournisseur_gerer")
@require_POST
def article_add(request, pk):
    f = get_object_or_404(Fournisseur, pk=pk)
    form = ArticleFournisseurForm(request.POST)
    if form.is_valid():
        a = form.save(commit=False)
        a.fournisseur = f
        a.save()
        messages.success(request, "Produit ajouté au catalogue.")
    else:
        messages.error(request, "Produit invalide.")
    return redirect("fournisseur_detail", pk=pk)


@requires("fournisseur_gerer")
@require_POST
def article_delete(request, pk):
    a = get_object_or_404(ArticleFournisseur, pk=pk)
    f = a.fournisseur_id
    a.delete()
    return redirect("fournisseur_detail", pk=f)


# ---------- Demandes d'achat ----------
@requires("consulter")
def da_list(request):
    qs = DemandeAchat.objects.select_related("demandeur", "departement")
    if request.GET.get("statut"):
        qs = qs.filter(statut=request.GET["statut"])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/da_list.html", {"page": page, "base_qs": base_qs, "statuts": DemandeAchat.STATUTS,
                                                         "statut": request.GET.get("statut", "")})


@requires("achat_demander")
def da_new(request):
    form = DemandeAchatForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.save(commit=False)
        d.demandeur = request.user
        d.save()
        messages.success(request, f"Demande {d.numero} créée : ajoutez les articles.")
        return redirect("da_detail", pk=d.pk)
    return render(request, "maintenance/form.html", {"form": form, "titre": "Nouvelle demande d'achat",
                                                      "retour": "da_list"})


@requires("consulter")
def da_detail(request, pk):
    d = get_object_or_404(DemandeAchat.objects.select_related("demandeur", "valide_par", "departement"), pk=pk)
    p = perms_user(request.user, request)
    createur = d.demandeur_id == request.user.pk
    return render(request, "maintenance/da_detail.html", {
        "d": d, "lignes": d.lignes.select_related("piece"), "ligne_form": LigneDAForm(),
        "modifiable": d.statut == "brouillon" and (createur or "achat_gerer" in p),
        "peut_soumettre": d.statut == "brouillon" and (createur or "achat_gerer" in p) and d.lignes.exists(),
        "peut_valider": d.statut == "soumise" and _peut_valider(request.user, d.demandeur, request),
        "peut_commander": d.statut == "validee" and "achat_gerer" in p, "commandes": d.commandes.all()})


@requires("achat_demander")
@require_POST
def da_ligne_add(request, pk):
    d = get_object_or_404(DemandeAchat, pk=pk, statut="brouillon")
    form = LigneDAForm(request.POST)
    if form.is_valid():
        l = form.save(commit=False)
        l.demande = d
        l.designation = form.cleaned_data["designation"]
        if l.piece and not l.prix_estime:
            l.prix_estime = l.piece.prix_unitaire
        l.save()
    else:
        messages.error(request, "Ligne invalide : " + " ".join(sum(form.errors.values(), [])))
    return redirect("da_detail", pk=pk)


@requires("achat_demander")
@require_POST
def da_ligne_delete(request, pk):
    l = get_object_or_404(LigneDemandeAchat, pk=pk, demande__statut="brouillon")
    d = l.demande_id
    l.delete()
    return redirect("da_detail", pk=d)


@requires("consulter")
@require_POST
def da_action(request, pk, action):
    d = get_object_or_404(DemandeAchat, pk=pk)
    p = perms_user(request.user, request)
    if action == "soumettre":
        if d.statut != "brouillon" or not d.lignes.exists() or not (d.demandeur_id == request.user.pk or "achat_gerer" in p):
            raise PermissionDenied
        d.statut = "soumise"
        d.save()
        notifier_permission("achat_valider", "validation", f"Demande d'achat à valider : {d.numero}",
                            f"{d.lignes.count()} article(s) – urgence {d.get_urgence_display().lower()}",
                            d.get_absolute_url(), exclure=request.user)
    elif action in ("valider", "rejeter"):
        if d.statut != "soumise" or not _peut_valider(request.user, d.demandeur, request):
            raise PermissionDenied
        if action == "rejeter":
            motif = request.POST.get("texte", "").strip()
            if not motif:
                messages.error(request, "Indiquez le motif du rejet.")
                return redirect("da_detail", pk=pk)
            d.motif_rejet = motif
        d.statut = "validee" if action == "valider" else "rejetee"
        d.valide_par, d.valide_le = request.user, timezone.now()
        d.save()
        if d.demandeur:
            notifier([d.demandeur], "validation", f"Demande d'achat {d.numero} {'validée' if action == 'valider' else 'rejetée'}",
                     d.motif_rejet, d.get_absolute_url(), exclure=request.user)
        if action == "valider":
            notifier_permission("achat_gerer", "validation", f"Demande d'achat validée à commander : {d.numero}", "",
                                d.get_absolute_url(), exclure=request.user)
    else:
        raise PermissionDenied
    journaliser(request, f"demande d'achat {action}", d)
    messages.success(request, f"{d.numero} : « {d.get_statut_display()} ».")
    return redirect("da_detail", pk=pk)


# ---------- Bons de commande ----------
@requires("consulter")
def bc_list(request):
    qs = BonCommande.objects.select_related("fournisseur")
    g = request.GET
    if g.get("statut"):
        qs = qs.filter(statut=g["statut"])
    if g.get("fournisseur"):
        qs = qs.filter(fournisseur=g["fournisseur"])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/bc_list.html", {
        "page": page, "base_qs": base_qs, "g": g, "statuts": BonCommande.STATUTS,
        "fournisseurs": Fournisseur.objects.all()})


@requires("achat_gerer")
def bc_new(request):
    da = DemandeAchat.objects.filter(pk=request.GET.get("da"), statut__in=["validee", "commandee"]).first()
    initial = {"demande": da, "devise": da.devise} if da else {}
    form = BonCommandeForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            bc = form.save(commit=False)
            bc.cree_par = request.user
            bc.save()
            if bc.demande:
                for l in bc.demande.lignes.all():
                    LigneBonCommande.objects.create(bon=bc, piece=l.piece, designation=l.designation,
                                                    quantite=l.quantite, prix_unitaire=l.prix_estime)
                bc.demande.statut = "commandee"
                bc.demande.save()
        journaliser(request, "bon de commande créé", bc)
        messages.success(request, f"Bon de commande {bc.numero} créé.")
        return redirect("bc_detail", pk=bc.pk)
    return render(request, "maintenance/form.html", {"form": form, "titre": "Nouveau bon de commande",
                                                      "retour": "bc_list"})


@requires("consulter")
def bc_detail(request, pk):
    bc = get_object_or_404(BonCommande.objects.select_related("fournisseur", "demande", "valide_par"), pk=pk)
    p = perms_user(request.user, request)
    gerer = "achat_gerer" in p
    return render(request, "maintenance/bc_detail.html", {
        "bc": bc, "lignes": bc.lignes.select_related("piece"), "receptions": bc.receptions.prefetch_related("lignes"),
        "factures": bc.factures.all(), "ligne_form": LigneBCForm(), "gerer": gerer,
        "modifiable": gerer and bc.statut == "brouillon",
        "peut_soumettre": gerer and bc.statut == "brouillon" and bc.lignes.exists(),
        "peut_valider": bc.statut == "a_valider" and _peut_valider(request.user, bc.cree_par, request),
        "peut_envoyer": gerer and bc.statut == "valide",
        "peut_recevoir": gerer and bc.statut in ("envoye", "partiel", "valide"),
        "peut_annuler": gerer and bc.statut in ("brouillon", "a_valider", "valide", "envoye"),
        "pjs": bc.pieces_jointes.all(), "pj_form": PieceJointeForm(), "pj_kind": "bon_commande", "pj_obj": bc})


@requires("achat_gerer")
@require_POST
def bc_ligne_add(request, pk):
    bc = get_object_or_404(BonCommande, pk=pk, statut="brouillon")
    form = LigneBCForm(request.POST)
    if form.is_valid():
        l = form.save(commit=False)
        l.bon = bc
        l.designation = form.cleaned_data["designation"]
        l.save()
    else:
        messages.error(request, "Ligne invalide : " + " ".join(sum(form.errors.values(), [])))
    return redirect("bc_detail", pk=pk)


@requires("achat_gerer")
@require_POST
def bc_ligne_delete(request, pk):
    l = get_object_or_404(LigneBonCommande, pk=pk, bon__statut="brouillon")
    bc = l.bon_id
    l.delete()
    return redirect("bc_detail", pk=bc)


@requires("consulter")
@require_POST
def bc_action(request, pk, action):
    bc = get_object_or_404(BonCommande, pk=pk)
    p = perms_user(request.user, request)
    if action == "soumettre" and bc.statut == "brouillon" and "achat_gerer" in p and bc.lignes.exists():
        bc.statut = "a_valider"
        notifier_permission("achat_valider", "validation", f"Bon de commande à valider : {bc.numero}",
                            f"{bc.fournisseur} – {bc.total:.2f} {bc.devise}", bc.get_absolute_url(), exclure=request.user)
    elif action == "valider" and bc.statut == "a_valider" and _peut_valider(request.user, bc.cree_par, request):
        bc.statut, bc.valide_par, bc.valide_le = "valide", request.user, timezone.now()
    elif action == "envoyer" and bc.statut == "valide" and "achat_gerer" in p:
        bc.statut = "envoye"
    elif action == "annuler" and bc.statut in ("brouillon", "a_valider", "valide", "envoye") and "achat_gerer" in p:
        bc.statut = "annule"
    else:
        raise PermissionDenied
    bc.save()
    journaliser(request, f"bon de commande : {action}", bc)
    messages.success(request, f"{bc.numero} : « {bc.get_statut_display()} ».")
    return redirect("bc_detail", pk=pk)


@requires("achat_gerer")
@require_POST
def bc_reception(request, pk):
    """Réception (totale ou partielle) : crée les entrées en stock des pièces du catalogue."""
    bc = get_object_or_404(BonCommande, pk=pk, statut__in=["valide", "envoye", "partiel"])
    quantites = {}
    for l in bc.lignes.all():
        brut = request.POST.get(f"qte_{l.pk}", "").strip()
        if brut:
            try:
                q = int(brut)
            except ValueError:
                messages.error(request, "Quantité invalide.")
                return redirect("bc_detail", pk=pk)
            if q < 0 or q > l.reste:
                messages.error(request, f"« {l.designation} » : quantité reçue invalide (reste à recevoir : {l.reste}).")
                return redirect("bc_detail", pk=pk)
            if q:
                quantites[l] = q
    if not quantites:
        messages.error(request, "Saisissez au moins une quantité reçue.")
        return redirect("bc_detail", pk=pk)
    with transaction.atomic():
        rec = Reception.objects.create(bon=bc, recu_par=request.user, notes=request.POST.get("notes", "")[:255])
        for l, q in quantites.items():
            LigneReception.objects.create(reception=rec, ligne_bon=l, quantite=q)
            l.quantite_recue += q
            l.save(update_fields=["quantite_recue"])
            if l.piece:
                enregistrer_mouvement(l.piece, "entree", q, request.user, reception=rec, reference=bc.numero,
                                      motif=f"Réception {rec.numero}")
        bc.statut = "recu" if all(x.reste == 0 for x in bc.lignes.all()) else "partiel"
        bc.save()
    journaliser(request, "réception enregistrée", bc, rec.numero)
    messages.success(request, f"Réception {rec.numero} enregistrée : {bc.get_statut_display().lower()}.")
    return redirect("bc_detail", pk=pk)


# ---------- Factures ----------
@requires("consulter")
def facture_list(request):
    qs = FactureFournisseur.objects.select_related("fournisseur", "bon")
    if request.GET.get("statut"):
        qs = qs.filter(statut=request.GET["statut"])
    page, base_qs = paginer(request, qs)
    return render(request, "maintenance/facture_list.html", {"page": page, "base_qs": base_qs, "today": timezone.localdate(),
                                                              "statut": request.GET.get("statut", "")})


@requires("achat_gerer")
def facture_new(request):
    initial = {}
    bc = BonCommande.objects.filter(pk=request.GET.get("bc")).first()
    if bc:
        initial = {"bon": bc, "fournisseur": bc.fournisseur, "devise": bc.devise, "montant": bc.total}
    form = FactureForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        f = form.save(commit=False)
        f.cree_par = request.user
        f.save()
        journaliser(request, "facture enregistrée", f)
        messages.success(request, "Facture enregistrée.")
        return redirect("facture_list")
    return render(request, "maintenance/form.html", {"form": form, "titre": "Nouvelle facture fournisseur",
                                                      "retour": "facture_list"})


@requires("achat_gerer")
@require_POST
def facture_payer(request, pk):
    f = get_object_or_404(FactureFournisseur, pk=pk, statut="a_payer")
    f.statut, f.date_paiement = "payee", timezone.localdate()
    f.save()
    journaliser(request, "facture payée", f)
    messages.success(request, "Facture marquée comme payée.")
    return redirect("facture_list")
