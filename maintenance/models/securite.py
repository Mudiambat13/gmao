"""Sécurité : profils, permissions par rôle, journal d'audit, notifications."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .core import Departement


class Profil(models.Model):
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profil")
    departement = models.ForeignKey(Departement, null=True, blank=True, on_delete=models.SET_NULL,
                                    verbose_name="Département", related_name="profils")
    telephone = models.CharField("Téléphone", max_length=40, blank=True)
    email_notif = models.BooleanField("Recevoir les notifications par e-mail", default=False)

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return f"Profil de {self.utilisateur}"


class RolePermission(models.Model):
    """Matrice rôle → permission, modifiable par l'administrateur."""
    role = models.CharField(max_length=30, db_index=True)
    code = models.CharField(max_length=60)

    class Meta:
        unique_together = [("role", "code")]
        verbose_name = "permission de rôle"

    def __str__(self):
        return f"{self.role} : {self.code}"


class AuditLog(models.Model):
    date = models.DateTimeField(default=timezone.now, db_index=True)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    nom_utilisateur = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=60, db_index=True)
    objet = models.CharField(max_length=160, blank=True)
    objet_id = models.CharField(max_length=40, blank=True)
    detail = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "entrée du journal"
        verbose_name_plural = "journal d'audit"

    def __str__(self):
        return f"{self.date:%Y-%m-%d %H:%M} {self.nom_utilisateur} {self.action}"


class Notification(models.Model):
    TYPES = [("demande", "Demande"), ("affectation", "Affectation"), ("preventif", "Maintenance à venir"),
             ("retard", "Retard"), ("stock", "Stock"), ("validation", "Validation"),
             ("termine", "Intervention terminée"), ("info", "Information")]

    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     related_name="notifications")
    type_notif = models.CharField(max_length=15, choices=TYPES, default="info")
    titre = models.CharField(max_length=160)
    message = models.CharField(max_length=300, blank=True)
    lien = models.CharField(max_length=200, blank=True)
    lue = models.BooleanField(default=False, db_index=True)
    cree_le = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-cree_le", "-id"]
        verbose_name = "notification"

    def __str__(self):
        return self.titre
