from django.urls import reverse

from .base import Base


class PermissionTests(Base):
    def code(self, role, nom, *args):
        self.login(role)
        return self.client.get(reverse(nom, args=args)).status_code

    def test_anonyme_redirige(self):
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_acces_par_role(self):
        self.assertEqual(self.code("lecteur", "dashboard"), 200)
        self.assertEqual(self.code("lecteur", "actif_new"), 403)
        self.assertEqual(self.code("technicien", "utilisateurs"), 403)
        self.assertEqual(self.code("magasinier", "mouvement_new"), 200)
        self.assertEqual(self.code("acheteur", "mouvement_new"), 403)
        self.assertEqual(self.code("acheteur", "bc_new"), 200)
        self.assertEqual(self.code("admin", "permissions"), 200)
        self.assertEqual(self.code("responsable", "audit"), 403)

    def test_toutes_les_pages_en_super_admin(self):
        self.login("root")
        for n in ["dashboard", "kpi", "rapports", "actif_list", "ot_list", "demande_list", "piece_list", "plan_list", "calendrier",
                  "fournisseur_list", "da_list", "bc_list", "facture_list", "technicien_list", "equipe_list", "budget_list",
                  "taux_list", "referentiels", "utilisateurs", "permissions", "audit", "sauvegardes", "parametres", "etiquettes", "notifications"]:
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)

    def test_matrice_modifiable(self):
        self.login("admin")
        r = self.client.post(reverse("permissions"), {"lecteur": ["rapport_voir"]})
        self.assertEqual(r.status_code, 302)

    def test_blocage_apres_echecs(self):
        for _ in range(8):
            self.client.post(reverse("login"), {"username": "root", "password": "mauvais"})
        r = self.client.post(reverse("login"), {"username": "root", "password": "x12345678"})
        self.assertNotEqual(r.status_code, 302)


class UrlHygieneTests(Base):
    def test_anonyme_url_inconnue_va_a_la_connexion(self):
        for u in ("/nimporte/quoi/", "/admin/", "/ordres/999/", "/media/x.png"):
            r = self.client.get(u)
            self.assertEqual(r.status_code, 302, u)
            self.assertIn("/connexion/", r["Location"], u)

    def test_connecte_url_inconnue_page_sobre(self):
        self.login("lecteur")
        r = self.client.get("/nimporte/quoi/")
        self.assertEqual(r.status_code, 404)
        c = r.content.decode()
        for mot in ("URLconf", "maintenance.urls", "Using the URLconf", "Traceback", "config."):
            self.assertNotIn(mot, c)

    def test_admin_django_masque(self):
        self.login("root")
        self.assertEqual(self.client.get("/admin/").status_code, 404)

    def test_debug_desactive(self):
        from django.conf import settings
        self.assertFalse(settings.DEBUG)
