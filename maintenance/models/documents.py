"""Gestion documentaire : photos et documents joints aux équipements, interventions, demandes et commandes."""
import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

EXT_IMAGES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
EXT_AUTORISEES = EXT_IMAGES | {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".txt", ".csv"}


def chemin_upload(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"pj/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}"


def valider_fichier(f):
    ext = os.path.splitext(f.name)[1].lower()
    if ext not in EXT_AUTORISEES:
        raise ValidationError("Type de fichier non autorisé (images, PDF, Word, Excel, texte).")
    if f.size > settings.MAX_PIECE_JOINTE_MO * 1024 * 1024:
        raise ValidationError(f"Fichier trop volumineux (maximum {settings.MAX_PIECE_JOINTE_MO} Mo).")


class PieceJointe(models.Model):
    """Photo ou document attaché à un équipement, un ordre de travail, une demande ou un bon de commande."""
    CATEGORIES = [("photo", "Photo"), ("manuel", "Manuel technique"), ("fiche_entretien", "Fiche d'entretien"),
                  ("rapport", "Rapport"), ("certificat", "Certificat"), ("facture", "Facture"),
                  ("garantie", "Document de garantie"), ("autre", "Autre")]

    actif = models.ForeignKey("maintenance.Actif", null=True, blank=True, on_delete=models.CASCADE,
                              related_name="pieces_jointes")
    ordre = models.ForeignKey("maintenance.OrdreTravail", null=True, blank=True, on_delete=models.CASCADE,
                              related_name="pieces_jointes")
    demande = models.ForeignKey("maintenance.DemandeIntervention", null=True, blank=True,
                                on_delete=models.CASCADE, related_name="pieces_jointes")
    bon_commande = models.ForeignKey("maintenance.BonCommande", null=True, blank=True,
                                     on_delete=models.CASCADE, related_name="pieces_jointes")
    fichier = models.FileField("Fichier", upload_to=chemin_upload, validators=[valider_fichier])
    categorie = models.CharField("Type de document", max_length=16, choices=CATEGORIES, default="photo")
    nom_original = models.CharField(max_length=255, blank=True)
    legende = models.CharField("Légende", max_length=200, blank=True)
    ajoute_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    ajoute_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ajoute_le"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(actif__isnull=False, ordre__isnull=True, demande__isnull=True, bon_commande__isnull=True)
                    | models.Q(actif__isnull=True, ordre__isnull=False, demande__isnull=True, bon_commande__isnull=True)
                    | models.Q(actif__isnull=True, ordre__isnull=True, demande__isnull=False, bon_commande__isnull=True)
                    | models.Q(actif__isnull=True, ordre__isnull=True, demande__isnull=True, bon_commande__isnull=False)
                ),
                name="pj_une_seule_cible"),
        ]

    def __str__(self):
        return self.nom_original or os.path.basename(self.fichier.name)

    @property
    def extension(self):
        return os.path.splitext(self.fichier.name)[1].lower()

    @property
    def est_image(self):
        return self.extension in EXT_IMAGES

    @property
    def cible(self):
        return self.actif or self.ordre or self.demande or self.bon_commande

    @property
    def cible_url(self):
        return self.cible.get_absolute_url()


from django.db.models.signals import post_delete  # noqa: E402
from django.dispatch import receiver  # noqa: E402


@receiver(post_delete, sender=PieceJointe)
def supprimer_fichier(sender, instance, **kwargs):
    if instance.fichier:
        instance.fichier.delete(save=False)
