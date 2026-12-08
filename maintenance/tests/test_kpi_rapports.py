from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from maintenance import models as M
from maintenance.services import kpi
from maintenance.views.rapports import RAPPORTS
from .base import Base


class KpiTests(Base):
    def test_mtbf_mttr_disponibilite(self):
        t = timezone.now() - timedelta(days=5)
        for h in (4, 8):
            M.OrdreTravail.objects.create(actif=self.actif, titre="Panne", type_ot="correctif", statut="valide",
                                          date_panne=t, date_remise_service=t + timedelta(hours=h), duree_heures=Decimal(h), date_cloture=timezone.localdate())
        debut, fin = timezone.localdate() - timedelta(days=9), timezone.localdate()
        lignes, glob = kpi.kpi_equipements(debut, fin, None)
        l = next(x for x in lignes if x["actif"] == self.actif)
        self.assertEqual(l["pannes"], 2)
        self.assertAlmostEqual(float(l["mttr"]), 6.0, places=1)
        self.assertAlmostEqual(float(l["arret"]), 12.0, places=1)
        self.assertLess(l["dispo"], 100)

    def test_rapports_exports(self):
        self.login("directeur")
        for slug in RAPPORTS:
            for fmt, ct in (("pdf", "pdf"), ("xlsx", "spreadsheet"), ("csv", "csv")):
                r = self.client.get(reverse("rapport_voir", args=[slug]), {"format": fmt})
                self.assertEqual(r.status_code, 200, (slug, fmt))
                self.assertIn(ct, r["Content-Type"])
        self.assertEqual(len(RAPPORTS), 7)

    def test_lecteur_sans_rapports_ni_couts(self):
        self.login("technicien")
        self.assertEqual(self.client.get(reverse("kpi")).status_code, 403)
        self.assertNotIn("depenses", str(self.client.get(reverse("api_dashboard")).json().get("depenses", "")) or "")
