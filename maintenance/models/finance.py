"""Finance : taux de change USD/CDF, budgets, paramètres généraux."""
from decimal import Decimal

from django.db import models
from django.utils import timezone

from .core import DEVISES, Departement


class TauxChange(models.Model):
    date = models.DateField("Date d'effet", unique=True, default=timezone.localdate)
    usd_vers_cdf = models.DecimalField("1 USD = … CDF", max_digits=12, decimal_places=2)
    note = models.CharField("Note / source", max_length=200, blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "taux de change"
        verbose_name_plural = "taux de change"

    def __str__(self):
        return f"{self.date} : 1 USD = {self.usd_vers_cdf} CDF"


class Budget(models.Model):
    annee = models.PositiveIntegerField("Année")
    departement = models.ForeignKey(Departement, null=True, blank=True, on_delete=models.CASCADE,
                                    related_name="budgets", verbose_name="Département",
                                    help_text="Vide = budget global de l'entreprise")
    montant = models.DecimalField("Budget prévu", max_digits=14, decimal_places=2)
    devise = models.CharField("Devise", max_length=3, choices=DEVISES, default="USD")
    notes = models.CharField("Notes", max_length=200, blank=True)

    class Meta:
        ordering = ["-annee", "departement__nom"]
        unique_together = [("annee", "departement")]
        verbose_name = "budget"

    def __str__(self):
        return f"Budget {self.annee} - {self.departement or 'Global'}"


class Parametre(models.Model):
    """Paramètres généraux (une seule ligne)."""
    nom_entreprise = models.CharField("Nom de l'entreprise", max_length=120, default="MaintPro")
    heures_requises_jour = models.DecimalField("Heures de fonctionnement requises par jour", max_digits=4,
                                               decimal_places=1, default=Decimal("24"))
    emails_actifs = models.BooleanField("Envoyer aussi les notifications par e-mail", default=False)

    class Meta:
        verbose_name = "paramètre"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
