from django.db import migrations


class Migration(migrations.Migration):
    """Supprime les champs texte devenus inutiles (remplacés par des fiches Technicien / Fournisseur)."""
    dependencies = [("maintenance", "0006_donnees_gmao")]
    operations = [
        migrations.RemoveField("piece", "fournisseur"),
        migrations.RenameField("piece", "fournisseur_ref", "fournisseur"),
        migrations.RemoveField("ordretravail", "technicien_nom"),
    ]
