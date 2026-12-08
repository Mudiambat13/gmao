from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from maintenance import models as M
from maintenance.roles import seed_defaults, set_role


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_defaults()
        U = get_user_model()
        cls.users = {}
        for r in ["admin", "directeur", "responsable", "superviseur", "technicien", "magasinier", "acheteur", "lecteur"]:
            u = U.objects.create_user(r, password="x12345678", first_name=r.capitalize())
            set_role(u, r)
            cls.users[r] = u
        cls.root = U.objects.create_superuser("root", "r@x.fr", "x12345678")
        cls.dep = M.Departement.objects.create(nom="Atelier", code="ATE")
        cls.actif = M.Actif.objects.create(code="T-1", nom="Camion test", type_actif="vehicule", departement=cls.dep,
                                           type_compteur="km", compteur=1000)
        cls.tech = M.Technicien.objects.create(nom="Tech Un", utilisateur=cls.users["technicien"], taux_horaire=Decimal("10"))
        cls.piece = M.Piece.objects.create(reference="P-1", nom="Filtre", seuil_alerte=2, prix_unitaire=Decimal("20"))
        M.TauxChange.objects.create(date=timezone.localdate() - timedelta(days=400), usd_vers_cdf=Decimal("2800"))

    def login(self, role):
        self.client.force_login(self.users[role] if role in self.users else self.root)
