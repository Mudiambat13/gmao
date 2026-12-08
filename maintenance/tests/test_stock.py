from django.urls import reverse

from maintenance import models as M
from maintenance.services.stock import enregistrer_mouvement
from .base import Base


class StockTests(Base):
    def test_entree_sortie_et_refus_negatif(self):
        enregistrer_mouvement(self.piece, "entree", 5, self.users["magasinier"])
        enregistrer_mouvement(self.piece, "sortie", 2, self.users["magasinier"])
        self.piece.refresh_from_db(); self.assertEqual(self.piece.quantite, 3)
        with self.assertRaises(Exception):
            enregistrer_mouvement(self.piece, "sortie", 9, self.users["magasinier"])
        self.piece.refresh_from_db(); self.assertEqual(self.piece.quantite, 3)

    def test_inventaire_genere_ecart(self):
        enregistrer_mouvement(self.piece, "entree", 5, self.users["magasinier"])
        self.login("magasinier")
        self.client.post(reverse("inventaire"), {f"compte_{self.piece.pk}": "4"})
        self.piece.refresh_from_db(); self.assertEqual(self.piece.quantite, 4)
        self.assertTrue(self.piece.mouvements.filter(type_mouvement="inventaire").exists())

    def test_alerte_stock_bas(self):
        enregistrer_mouvement(self.piece, "entree", 2, self.users["magasinier"])
        self.assertTrue(self.piece.stock_bas)
