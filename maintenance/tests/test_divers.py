import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from maintenance import models as M
from maintenance.services.devises import Convertisseur
from .base import Base


class DiversTests(Base):
    def test_qr_et_scan(self):
        self.login("lecteur")
        r = self.client.get(reverse("actif_qr", args=[self.actif.pk]))
        self.assertIn("svg", r["Content-Type"])
        self.assertEqual(self.client.get(reverse("qr_scan", args=[self.actif.uid])).status_code, 200)

    def test_conversion_devises(self):
        c = Convertisseur()
        self.assertEqual(c.convertir(Decimal("1"), "USD", "CDF"), Decimal("2800"))
        self.assertEqual(c.en_usd(Decimal("2800"), "CDF"), Decimal("1"))

    def test_piece_jointe_validation(self):
        self.login("responsable")
        url = reverse("pj_add", args=["actif", self.actif.pk])
        ok = SimpleUploadedFile("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 50, content_type="image/png")
        self.client.post(url, {"fichier": ok, "categorie": "photo"})
        mauvais = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        self.client.post(url, {"fichier": mauvais, "categorie": "autre"})
        self.assertEqual(self.actif.pieces_jointes.count(), 1)

    def test_achat_reception_met_a_jour_le_stock(self):
        f = M.Fournisseur.objects.create(nom="F")
        bc = M.BonCommande.objects.create(fournisseur=f, statut="envoye", cree_par=self.users["acheteur"])
        l = M.LigneBonCommande.objects.create(bon=bc, piece=self.piece, designation="Filtre", quantite=10, prix_unitaire=Decimal("18"))
        self.login("acheteur")
        self.client.post(reverse("bc_reception", args=[bc.pk]), {f"qte_{l.pk}": "4"})
        bc.refresh_from_db(); self.assertEqual(bc.statut, "partiel")
        self.client.post(reverse("bc_reception", args=[bc.pk]), {f"qte_{l.pk}": "6"})
        self.piece.refresh_from_db(); bc.refresh_from_db()
        self.assertEqual(self.piece.quantite, 10)
        self.assertEqual(bc.statut, "recu")

    def test_commande_demo(self):
        from django.core.management import call_command
        call_command("demo", reset=True, verbosity=0)
        self.assertGreater(M.OrdreTravail.objects.count(), 100)
        self.assertEqual(M.Actif.objects.filter(code="CM-002").count(), 1)
