"""Demandes d'intervention, ordres de travail, tâches, historique, pièces consommées."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .core import DEVISES

PRIORITE_CHOICES = [("basse", "Basse"), ("normale", "Normale"), ("haute", "Haute"), ("urgente", "Urgente")]


def prochain_numero(model, prefix):
    """Numéro séquentiel annuel : PREFIX-2026-0001."""
    annee = timezone.localdate().year
    n = model.objects.filter(numero__startswith=f"{prefix}-{annee}-").count() + 1
    numero = f"{prefix}-{annee}-{n:04d}"
    while model.objects.filter(numero=numero).exists():
        n += 1
        numero = f"{prefix}-{annee}-{n:04d}"
    return numero


class TransitionInvalide(Exception):
    pass


class DemandeIntervention(models.Model):
    TYPES = [("panne", "Panne"), ("anomalie", "Anomalie"), ("entretien", "Besoin d'entretien"),
             ("securite", "Problème de sécurité")]
    STATUTS = [("creee", "Créée"), ("soumise", "Soumise"), ("analysee", "Analysée"),
               ("approuvee", "Approuvée"), ("rejetee", "Rejetée"), ("convertie", "Ordre de travail créé")]
    TRANSITIONS = {
        "creee": ["soumise"],
        "soumise": ["analysee", "rejetee"],
        "analysee": ["approuvee", "rejetee"],
        "approuvee": ["convertie", "rejetee"],
        "rejetee": [], "convertie": [],
    }

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    actif = models.ForeignKey("maintenance.Actif", verbose_name="Équipement concerné",
                              on_delete=models.PROTECT, related_name="demandes")
    type_demande = models.CharField("Nature", max_length=10, choices=TYPES, default="panne")
    description = models.TextField("Description du problème")
    priorite = models.CharField("Priorité", max_length=10, choices=PRIORITE_CHOICES, default="normale")
    statut = models.CharField("Statut", max_length=10, choices=STATUTS, default="creee")
    demandeur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="demandes", verbose_name="Demandeur")
    date_demande = models.DateTimeField("Date et heure", default=timezone.now)
    analyse = models.TextField("Analyse", blank=True)
    analyse_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="demandes_analysees")
    decide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="demandes_decidees")
    decide_le = models.DateTimeField(null=True, blank=True)
    motif_rejet = models.CharField("Motif du rejet", max_length=255, blank=True)
    ordre = models.OneToOneField("maintenance.OrdreTravail", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="demande", verbose_name="Ordre de travail")

    class Meta:
        ordering = ["-date_demande", "-id"]
        verbose_name = "demande d'intervention"
        verbose_name_plural = "demandes d'intervention"

    def __str__(self):
        return f"{self.numero} - {self.actif.code}"

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(DemandeIntervention, "DI")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("demande_detail", args=[self.pk])


class OrdreTravail(models.Model):
    TYPE_CHOICES = [("preventif", "Préventif"), ("correctif", "Correctif"), ("inspection", "Inspection")]
    PRIORITE_CHOICES = PRIORITE_CHOICES
    STATUT_CHOICES = [
        ("en_attente", "En attente"), ("approuve", "Approuvé"), ("planifie", "Planifié"),
        ("affecte", "Affecté"), ("en_cours", "En cours"), ("suspendu", "Suspendu"),
        ("termine", "Terminé"), ("valide", "Validé"), ("annule", "Annulé"),
    ]
    OUVERTS = ["en_attente", "approuve", "planifie", "affecte", "en_cours", "suspendu"]
    TERMINES = ["termine", "valide"]
    TRANSITIONS = {
        "en_attente": ["approuve", "planifie", "affecte", "en_cours", "annule"],
        "approuve": ["planifie", "affecte", "en_cours", "annule"],
        "planifie": ["affecte", "en_cours", "suspendu", "annule"],
        "affecte": ["planifie", "en_cours", "suspendu", "annule"],
        "en_cours": ["suspendu", "termine", "annule"],
        "suspendu": ["en_cours", "annule"],
        "termine": ["valide", "en_cours"],
        "valide": [],
        "annule": [],
    }
    CAUSES = [
        ("usure", "Usure normale"), ("mauvais_usage", "Mauvaise utilisation"),
        ("defaut_entretien", "Défaut d'entretien"), ("electrique", "Défaut électrique"),
        ("hydraulique", "Défaut hydraulique"), ("mecanique", "Défaut mécanique"),
        ("piece", "Défaut de pièce / qualité"), ("externe", "Facteur externe (poussière, eau, choc)"),
        ("inconnue", "Cause inconnue"),
    ]

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    actif = models.ForeignKey("maintenance.Actif", verbose_name="Équipement", on_delete=models.PROTECT,
                              related_name="ordres")
    plan = models.ForeignKey("maintenance.PlanMaintenance", verbose_name="Plan lié", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="ordres")
    titre = models.CharField("Titre", max_length=200)
    description = models.TextField("Description", blank=True)
    type_ot = models.CharField("Type de maintenance", max_length=15, choices=TYPE_CHOICES, default="correctif")
    priorite = models.CharField("Priorité", max_length=10, choices=PRIORITE_CHOICES, default="normale")
    statut = models.CharField("Statut", max_length=12, choices=STATUT_CHOICES, default="en_attente",
                              db_index=True)
    technicien = models.ForeignKey("maintenance.Technicien", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="ordres", verbose_name="Technicien affecté")
    equipe = models.ForeignKey("maintenance.Equipe", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="ordres", verbose_name="Équipe")
    date_creation = models.DateField("Date de création", default=timezone.localdate)
    date_debut_prevue = models.DateField("Début prévu", null=True, blank=True)
    date_prevue = models.DateField("Fin prévue", null=True, blank=True)
    debut_reel = models.DateTimeField("Début réel", null=True, blank=True)
    fin_reel = models.DateTimeField("Fin réelle", null=True, blank=True)
    date_cloture = models.DateField("Date de clôture", null=True, blank=True)
    compteur_intervention = models.DecimalField("Compteur à l'intervention", max_digits=10,
                                                decimal_places=1, null=True, blank=True)
    duree_heures = models.DecimalField("Temps de travail (h)", max_digits=6, decimal_places=1, default=0)
    devise = models.CharField("Devise des coûts", max_length=3, choices=DEVISES, default="USD")
    cout_estime = models.DecimalField("Coût estimé", max_digits=12, decimal_places=2, default=0)
    cout_main_oeuvre = models.DecimalField("Coût main-d'œuvre", max_digits=10, decimal_places=2, default=0)
    cout_pieces = models.DecimalField("Coût pièces", max_digits=10, decimal_places=2, default=0, editable=False)
    cout_externe = models.DecimalField("Coût sous-traitance", max_digits=10, decimal_places=2, default=0)
    cout_total = models.DecimalField("Coût réel total", max_digits=12, decimal_places=2, default=0,
                                     editable=False)
    observations = models.TextField("Observations", blank=True)
    rapport = models.TextField("Rapport final", blank=True)
    # --- maintenance corrective ---
    date_panne = models.DateTimeField("Début de l'arrêt (panne)", null=True, blank=True)
    date_remise_service = models.DateTimeField("Remise en service", null=True, blank=True)
    cause_panne = models.CharField("Cause de la panne", max_length=20, choices=CAUSES, blank=True)
    diagnostic = models.TextField("Diagnostic", blank=True)
    actions_correctives = models.TextField("Actions correctives", blank=True)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="ordres_valides")
    valide_le = models.DateTimeField(null=True, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date_creation", "-id"]
        verbose_name = "ordre de travail"
        verbose_name_plural = "ordres de travail"

    def __str__(self):
        return f"{self.numero} - {self.titre}"

    def get_absolute_url(self):
        return reverse("ot_detail", args=[self.pk])

    # ---- coûts ----
    def recalculer(self):
        self.cout_pieces = sum((l.total for l in self.lignes.all()), Decimal(0))
        self.cout_total = self.cout_pieces + self.cout_main_oeuvre + self.cout_externe

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(OrdreTravail, "OT")
        if self.pk:
            self.recalculer()
        else:
            self.cout_total = self.cout_main_oeuvre + self.cout_externe
        super().save(*args, **kwargs)

    # ---- état ----
    @property
    def ouvert(self):
        return self.statut in self.OUVERTS

    @property
    def en_retard(self):
        return bool(self.ouvert and self.date_prevue and self.date_prevue < timezone.localdate())

    @property
    def duree_arret_h(self):
        """Durée d'arrêt de l'équipement (heures) pour un correctif."""
        if not self.date_panne:
            return None
        fin = self.date_remise_service or self.fin_reel or timezone.now()
        return max(Decimal(0), Decimal((fin - self.date_panne).total_seconds()) / Decimal(3600))

    @property
    def ecart_budget(self):
        return self.cout_estime - self.cout_total if self.cout_estime else None

    # ---- workflow ----
    def peut_passer_a(self, nouveau):
        return nouveau in self.TRANSITIONS.get(self.statut, [])

    def changer_statut(self, nouveau, user=None, commentaire=""):
        """Applique une transition valide, journalise l'historique et met à jour l'équipement et le plan."""
        if not self.peut_passer_a(nouveau):
            raise TransitionInvalide(f"Passage « {self.get_statut_display()} » → « {dict(self.STATUT_CHOICES)[nouveau]} » interdit.")
        ancien, now = self.statut, timezone.now()
        self.statut = nouveau
        if nouveau == "en_cours" and not self.debut_reel:
            self.debut_reel = now
        if nouveau == "termine":
            self.fin_reel = now
            self.date_cloture = timezone.localdate()
            if not self.debut_reel:
                self.debut_reel = now
            if self.type_ot == "correctif" and self.date_panne and not self.date_remise_service:
                self.date_remise_service = now
        if nouveau == "valide":
            self.valide_par, self.valide_le = user, now
        if nouveau == "en_cours" and ancien == "termine":   # réouverture
            self.fin_reel = self.date_cloture = self.date_remise_service = None
        self.save()
        HistoriqueOT.objects.create(ordre=self, utilisateur=user, ancien_statut=ancien,
                                    nouveau_statut=nouveau, commentaire=commentaire)
        self._maj_actif(nouveau)
        return self

    def _maj_actif(self, nouveau):
        actif = self.actif
        if nouveau == "en_cours" and actif.statut == "actif":
            actif.statut = "maintenance"
        if nouveau in ("termine", "valide") and self.compteur_intervention is not None \
                and self.compteur_intervention > actif.compteur:
            actif.compteur = self.compteur_intervention
        if nouveau == "termine" and self.plan:
            self.plan.derniere_date = self.date_cloture
            self.plan.dernier_compteur = (self.compteur_intervention if self.compteur_intervention is not None
                                          else actif.compteur)
            self.plan.save()
        if nouveau in ("termine", "valide", "annule") and actif.statut in ("maintenance", "panne"):
            autres = actif.ordres.exclude(pk=self.pk)
            bloque = autres.filter(statut__in=self.OUVERTS).exists() \
                or autres.filter(statut="termine", type_ot="correctif").exists()
            en_attente_validation = nouveau == "termine" and self.type_ot == "correctif"
            if not bloque and not en_attente_validation:
                actif.statut = "actif"
        actif.save()

    def cloturer(self, user=None):
        """Raccourci : termine l'ordre (en passant par « En cours » si besoin)."""
        if self.statut not in ("en_cours", "suspendu"):
            for etape in ("en_cours",):
                if self.peut_passer_a(etape):
                    self.changer_statut(etape, user)
        if self.statut == "suspendu":
            self.changer_statut("en_cours", user)
        return self.changer_statut("termine", user)


