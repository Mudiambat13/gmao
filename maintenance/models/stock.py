"""Magasin : catégories de pièces, pièces de rechange, mouvements de stock."""
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .core import DEVISES, Fournisseur


class CategoriePiece(models.Model):
    nom = models.CharField("Nom", max_length=100, unique=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "catégorie de pièce"

    def __str__(self):
        return self.nom


class Piece(models.Model):
    UNITES = [("pce", "Pièce"), ("jeu", "Jeu"), ("kit", "Kit"), ("l", "Litre"), ("kg", "Kilogramme"),
              ("m", "Mètre"), ("boite", "Boîte"), ("fut", "Fût / bidon")]

    reference = models.CharField("Référence", max_length=50, unique=True)
    nom = models.CharField("Désignation", max_length=150)
    categorie = models.ForeignKey(CategoriePiece, verbose_name="Catégorie", null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="pieces")
    unite = models.CharField("Unité de mesure", max_length=10, choices=UNITES, default="pce")
    fournisseur = models.ForeignKey(Fournisseur, verbose_name="Fournisseur habituel", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="pieces")
    quantite = models.IntegerField("Quantité en stock", default=0)
    seuil_alerte = models.IntegerField("Stock minimum", default=2)
    stock_max = models.IntegerField("Stock maximum", default=0, help_text="0 = non défini")
    prix_unitaire = models.DecimalField("Prix unitaire", max_digits=10, decimal_places=2, default=0)
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    emplacement = models.CharField("Emplacement", max_length=100, blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "pièce"

    def __str__(self):
        return f"{self.reference} - {self.nom}"

    def get_absolute_url(self):
        return reverse("piece_detail", args=[self.pk])

    @property
    def stock_bas(self):
        return self.quantite <= self.seuil_alerte

    @property
    def sur_stock(self):
        return bool(self.stock_max and self.quantite > self.stock_max)


class MouvementStock(models.Model):
    TYPES = [("entree", "Entrée"), ("sortie", "Sortie"), ("transfert", "Transfert"), ("inventaire", "Inventaire")]

    piece = models.ForeignKey(Piece, on_delete=models.PROTECT, related_name="mouvements")
    type_mouvement = models.CharField("Type", max_length=12, choices=TYPES)
    quantite = models.PositiveIntegerField("Quantité saisie", default=0)
    delta = models.IntegerField("Variation du stock", default=0)
    stock_avant = models.IntegerField(default=0)
    stock_apres = models.IntegerField(default=0)
    ordre = models.ForeignKey("maintenance.OrdreTravail", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="mouvements", verbose_name="Ordre de travail")
    reception = models.ForeignKey("maintenance.Reception", null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="mouvements")
    reference = models.CharField("Référence / document", max_length=100, blank=True)
    motif = models.CharField("Motif", max_length=200, blank=True)
    emplacement_source = models.CharField(max_length=100, blank=True)
    emplacement_dest = models.CharField("Emplacement de destination", max_length=100, blank=True)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateTimeField(default=timezone.now, db_index=True)
    depassement_autorise = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "mouvement de stock"

    def __str__(self):
        return f"{self.get_type_mouvement_display()} {self.piece.reference} ({self.delta:+d})"
