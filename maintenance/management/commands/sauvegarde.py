from django.core.management.base import BaseCommand

from maintenance.services import sauvegarde


class Command(BaseCommand):
    help = "Crée une sauvegarde (base de données + fichiers joints) dans le dossier BACKUP_DIR."

    def handle(self, *args, **opts):
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde créée : {sauvegarde.creer_sauvegarde()}"))
