from django.db import migrations


class Migration(migrations.Migration):
    """Libère le nom `technicien` (texte libre) pour la future clé étrangère vers Technicien."""
    dependencies = [("maintenance", "0003_roles")]
    operations = [
        migrations.RenameField("ordretravail", "technicien", "technicien_nom"),
    ]
