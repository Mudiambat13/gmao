"""Magasin : tous les mouvements passent par `enregistrer_mouvement` (atomique, traçable, sans stock négatif
non autorisé)."""
from django.db import transaction

from ..models import MouvementStock, Piece
from .notifications import notifier_permission


class StockInsuffisant(Exception):
    pass


class MouvementInvalide(Exception):
    pass


@transaction.atomic
def enregistrer_mouvement(piece, type_mouvement, quantite, utilisateur=None, ordre=None, reception=None,
                          reference="", motif="", emplacement_dest="", autoriser_depassement=False):
    """Applique un mouvement et renvoie l'objet MouvementStock.

    - entree : +quantité
    - sortie : -quantité ; refusée si elle dépasse le stock, sauf `autoriser_depassement` (permission dédiée)
    - inventaire : le stock devient la quantité comptée
    - transfert : change l'emplacement de la pièce (stock inchangé)
    """
    p = Piece.objects.select_for_update().get(pk=piece.pk)
    q = int(quantite)
    avant = p.quantite
    depasse = False
    if type_mouvement == "entree":
        if q <= 0:
            raise MouvementInvalide("La quantité d'une entrée doit être positive.")
        delta = q
    elif type_mouvement == "sortie":
        if q <= 0:
            raise MouvementInvalide("La quantité d'une sortie doit être positive.")
        if q > avant:
            if not autoriser_depassement:
                raise StockInsuffisant(f"Stock insuffisant pour « {p.nom} » (disponible : {avant}, demandé : {q}).")
            depasse = True
        delta = -q
    elif type_mouvement == "inventaire":
        if q < 0:
            raise MouvementInvalide("La quantité comptée ne peut pas être négative.")
        delta = q - avant
    elif type_mouvement == "transfert":
        if not emplacement_dest:
            raise MouvementInvalide("Indiquez l'emplacement de destination.")
        delta = 0
    else:
        raise MouvementInvalide("Type de mouvement inconnu.")

    source = p.emplacement
    p.quantite = avant + delta
    if type_mouvement == "transfert":
        p.emplacement = emplacement_dest
    p.save(update_fields=["quantite", "emplacement"])
    mv = MouvementStock.objects.create(
        piece=p, type_mouvement=type_mouvement, quantite=q, delta=delta, stock_avant=avant, stock_apres=p.quantite,
        ordre=ordre, reception=reception, reference=reference, motif=motif, emplacement_source=source,
        emplacement_dest=emplacement_dest, utilisateur=utilisateur, depassement_autorise=depasse)
    if delta < 0 and avant > p.seuil_alerte >= p.quantite:
        notifier_permission(["stock_mouvement", "piece_gerer"], "stock", f"Stock faible : {p.nom}",
                            f"Il reste {p.quantite} {p.get_unite_display().lower()} (minimum {p.seuil_alerte}).",
                            p.get_absolute_url())
    return mv