class LignePiece(models.Model):
    ordre = models.ForeignKey(OrdreTravail, on_delete=models.CASCADE, related_name="lignes")
    piece = models.ForeignKey("maintenance.Piece", on_delete=models.PROTECT)
    quantite = models.PositiveIntegerField("Quantité", default=1)
    prix_unitaire = models.DecimalField("Prix unitaire", max_digits=10, decimal_places=2, default=0)
    mouvement = models.OneToOneField("maintenance.MouvementStock", null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="ligne_ot")

    @property
    def total(self):
        return self.quantite * self.prix_unitaire

    def __str__(self):
        return f"{self.piece.nom} x{self.quantite}"


class TacheOT(models.Model):
    ordre = models.ForeignKey(OrdreTravail, on_delete=models.CASCADE, related_name="taches")
    libelle = models.CharField("Tâche", max_length=200)
    position = models.PositiveIntegerField(default=0)
    fait = models.BooleanField("Réalisée", default=False)
    temps_h = models.DecimalField("Temps (h)", max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "tâche"

    def __str__(self):
        return self.libelle


class HistoriqueOT(models.Model):
    ordre = models.ForeignKey(OrdreTravail, on_delete=models.CASCADE, related_name="historique")
    date = models.DateTimeField(default=timezone.now)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    ancien_statut = models.CharField(max_length=12, blank=True)
    nouveau_statut = models.CharField(max_length=12)
    commentaire = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "historique d'ordre de travail"
