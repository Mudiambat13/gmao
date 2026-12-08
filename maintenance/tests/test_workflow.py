from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from maintenance import models as M
from maintenance.services.ordres import changer_statut_ot, ajouter_piece
from maintenance.services.stock import enregistrer_mouvement
from maintenance.models import TransitionInvalide
from .base import Base


class WorkflowTests(Base):
    def test_demande_vers_ordre_complet(self):
        d = M.DemandeIntervention.objects.create(actif=self.actif, description="Fuite", demandeur=self.users["technicien"])
        self.login("technicien")
        self.client.post(reverse("demande_action", args=[d.pk, "soumettre"]))
        d.refresh_from_db(); self.assertEqual(d.statut, "soumise")
        self.client.post(reverse("demande_action", args=[d.pk, "analyser"]))  # technicien : interdit
        d.refresh_from_db(); self.assertEqual(d.statut, "soumise")
        self.login("responsable")
        for a in ("analyser", "approuver"):
            self.client.post(reverse("demande_action", args=[d.pk, a]), {"texte": "ok"})
        d.refresh_from_db(); self.assertEqual(d.statut, "approuvee")
        r = self.client.post(reverse("demande_convertir", args=[d.pk]), {"type_ot": "correctif", "priorite": "haute"})
        d.refresh_from_db(); self.assertEqual(d.statut, "convertie"); self.assertIsNotNone(d.ordre)

    def test_transitions_invalides(self):
        ot = M.OrdreTravail.objects.create(actif=self.actif, titre="X", type_ot="preventif")
        with self.assertRaises(TransitionInvalide):
            changer_statut_ot(ot, "valide", self.users["responsable"])

    def test_cycle_ot_et_cout_pieces(self):
        enregistrer_mouvement(self.piece, "entree", 10, self.users["magasinier"])
        ot = M.OrdreTravail.objects.create(actif=self.actif, titre="Vidange", type_ot="preventif", technicien=self.tech, duree_heures=Decimal("2"))
        for s in ("approuve", "planifie", "en_cours"):
            changer_statut_ot(ot, s, self.users["responsable"])
        ajouter_piece(ot, self.piece, 3, self.users["responsable"])
        changer_statut_ot(ot, "termine", self.users["technicien"])
        changer_statut_ot(ot, "valide", self.users["responsable"])
        ot.refresh_from_db(); self.piece.refresh_from_db()
        self.assertEqual(self.piece.quantite, 7)
        self.assertEqual(ot.cout_pieces, Decimal("60"))
        self.assertEqual(ot.cout_main_oeuvre, Decimal("20"))
        self.assertEqual(ot.cout_total, Decimal("80"))
        self.assertEqual(ot.historique.count(), 5)

    def test_technicien_ne_valide_pas(self):
        ot = M.OrdreTravail.objects.create(actif=self.actif, titre="X", statut="termine", technicien=self.tech)
        self.login("technicien")
        self.client.post(reverse("ot_action", args=[ot.pk, "valider"]))
        ot.refresh_from_db(); self.assertEqual(ot.statut, "termine")
