"""Achats : catalogue fournisseur, demandes d'achat, bons de commande, réceptions, factures."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .core import DEVISES, Departement, Fournisseur
from .ordres import prochain_numero


class ArticleFournisseur(models.Model):
    """Catalogue des produits proposés par un fournisseur."""
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.CASCADE, related_name="catalogue")
    piece = models.ForeignKey("maintenance.Piece", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="offres", verbose_name="Pièce du magasin")
    designation = models.CharField("Désignation", max_length=150)
    reference_fournisseur = models.CharField("Référence fournisseur", max_length=60, blank=True)
    prix = models.DecimalField("Prix", max_digits=10, decimal_places=2, default=0)
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    delai_jours = models.PositiveIntegerField("Délai de livraison (jours)", null=True, blank=True)

    class Meta:
        ordering = ["designation"]
        verbose_name = "article fournisseur"

    def __str__(self):
        return self.designation


class DemandeAchat(models.Model):
    STATUTS = [("brouillon", "Brouillon"), ("soumise", "Soumise"), ("validee", "Validée"),
               ("rejetee", "Rejetée"), ("commandee", "Commandée")]
    URGENCES = [("normale", "Normale"), ("urgente", "Urgente")]

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    demandeur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="demandes_achat")
    departement = models.ForeignKey(Departement, null=True, blank=True, on_delete=models.SET_NULL,
                                    verbose_name="Département")
    statut = models.CharField("Statut", max_length=10, choices=STATUTS, default="brouillon")
    urgence = models.CharField("Urgence", max_length=10, choices=URGENCES, default="normale")
    justification = models.TextField("Justification", blank=True)
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    date_demande = models.DateField("Date", default=timezone.localdate)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="da_validees")
    valide_le = models.DateTimeField(null=True, blank=True)
    motif_rejet = models.CharField("Motif du rejet", max_length=255, blank=True)

    class Meta:
        ordering = ["-date_demande", "-id"]
        verbose_name = "demande d'achat"
        verbose_name_plural = "demandes d'achat"

    def __str__(self):
        return self.numero

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(DemandeAchat, "DA")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("da_detail", args=[self.pk])

    @property
    def total_estime(self):
        return sum((l.total for l in self.lignes.all()), Decimal(0))


class LigneDemandeAchat(models.Model):
    demande = models.ForeignKey(DemandeAchat, on_delete=models.CASCADE, related_name="lignes")
    piece = models.ForeignKey("maintenance.Piece", null=True, blank=True, on_delete=models.SET_NULL)
    designation = models.CharField("Désignation", max_length=150)
    quantite = models.PositiveIntegerField("Quantité", default=1)
    prix_estime = models.DecimalField("Prix estimé", max_digits=10, decimal_places=2, default=0)

    @property
    def total(self):
        return self.quantite * self.prix_estime


class BonCommande(models.Model):
    STATUTS = [("brouillon", "Brouillon"), ("a_valider", "À valider"), ("valide", "Validé"),
               ("envoye", "Envoyé au fournisseur"), ("partiel", "Reçu partiellement"),
               ("recu", "Reçu"), ("annule", "Annulé")]

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, related_name="commandes")
    demande = models.ForeignKey(DemandeAchat, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="commandes", verbose_name="Demande d'achat")
    statut = models.CharField("Statut", max_length=10, choices=STATUTS, default="brouillon")
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    date_commande = models.DateField("Date de commande", default=timezone.localdate)
    livraison_prevue = models.DateField("Livraison prévue", null=True, blank=True)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="bc_valides")
    valide_le = models.DateTimeField(null=True, blank=True)
    notes = models.TextField("Notes", blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="bc_crees")

    class Meta:
        ordering = ["-date_commande", "-id"]
        verbose_name = "bon de commande"
        verbose_name_plural = "bons de commande"

    def __str__(self):
        return self.numero

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(BonCommande, "BC")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("bc_detail", args=[self.pk])

    @property
    def total(self):
        return sum((l.total for l in self.lignes.all()), Decimal(0))


class LigneBonCommande(models.Model):
    bon = models.ForeignKey(BonCommande, on_delete=models.CASCADE, related_name="lignes")
    piece = models.ForeignKey("maintenance.Piece", null=True, blank=True, on_delete=models.SET_NULL)
    designation = models.CharField("Désignation", max_length=150)
    quantite = models.PositiveIntegerField("Quantité", default=1)
    prix_unitaire = models.DecimalField("Prix unitaire", max_digits=10, decimal_places=2, default=0)
    quantite_recue = models.PositiveIntegerField(default=0)

    @property
    def total(self):
        return self.quantite * self.prix_unitaire

    @property
    def reste(self):
        return max(0, self.quantite - self.quantite_recue)


class Reception(models.Model):
    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    bon = models.ForeignKey(BonCommande, on_delete=models.PROTECT, related_name="receptions")
    date = models.DateField("Date de réception", default=timezone.localdate)
    recu_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    notes = models.CharField("Notes / bon de livraison", max_length=255, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "réception"

    def __str__(self):
        return self.numero

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(Reception, "REC")
        super().save(*args, **kwargs)


class LigneReception(models.Model):
    reception = models.ForeignKey(Reception, on_delete=models.CASCADE, related_name="lignes")
    ligne_bon = models.ForeignKey(LigneBonCommande, on_delete=models.PROTECT, related_name="receptions")
    quantite = models.PositiveIntegerField("Quantité reçue")


class FactureFournisseur(models.Model):
    STATUTS = [("a_payer", "À payer"), ("payee", "Payée")]

    bon = models.ForeignKey(BonCommande, null=True, blank=True, on_delete=models.SET_NULL,
                            related_name="factures", verbose_name="Bon de commande")
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, related_name="factures")
    numero_facture = models.CharField("N° de facture", max_length=60)
    date_facture = models.DateField("Date de facture", default=timezone.localdate)
    echeance = models.DateField("Échéance", null=True, blank=True)
    montant = models.DecimalField("Montant", max_digits=14, decimal_places=2)
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    statut = models.CharField("Statut", max_length=8, choices=STATUTS, default="a_payer")
    date_paiement = models.DateField("Date de paiement", null=True, blank=True)
    notes = models.CharField("Notes", max_length=200, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date_facture", "-id"]
        verbose_name = "facture fournisseur"
        verbose_name_plural = "factures fournisseurs"

    def __str__(self):
        return f"{self.numero_facture} ({self.fournisseur})"
