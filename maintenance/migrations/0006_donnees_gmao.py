import uuid

from django.db import migrations

NOUVEAUX_ROLES = ["Super administrateur", "Administrateur", "Directeur", "Responsable maintenance",
                  "Superviseur", "Technicien", "Magasinier", "Responsable des achats", "Lecteur / Auditeur"]


def convertir(apps, schema_editor):
    Actif = apps.get_model("maintenance", "Actif")
    OT = apps.get_model("maintenance", "OrdreTravail")
    Piece = apps.get_model("maintenance", "Piece")
    Technicien = apps.get_model("maintenance", "Technicien")
    Fournisseur = apps.get_model("maintenance", "Fournisseur")
    Group = apps.get_model("auth", "Group")

    for a in Actif.objects.filter(uid__isnull=True):
        a.uid = uuid.uuid4()
        a.save(update_fields=["uid"])

    OT.objects.filter(statut="ouvert").update(statut="en_attente")
    for nom in OT.objects.exclude(technicien_nom="").values_list("technicien_nom", flat=True).distinct():
        tech, _ = Technicien.objects.get_or_create(nom=nom.strip())
        OT.objects.filter(technicien_nom=nom).update(technicien=tech)

    for nom in Piece.objects.exclude(fournisseur="").values_list("fournisseur", flat=True).distinct():
        f, _ = Fournisseur.objects.get_or_create(nom=nom.strip())
        Piece.objects.filter(fournisseur=nom).update(fournisseur_ref=f)

    # « Chef d'atelier » devient « Responsable maintenance » ; création des 9 rôles du cahier des charges
    ancien = Group.objects.filter(name="Chef d'atelier").first()
    if ancien and not Group.objects.filter(name="Responsable maintenance").exists():
        ancien.name = "Responsable maintenance"
        ancien.save()
    for nom in NOUVEAUX_ROLES:
        Group.objects.get_or_create(name=nom)
    # L'ancien « Lecteur » devient « Lecteur / Auditeur »
    lec = Group.objects.filter(name="Lecteur").first()
    if lec:
        cible = Group.objects.get(name="Lecteur / Auditeur")
        for u in lec.user_set.all():
            u.groups.add(cible)
        lec.delete()


class Migration(migrations.Migration):
    dependencies = [("maintenance", "0005_gmao_complete"),
                    ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(convertir, migrations.RunPython.noop)]
