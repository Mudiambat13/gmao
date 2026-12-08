"""Parc : départements, fournisseurs, catégories, sites, actifs, relevés, plans préventifs."""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import models
from django.urls import reverse
from django.utils import timezone

DEVISES = [("USD", "USD ($)"), ("CDF", "CDF (FC)")]


class Departement(models.Model):
    nom = models.CharField("Nom", max_length=100, unique=True)
    code = models.CharField("Code", max_length=20, blank=True)
    description = models.CharField("Description", max_length=255, blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "département"

    def __str__(self):
        return self.nom


class Fournisseur(models.Model):
    nom = models.CharField("Nom", max_length=150, unique=True)
    contact = models.CharField("Personne à contacter", max_length=120, blank=True)
    telephone = models.CharField("Téléphone", max_length=40, blank=True)
    email = models.EmailField("E-mail", blank=True)
    adresse = models.CharField("Adresse", max_length=255, blank=True)
    notes = models.TextField("Notes", blank=True)
    actif = models.BooleanField("Fournisseur actif", default=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "fournisseur"

    def __str__(self):
        return self.nom

    def get_absolute_url(self):
        return reverse("fournisseur_detail", args=[self.pk])


class Categorie(models.Model):
    nom = models.CharField("Nom", max_length=100, unique=True)
    description = models.CharField("Description", max_length=255, blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "catégorie d'équipement"

    def __str__(self):
        return self.nom


class Site(models.Model):
    nom = models.CharField("Nom", max_length=100, unique=True)
    adresse = models.CharField("Adresse", max_length=255, blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "localisation"

    def __str__(self):
        return self.nom


class Actif(models.Model):
    TYPE_CHOICES = [
        ("vehicule", "Véhicule"),
        ("engin", "Engin"),
        ("equipement", "Équipement"),
        ("autre", "Autre"),
    ]
    STATUT_CHOICES = [
        ("actif", "Opérationnel"),
        ("maintenance", "En maintenance"),
        ("panne", "En panne"),
        ("hors_service", "Hors service"),
        ("reforme", "Réformé"),
    ]
    COMPTEUR_CHOICES = [
        ("km", "Kilomètres"),
        ("h", "Heures de fonctionnement"),
        ("cycles", "Cycles d'utilisation"),
        ("aucun", "Aucun"),
    ]
    CRITICITE_CHOICES = [
        ("faible", "Faible"),
        ("moyenne", "Moyenne"),
        ("haute", "Haute"),
        ("critique", "Critique"),
    ]

    uid = models.UUIDField("Identifiant unique", null=True, blank=True, unique=True, editable=False)
    code = models.CharField("Code interne", max_length=30, unique=True)
    nom = models.CharField("Désignation", max_length=150)
    description = models.TextField("Description", blank=True)
    type_actif = models.CharField("Type", max_length=20, choices=TYPE_CHOICES, default="equipement")
    categorie = models.ForeignKey(Categorie, verbose_name="Catégorie", null=True, blank=True,
                                  on_delete=models.SET_NULL)
    site = models.ForeignKey(Site, verbose_name="Localisation", null=True, blank=True, on_delete=models.SET_NULL)
    departement = models.ForeignKey(Departement, verbose_name="Département", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="actifs")
    fournisseur = models.ForeignKey(Fournisseur, verbose_name="Fournisseur", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="actifs")
    marque = models.CharField("Marque", max_length=80, blank=True)
    modele = models.CharField("Modèle", max_length=80, blank=True)
    numero_serie = models.CharField("N° de série / châssis", max_length=80, blank=True)
    immatriculation = models.CharField("Immatriculation", max_length=30, blank=True)
    annee = models.PositiveIntegerField("Année", null=True, blank=True)
    date_acquisition = models.DateField("Date d'acquisition", null=True, blank=True)
    date_mise_service = models.DateField("Date de mise en service", null=True, blank=True)
    cout_acquisition = models.DecimalField("Coût d'acquisition", max_digits=12, decimal_places=2,
                                           null=True, blank=True)
    garantie_fin = models.DateField("Fin de garantie", null=True, blank=True)
    garantie_notes = models.CharField("Conditions de garantie", max_length=255, blank=True)
    criticite = models.CharField("Niveau de criticité", max_length=10, choices=CRITICITE_CHOICES,
                                 default="moyenne")
    statut = models.CharField("État actuel", max_length=20, choices=STATUT_CHOICES, default="actif")
    type_compteur = models.CharField("Type de compteur", max_length=10, choices=COMPTEUR_CHOICES, default="km")
    compteur = models.DecimalField("Compteur actuel", max_digits=10, decimal_places=1, default=0)
    responsable = models.CharField("Responsable / conducteur", max_length=100, blank=True)
    notes = models.TextField("Notes", blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "équipement"

    def __str__(self):
        return f"{self.code} - {self.nom}"

    def save(self, *args, **kwargs):
        if not self.uid:
            self.uid = uuid.uuid4()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("actif_detail", args=[self.pk])

    @property
    def unite(self):
        return {"km": "km", "h": "h", "cycles": "cycles"}.get(self.type_compteur, "")

    @property
    def sous_garantie(self):
        return bool(self.garantie_fin and self.garantie_fin >= timezone.localdate())

    @property
    def cout_maintenance_total(self):
        """Coût cumulé des interventions terminées/validées, en USD."""
        from ..services.devises import en_usd
        return sum((en_usd(o.cout_total, o.devise)
                    for o in self.ordres.filter(statut__in=["termine", "valide"])), Decimal(0))


class ReleveCompteur(models.Model):
    actif = models.ForeignKey(Actif, on_delete=models.CASCADE, related_name="releves")
    date = models.DateField("Date", default=timezone.localdate)
    valeur = models.DecimalField("Valeur", max_digits=10, decimal_places=1)
    note = models.CharField("Note", max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        derniere = self.actif.releves.order_by("-date", "-id").first()
        if derniere and derniere.pk == self.pk and self.valeur >= self.actif.compteur:
            self.actif.compteur = self.valeur
            self.actif.save(update_fields=["compteur"])


class PlanMaintenance(models.Model):
    """Maintenance préventive récurrente, par calendrier et/ou par compteur (km, heures, cycles)."""
    FREQUENCES = [
        ("quotidienne", "Quotidienne"),
        ("hebdomadaire", "Hebdomadaire"),
        ("mensuelle", "Mensuelle"),
        ("trimestrielle", "Trimestrielle"),
        ("annuelle", "Annuelle"),
        ("compteur", "Selon le compteur (km / heures / cycles)"),
        ("personnalisee", "Personnalisée (nombre de jours)"),
    ]
    JOURS = {"quotidienne": 1, "hebdomadaire": 7, "mensuelle": 30, "trimestrielle": 90, "annuelle": 365}

    actif = models.ForeignKey(Actif, on_delete=models.CASCADE, related_name="plans")
    nom = models.CharField("Tâche", max_length=150)
    description = models.TextField("Description", blank=True)
    frequence = models.CharField("Fréquence", max_length=15, choices=FREQUENCES, default="personnalisee")
    intervalle_jours = models.PositiveIntegerField("Tous les (jours)", null=True, blank=True)
    intervalle_compteur = models.PositiveIntegerField("Tous les (km / h / cycles)", null=True, blank=True)
    rappel_jours = models.PositiveIntegerField("Alerte avant échéance (jours)", default=14)
    derniere_date = models.DateField("Dernière réalisation", null=True, blank=True)
    dernier_compteur = models.DecimalField("Compteur à la dernière réalisation", max_digits=10,
                                           decimal_places=1, null=True, blank=True)
    actif_plan = models.BooleanField("Plan actif", default=True)

    class Meta:
        ordering = ["actif__code", "nom"]
        verbose_name = "plan de maintenance"

    def __str__(self):
        return f"{self.nom} ({self.actif.code})"

    def get_absolute_url(self):
        return reverse("plan_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        if self.frequence in self.JOURS:
            self.intervalle_jours = self.JOURS[self.frequence]
        super().save(*args, **kwargs)

    @property
    def prochaine_date(self):
        if self.intervalle_jours:
            base = self.derniere_date or self.actif.date_mise_service or self.actif.date_acquisition \
                or timezone.localdate()
            return base + timedelta(days=self.intervalle_jours)
        return None

    @property
    def prochain_compteur(self):
        if self.intervalle_compteur:
            base = self.dernier_compteur if self.dernier_compteur is not None else 0
            return base + self.intervalle_compteur
        return None

    @property
    def etat(self):
        """'retard', 'bientot' ou 'ok'."""
        etats = []
        today = timezone.localdate()
        pd = self.prochaine_date
        if pd:
            if pd < today:
                etats.append("retard")
            elif pd <= today + timedelta(days=self.rappel_jours):
                etats.append("bientot")
        pc = self.prochain_compteur
        if pc is not None and self.actif.type_compteur != "aucun":
            reste = pc - self.actif.compteur
            if reste <= 0:
                etats.append("retard")
            elif reste <= self.intervalle_compteur * 0.1:
                etats.append("bientot")
        if "retard" in etats:
            return "retard"
        if "bientot" in etats:
            return "bientot"
        return "ok"

    @property
    def reste_compteur(self):
        pc = self.prochain_compteur
        if pc is None:
            return None
        return pc - self.actif.compteur
