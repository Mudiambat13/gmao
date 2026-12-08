"""Techniciens, équipes et évaluations."""
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .core import DEVISES, Departement


class Technicien(models.Model):
    nom = models.CharField("Nom complet", max_length=120)
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="technicien",
                                       verbose_name="Compte utilisateur")
    departement = models.ForeignKey(Departement, verbose_name="Département", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="techniciens")
    specialites = models.CharField("Spécialités", max_length=200, blank=True,
                                   help_text="Ex. mécanique, électricité, hydraulique")
    competences = models.TextField("Compétences et habilitations", blank=True)
    telephone = models.CharField("Téléphone", max_length=40, blank=True)
    email = models.EmailField("E-mail", blank=True)
    disponible = models.BooleanField("Disponible", default=True)
    taux_horaire = models.DecimalField("Taux horaire", max_digits=8, decimal_places=2, default=0)
    devise_taux = models.CharField("Devise du taux", max_length=3, choices=DEVISES, default="USD")
    actif = models.BooleanField("Fiche active", default=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "technicien"

    def __str__(self):
        return self.nom

    def get_absolute_url(self):
        return reverse("technicien_detail", args=[self.pk])


class Equipe(models.Model):
    nom = models.CharField("Nom de l'équipe", max_length=100, unique=True)
    chef = models.ForeignKey(Technicien, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="equipes_dirigees", verbose_name="Chef d'équipe")
    membres = models.ManyToManyField(Technicien, blank=True, related_name="equipes")
    description = models.CharField("Description", max_length=255, blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "équipe"

    def __str__(self):
        return self.nom

    def get_absolute_url(self):
        return reverse("equipe_detail", args=[self.pk])


class EvaluationTechnicien(models.Model):
    technicien = models.ForeignKey(Technicien, on_delete=models.CASCADE, related_name="evaluations")
    ordre = models.ForeignKey("maintenance.OrdreTravail", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="evaluations")
    note = models.PositiveSmallIntegerField("Note (1 à 5)", default=3)
    commentaire = models.CharField("Commentaire", max_length=255, blank=True)
    evaluateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "évaluation"
