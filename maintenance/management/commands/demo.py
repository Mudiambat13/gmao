"""Données de démonstration réalistes : 12 mois d'historique, parc, magasin, achats, workflow en cours.

Utilisation : python manage.py demo            (ne fait rien si des équipements existent déjà)
              python manage.py demo --reset    (efface les données métier puis recharge)
Comptes : admin / admin1234 ; directeur, responsable, superviseur, tech, magasinier, acheteur, auditeur / demo12345.
"""
import os
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from maintenance import models as M
from maintenance.roles import seed_defaults, set_role
from maintenance.services.alertes import verifier_alertes
from maintenance.services.devises import Convertisseur, arrondi
from maintenance.services.ordres import (affecter, ajouter_piece, changer_statut_demande, changer_statut_ot,
                                         creer_ot_depuis_demande, generer_ots_preventifs)
from maintenance.services.stock import enregistrer_mouvement

D = Decimal
MDP = "demo12345"


def dt(jour, h=8, m=0):
    return timezone.make_aware(datetime.combine(jour, time(h, m)))


class Command(BaseCommand):
    help = "Charge des données de démonstration (comptes : admin/admin1234, autres/demo12345)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Efface les données métier avant de recharger.")

    # ------------------------------------------------------------------ outils
    def handle(self, *args, **opts):
        seed_defaults()
        if opts["reset"]:
            self.effacer()
        if M.Actif.objects.exists():
            self.stdout.write("Des équipements existent déjà : rien à faire (utilisez --reset pour recharger).")
            self.comptes()
            return
        self.rng = random.Random(42)
        self.today = timezone.localdate()
        with transaction.atomic():
            self.comptes()
            self.referentiels()
            self.parc()
            self.magasin()
            self.equipes()
            self.plans()
            self.historique()
            self.en_cours()
            self.achats()
            self.finance()
        generer_ots_preventifs(self.u["responsable"])
        verifier_alertes()
        self.stdout.write(self.style.SUCCESS(
            "Données de démonstration chargées.\n  admin / admin1234 (super administrateur)\n"
            "  directeur, responsable, superviseur, tech, magasinier, acheteur, auditeur / " + MDP))

    def effacer(self):
        for modele in (M.PieceJointe, M.EvaluationTechnicien, M.HistoriqueOT, M.TacheOT, M.LignePiece, M.MouvementStock,
                       M.LigneReception, M.Reception, M.FactureFournisseur, M.LigneBonCommande, M.BonCommande,
                       M.LigneDemandeAchat, M.DemandeAchat, M.ArticleFournisseur, M.DemandeIntervention,
                       M.OrdreTravail, M.PlanMaintenance, M.ReleveCompteur, M.Actif, M.Piece, M.CategoriePiece,
                       M.Equipe, M.Technicien, M.Fournisseur, M.Categorie, M.Site, M.Budget, M.TauxChange,
                       M.Notification, M.AuditLog, M.Departement):
            modele.objects.all().delete()

    def comptes(self):
        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", "admin1234", first_name="Administrateur")
        self.u = {}
        for username, nom, role in [("directeur", "Dr Paul Mutombo", "directeur"),
                                    ("responsable", "Sarah Kalala", "responsable"),
                                    ("superviseur", "Jean-Marc Banza", "superviseur"),
                                    ("tech", "Marc Ilunga", "technicien"),
                                    ("magasinier", "Lydie Mukendi", "magasinier"),
                                    ("acheteur", "Olivier Kabila", "acheteur"),
                                    ("auditeur", "Claire Ngoy", "lecteur")]:
            u = User.objects.filter(username=username).first()
            if not u:
                u = User.objects.create_user(username, f"{username}@example.com", MDP, first_name=nom)
                set_role(u, role)
            self.u[username] = u

    # ------------------------------------------------------------------ référentiels
    def referentiels(self):
        self.dep = {n: M.Departement.objects.create(nom=n, code=c) for n, c in [
            ("Exploitation minière", "EXP"), ("Transport & logistique", "LOG"),
            ("Énergie & utilités", "ENR"), ("Atelier central", "ATE")]}
        self.site = {n: M.Site.objects.create(nom=n) for n in [
            "Dépôt principal Kolwezi", "Chantier Mine Nord", "Centrale électrique", "Station de pompage", "Atelier central"]}
        self.cat = {n: M.Categorie.objects.create(nom=n) for n in [
            "Camions", "Véhicules légers", "Engins de chantier", "Groupes électrogènes", "Compresseurs", "Pompes"]}
        self.catp = {n: M.CategoriePiece.objects.create(nom=n) for n in [
            "Filtres", "Lubrifiants", "Freinage", "Hydraulique", "Électricité", "Pneumatiques", "Courroies et joints"]}
        self.four = {}
        for nom, contact, tel in [("Katanga Pièces Auto SARL", "M. Tshimanga", "+243 810 000 101"),
                                  ("Hydro Services Congo", "Mme Kapend", "+243 810 000 102"),
                                  ("Lubrifiants du Sud", "M. Ngandu", "+243 810 000 103"),
                                  ("Électro-Industrie Lubumbashi", "M. Mbuyi", "+243 810 000 104"),
                                  ("Pneus & Co Kolwezi", "M. Kasongo", "+243 810 000 105"),
                                  ("Atlas Industrial Supply", "Mme Lunda", "+243 810 000 106")]:
            self.four[nom] = M.Fournisseur.objects.create(
                nom=nom, contact=contact, telephone=tel, email=f"contact@{nom.split()[0].lower()}.example.com",
                adresse="Kolwezi / Lubumbashi, RDC")
        M.Parametre.objects.update_or_create(pk=1, defaults={"nom_entreprise": "MaintPro Démo",
                                                             "heures_requises_jour": D("10")})

    # ------------------------------------------------------------------ parc
    def parc(self):
        t, d = self.today, self.dep
        specs = [
            ("VH-001", "Pick-up Toyota Hilux", "vehicule", "Véhicules légers", "Dépôt principal Kolwezi", "Transport & logistique", "Toyota", "Hilux", "KOL-1234", 2020, "km", 84500, "moyenne", 120),
            ("VH-002", "Pick-up Mitsubishi L200", "vehicule", "Véhicules légers", "Dépôt principal Kolwezi", "Exploitation minière", "Mitsubishi", "L200", "KOL-2231", 2021, "km", 61200, "moyenne", 90),
            ("CM-001", "Camion benne 20 T", "vehicule", "Camions", "Chantier Mine Nord", "Transport & logistique", "Mercedes-Benz", "Actros 3340", "KOL-5678", 2018, "km", 212300, "haute", 400),
            ("CM-002", "Camion benne 25 T", "vehicule", "Camions", "Chantier Mine Nord", "Transport & logistique", "Volvo", "FMX 440", "KOL-6012", 2019, "km", 176800, "critique", 330),
            ("CM-003", "Camion-citerne eau", "vehicule", "Camions", "Station de pompage", "Exploitation minière", "Hino", "500 FM", "KOL-7745", 2017, "km", 143900, "moyenne", 500),
            ("EN-001", "Pelle hydraulique 320D", "engin", "Engins de chantier", "Chantier Mine Nord", "Exploitation minière", "Caterpillar", "320D", "", 2016, "h", 9870, "critique", 800),
            ("EN-002", "Chargeuse sur pneus", "engin", "Engins de chantier", "Chantier Mine Nord", "Exploitation minière", "Komatsu", "WA320", "", 2018, "h", 6420, "haute", 600),
            ("EN-003", "Bulldozer D6", "engin", "Engins de chantier", "Chantier Mine Nord", "Exploitation minière", "Caterpillar", "D6T", "", 2015, "h", 12150, "haute", 900),
            ("GE-001", "Groupe électrogène 100 kVA", "equipement", "Groupes électrogènes", "Centrale électrique", "Énergie & utilités", "Perkins", "1104D", "", 2019, "h", 3120, "critique", 700),
            ("GE-002", "Groupe électrogène 250 kVA", "equipement", "Groupes électrogènes", "Centrale électrique", "Énergie & utilités", "Cummins", "C250D5", "", 2022, "h", 1480, "critique", 250),
            ("CP-001", "Compresseur d'air 7 bar", "equipement", "Compresseurs", "Atelier central", "Atelier central", "Atlas Copco", "GA 37", "", 2017, "h", 15600, "moyenne", 1000),
            ("PO-001", "Pompe de drainage", "equipement", "Pompes", "Station de pompage", "Énergie & utilités", "Grundfos", "SP 95", "", 2020, "h", 7890, "haute", 450),
        ]
        self.actifs = {}
        for i, (code, nom, typ, cat, site, dep, marque, modele, immat, annee, cpt, val, crit, age) in enumerate(specs):
            self.actifs[code] = M.Actif.objects.create(
                code=code, nom=nom, type_actif=typ, categorie=self.cat[cat], site=self.site[site], departement=d[dep],
                marque=marque, modele=modele, immatriculation=immat, annee=annee, numero_serie=f"SN-{annee}-{1000 + i * 37}",
                date_acquisition=date(annee, 3, 15), date_mise_service=date(annee, 4, 1), criticite=crit,
                cout_acquisition=D(self.rng.choice([18000, 32000, 85000, 120000, 210000])), type_compteur=cpt,
                compteur=D(val), responsable=self.rng.choice(["J. Kabongo", "P. Mutombo", "É. Lukusa", "S. Kasongo"]),
                fournisseur=self.four["Atlas Industrial Supply"] if marque == "Atlas Copco" else None,
                garantie_fin=(t + timedelta(days=21)) if code == "GE-002" else (t + timedelta(days=180) if code == "VH-002" else None),
                garantie_notes="Garantie constructeur 3 ans" if code in ("GE-002", "VH-002") else "",
                description=f"{nom} — {marque} {modele}.")
        # un équipement réformé, pour illustrer l'état « Réformé »
        M.Actif.objects.create(code="CP-000", nom="Ancien compresseur", type_actif="equipement", categorie=self.cat["Compresseurs"],
                               site=self.site["Atelier central"], departement=d["Atelier central"], marque="Ingersoll", statut="reforme",
                               type_compteur="h", compteur=D(21000), criticite="faible", date_acquisition=date(2008, 5, 2))
        for a in self.actifs.values():
            if a.type_compteur != "aucun":
                M.ReleveCompteur.objects.create(actif=a, date=t - timedelta(days=30), valeur=a.compteur - D(self.rng.randint(80, 400)),
                                                note="Relevé mensuel")
                M.ReleveCompteur.objects.create(actif=a, date=t - timedelta(days=2), valeur=a.compteur, note="Relevé hebdomadaire")

    # ------------------------------------------------------------------ magasin
    def magasin(self):
        f, c = self.four, self.catp
        lignes = [
            ("FH-100", "Filtre à huile moteur", "Filtres", "pce", "Katanga Pièces Auto SARL", 14, 4, 30, "18.50", "USD", "A1"),
            ("FA-210", "Filtre à air", "Filtres", "pce", "Katanga Pièces Auto SARL", 9, 4, 24, "26", "USD", "A1"),
            ("FG-330", "Filtre à gasoil", "Filtres", "pce", "Katanga Pièces Auto SARL", 3, 5, 24, "21", "USD", "A2"),
            ("HM-5W40", "Huile moteur 15W40 (fût 20 L)", "Lubrifiants", "fut", "Lubrifiants du Sud", 6, 5, 20, "95", "USD", "B2"),
            ("HH-46", "Huile hydraulique 46 (fût 20 L)", "Lubrifiants", "fut", "Lubrifiants du Sud", 8, 3, 14, "88", "USD", "B2"),
            ("GR-EP2", "Graisse EP2 (cartouche)", "Lubrifiants", "pce", "Lubrifiants du Sud", 22, 10, 60, "4.2", "USD", "B3"),
            ("PF-220", "Plaquettes de frein (jeu)", "Freinage", "jeu", "Katanga Pièces Auto SARL", 6, 2, 12, "64", "USD", "A3"),
            ("DF-300", "Disques de frein (paire)", "Freinage", "jeu", "Katanga Pièces Auto SARL", 2, 2, 8, "140", "USD", "A3"),
            ("JV-45", "Kit joints de vérin", "Hydraulique", "kit", "Hydro Services Congo", 5, 2, 10, "45", "USD", "C1"),
            ("FX-12", "Flexible hydraulique 12 mm (m)", "Hydraulique", "m", "Hydro Services Congo", 40, 15, 100, "11", "USD", "C1"),
            ("PH-90", "Pompe hydraulique (échange)", "Hydraulique", "pce", "Hydro Services Congo", 1, 1, 2, "1850", "USD", "C2"),
            ("BT-12V", "Batterie 12 V 100 Ah", "Électricité", "pce", "Électro-Industrie Lubumbashi", 4, 2, 10, "145", "USD", "D1"),
            ("DM-24", "Démarreur 24 V", "Électricité", "pce", "Électro-Industrie Lubumbashi", 1, 1, 3, "320", "USD", "D1"),
            ("AL-80", "Alternateur 80 A", "Électricité", "pce", "Électro-Industrie Lubumbashi", 2, 1, 4, "275", "USD", "D1"),
            ("PN-315", "Pneu 315/80 R22.5", "Pneumatiques", "pce", "Pneus & Co Kolwezi", 7, 4, 16, "420", "USD", "E1"),
            ("PN-265", "Pneu 265/65 R17", "Pneumatiques", "pce", "Pneus & Co Kolwezi", 5, 4, 12, "185", "USD", "E1"),
            ("CR-B58", "Courroie trapézoïdale B58", "Courroies et joints", "pce", "Atlas Industrial Supply", 10, 4, 20, "9500", "CDF", "F1"),
            ("JT-CP", "Joint de culasse (jeu)", "Courroies et joints", "jeu", "Atlas Industrial Supply", 2, 1, 4, "380000", "CDF", "F2"),
            ("EP-GA", "Kit entretien compresseur GA", "Filtres", "kit", "Atlas Industrial Supply", 3, 2, 6, "260", "USD", "F2"),
            ("LP-24", "Lampe de travail LED 24 V", "Électricité", "pce", "Électro-Industrie Lubumbashi", 12, 4, 20, "32", "USD", "D2"),
        ]
        self.pieces = {}
        for ref, nom, cat, unite, four, qte, mini, maxi, prix, dev, empl in lignes:
            p = M.Piece.objects.create(reference=ref, nom=nom, categorie=c[cat], unite=unite, fournisseur=f[four],
                                       seuil_alerte=mini, stock_max=maxi, prix_unitaire=D(prix), devise=dev, emplacement=f"Rayon {empl}")
            enregistrer_mouvement(p, "entree", qte, self.u["magasinier"], motif="Stock initial")
            self.pieces[ref] = p
            M.ArticleFournisseur.objects.create(fournisseur=f[four], piece=p, designation=nom, prix=D(prix), devise=dev,
                                                reference_fournisseur=f"{ref}-F", delai_jours=self.rng.choice([3, 5, 7, 14]))

    # ------------------------------------------------------------------ équipes
    def equipes(self):
        specs = [("Marc Ilunga", "Mécanique générale, moteurs diesel", "tech", "Atelier central", "8"),
                 ("Joseph Kasongo", "Hydraulique, engins de chantier", None, "Atelier central", "9"),
                 ("Patrick Mwamba", "Électricité industrielle, groupes électrogènes", None, "Énergie & utilités", "9"),
                 ("Grace Tshibola", "Diagnostic, maintenance préventive", None, "Atelier central", "7"),
                 ("David Kalenga", "Soudure, carrosserie, châssis", None, "Atelier central", "7")]
        self.tech = []
        for nom, spec, user, dep, taux in specs:
            self.tech.append(M.Technicien.objects.create(
                nom=nom, specialites=spec, utilisateur=self.u[user] if user else None, departement=self.dep[dep],
                competences="Habilitation travaux en hauteur, premiers secours", taux_horaire=D(taux), devise_taux="USD",
                telephone="+243 99 000 00" + str(len(self.tech) + 10), disponible=True))
        e1 = M.Equipe.objects.create(nom="Équipe mécanique", chef=self.tech[0], description="Véhicules, camions et moteurs")
        e1.membres.set([self.tech[0], self.tech[3], self.tech[4]])
        e2 = M.Equipe.objects.create(nom="Équipe électro-hydraulique", chef=self.tech[2], description="Engins, groupes, pompes")
        e2.membres.set([self.tech[1], self.tech[2]])
        self.equipe = [e1, e2]

    # ------------------------------------------------------------------ plans préventifs
    def plans(self):
        t, a = self.today, self.actifs
        spec = [  # code, nom, fréquence, jours, compteur, dernière réalisation (jours), dernier compteur
            ("VH-001", "Vidange moteur + filtres", "personnalisee", 180, 10000, 120, 76000),
            ("VH-002", "Vidange moteur + filtres", "personnalisee", 180, 10000, 70, 55000),
            ("CM-001", "Révision freins et pneus", "compteur", None, 20000, 200, 190000),
            ("CM-002", "Vidange + graissage châssis", "compteur", None, 15000, 40, 165000),
            ("CM-003", "Contrôle citerne et pompe", "trimestrielle", None, None, 82, None),
            ("EN-001", "Graissage et inspection hydraulique", "compteur", None, 250, 25, 9700),
            ("EN-002", "Vidange moteur et hydraulique", "compteur", None, 500, 60, 6050),
            ("EN-003", "Contrôle du train de roulement", "mensuelle", None, None, 36, None),
            ("GE-001", "Vidange groupe électrogène", "personnalisee", 365, 500, 60, 2800),
            ("GE-002", "Contrôle hebdomadaire des niveaux", "hebdomadaire", None, None, 4, None),
            ("CP-001", "Entretien compresseur (filtres, huile)", "trimestrielle", None, 2000, 20, 14100),
            ("PO-001", "Inspection de la pompe de drainage", "mensuelle", None, None, 33, None),
            ("EN-001", "Inspection annuelle de sécurité", "annuelle", None, None, 300, None),
            ("GE-001", "Contrôle quotidien (démarrage à vide)", "quotidienne", None, None, 0, None),
        ]
        self.plans_objs = []
        for code, nom, freq, jours, cpt, depuis, dernier_cpt in spec:
            p = M.PlanMaintenance.objects.create(
                actif=a[code], nom=nom, frequence=freq, intervalle_jours=jours, intervalle_compteur=cpt, rappel_jours=14,
                derniere_date=t - timedelta(days=depuis), dernier_compteur=D(dernier_cpt) if dernier_cpt is not None else None,
                description="Selon la fiche d'entretien constructeur.")
            self.plans_objs.append(p)

    # ------------------------------------------------------------------ historique 12 mois
    def historique(self):
        rng, t, conv = self.rng, self.today, Convertisseur()
        # taux de change
        for d, v in [(t - timedelta(days=340), "2750"), (t - timedelta(days=200), "2790"), (t - timedelta(days=35), "2830")]:
            M.TauxChange.objects.create(date=d, usd_vers_cdf=D(v), note="Taux de référence interne")
        conv = Convertisseur()
        poids = {"CM-002": 5, "EN-001": 5, "CM-001": 3, "EN-003": 3, "VH-001": 2, "EN-002": 2, "GE-001": 2, "PO-001": 2,
                 "CM-003": 2, "VH-002": 1, "GE-002": 1, "CP-001": 1}
        causes = ["usure", "usure", "hydraulique", "hydraulique", "mecanique", "electrique", "defaut_entretien",
                  "mauvais_usage", "externe", "piece"]
        titres = {"hydraulique": "Fuite hydraulique", "mecanique": "Panne mécanique", "electrique": "Défaut électrique",
                  "usure": "Usure prématurée", "defaut_entretien": "Défaillance (entretien différé)",
                  "mauvais_usage": "Dommage d'utilisation", "externe": "Avarie (poussière / choc)", "piece": "Pièce défectueuse"}
        pieces_par_cause = {"hydraulique": ["JV-45", "FX-12", "HH-46"], "mecanique": ["CR-B58", "FH-100", "JT-CP"],
                            "electrique": ["BT-12V", "AL-80", "DM-24"], "usure": ["PF-220", "DF-300", "PN-315"],
                            "defaut_entretien": ["FH-100", "FA-210", "HM-5W40"], "mauvais_usage": ["PN-265", "PF-220"],
                            "externe": ["FA-210", "PN-315"], "piece": ["FG-330", "AL-80"]}
        evenements = []
        for m in range(12, -1, -1):
            debut_mois = (t.replace(day=1) - timedelta(days=30 * m)).replace(day=1)
            nb = rng.choice([3, 4, 5, 5, 6, 7, 8]) if m else rng.choice([2, 3])
            for _ in range(nb):
                j = min(debut_mois + timedelta(days=rng.randint(0, 27)), t - timedelta(days=6))
                evenements.append((j, "correctif", None))
        for p in self.plans_objs:      # préventifs historiques : on remonte dans le temps depuis la dernière réalisation
            pas = p.intervalle_jours or {"compteur": 120}.get(p.frequence, 90)
            pas = max(pas, 7)
            j = p.derniere_date
            premier = True
            while j > t - timedelta(days=360):
                if not (premier and j >= t - timedelta(days=1)) and not (pas < 20 and (t - j).days > 60):
                    evenements.append((j, "preventif", p))
                premier = False
                j -= timedelta(days=pas)
        evenements.sort(key=lambda e: e[0])
        codes = list(poids)
        poids_l = [poids[c] for c in codes]
        for jour, genre, plan in evenements:
            if jour > t - timedelta(days=1):
                continue
            tech = rng.choice(self.tech)
            devise = rng.choices(["USD", "CDF"], [7, 3])[0]
            if genre == "correctif":
                code = rng.choices(codes, poids_l)[0]
                actif = self.actifs[code]
                cause = rng.choice(causes)
                lourd = code in ("CM-002", "EN-001")
                reparation = rng.uniform(18, 70) if lourd and rng.random() < .5 else rng.uniform(3, 30)
                panne = dt(jour, rng.randint(6, 15), rng.choice([0, 15, 30, 45]))
                fin = panne + timedelta(hours=reparation + rng.uniform(1, 5))
                debut = panne + timedelta(hours=rng.uniform(.5, 4))
                prevue = jour + timedelta(days=rng.randint(1, 4))
                titre = f"{titres[cause]} — {actif.nom}"
                kw = dict(type_ot="correctif", priorite=rng.choice(["normale", "haute", "haute", "urgente"]),
                          date_panne=panne, date_remise_service=fin, cause_panne=cause,
                          diagnostic="Inspection visuelle et essais en charge ; défaut localisé.",
                          actions_correctives="Remplacement des éléments défectueux, essais et remise en service.")
                heures = D(round(min(reparation, rng.uniform(2, 14)), 1))
                pieces_noms = pieces_par_cause[cause]
            else:
                actif, titre = plan.actif, plan.nom
                debut = dt(jour, rng.randint(7, 10))
                fin = debut + timedelta(hours=rng.uniform(2, 7))
                prevue = jour + (timedelta(days=0) if rng.random() < .85 else timedelta(days=-2))
                kw = dict(type_ot="preventif", priorite="normale", plan=plan, date_panne=None)
                heures = D(round((fin - debut).total_seconds() / 3600, 1))
                pieces_noms = ["FH-100", "FA-210", "GR-EP2"] if rng.random() < .8 else []
            taux_usd = tech.taux_horaire
            mo = arrondi(conv.depuis_usd(heures * taux_usd, devise, jour))
            ext = arrondi(conv.depuis_usd(D(rng.choice([60, 120, 250, 400])), devise, jour)) if (genre == "correctif" and rng.random() < .12) else D(0)
            ot = M.OrdreTravail.objects.create(
                actif=actif, titre=titre, description=f"{titre}.", statut="valide", technicien=tech, equipe=None,
                date_creation=jour, date_debut_prevue=jour, date_prevue=prevue, debut_reel=debut, fin_reel=fin,
                date_cloture=fin.astimezone(timezone.get_current_timezone()).date(), duree_heures=heures, devise=devise,
                cout_main_oeuvre=mo, cout_externe=ext, cout_estime=arrondi((mo + ext) * D("1.15")) + D(rng.choice([20, 40])),
                observations="", rapport="Intervention réalisée conformément aux procédures. Équipement remis en service.",
                valide_par=self.u["responsable"], valide_le=fin + timedelta(hours=3), cree_par=self.u["superviseur"], **kw)
            for ref in rng.sample(pieces_noms, k=min(len(pieces_noms), rng.randint(0, 2))) if pieces_noms else []:
                pc = self.pieces[ref]
                M.LignePiece.objects.create(ordre=ot, piece=pc, quantite=rng.randint(1, 2),
                                            prix_unitaire=arrondi(conv.convertir(pc.prix_unitaire, pc.devise, devise, jour)))
            ot.save()
            M.HistoriqueOT.objects.bulk_create([
                M.HistoriqueOT(ordre=ot, date=dt(jour, 7), utilisateur=self.u["superviseur"], nouveau_statut="en_attente", commentaire="Création"),
                M.HistoriqueOT(ordre=ot, date=fin, utilisateur=tech.utilisateur, ancien_statut="en_cours", nouveau_statut="termine"),
                M.HistoriqueOT(ordre=ot, date=fin + timedelta(hours=3), utilisateur=self.u["responsable"], ancien_statut="termine", nouveau_statut="valide")])
            if genre == "preventif" and plan.derniere_date == jour:
                pass
        # évaluations
        for tech in self.tech:
            for _ in range(2):
                M.EvaluationTechnicien.objects.create(technicien=tech, note=rng.choice([3, 4, 4, 5, 5]), evaluateur=self.u["responsable"],
                                                      commentaire=rng.choice(["Travail soigné", "Bonne autonomie", "Rapports à compléter", "Très réactif"]),
                                                      date=self.today - timedelta(days=rng.randint(5, 150)))

    # ------------------------------------------------------------------ dossiers en cours (via les services)
    def en_cours(self):
        t, a, p, rsp, sup = self.today, self.actifs, self.pieces, self.u["responsable"], self.u["superviseur"]
        tech_user = self.u["tech"]

        # 1) Panne déclarée par un technicien -> demande -> ordre -> en cours (workflow complet)
        d = M.DemandeIntervention.objects.create(actif=a["CM-002"], type_demande="panne", priorite="haute", demandeur=tech_user,
                                                 description="Fuite d'huile hydraulique importante au niveau du vérin de benne.",
                                                 date_demande=timezone.now() - timedelta(hours=30))
        changer_statut_demande(d, "soumise", tech_user)
        changer_statut_demande(d, "analysee", sup, "Joint de vérin défaillant ; pièce disponible en stock.")
        changer_statut_demande(d, "approuvee", rsp, "Intervention immédiate.")
        ot = creer_ot_depuis_demande(d, rsp, technicien=self.tech[1], date_prevue=t + timedelta(days=1))
        changer_statut_ot(ot, "en_cours", self.tech[1].utilisateur or rsp)
        ajouter_piece(ot, p["JV-45"], 1, rsp)
        ajouter_piece(ot, p["HH-46"], 1, rsp)
        for i, lib in enumerate(["Dépressuriser et vidanger le circuit", "Déposer le vérin", "Remplacer les joints", "Remonter et tester en charge"]):
            M.TacheOT.objects.create(ordre=ot, libelle=lib, position=i, fait=i < 2)
        ot.cout_estime, ot.cout_main_oeuvre = D("240"), D("45")
        ot.diagnostic = "Joints de tige usés, trace de rayure sur la tige."
        ot.save()
        self.joindre("fuite.png", "Fuite constatée sur le vérin", ordre=ot, categorie="photo")

        # 2) Ordre en retard, affecté
        ot2 = M.OrdreTravail.objects.create(actif=a["EN-001"], titre="Surchauffe moteur pelle hydraulique", type_ot="correctif",
                                            priorite="urgente", statut="approuve", description="Température du liquide de refroidissement élevée.",
                                            date_creation=t - timedelta(days=6), date_prevue=t - timedelta(days=2), cree_par=sup,
                                            date_panne=timezone.now() - timedelta(days=5), cout_estime=D("620"))
        M.HistoriqueOT.objects.create(ordre=ot2, utilisateur=sup, nouveau_statut="approuve", commentaire="Création")
        affecter(ot2, self.tech[0], None, rsp)
        a["EN-001"].statut = "panne"
        a["EN-001"].save(update_fields=["statut"])

        # 3) Préventif planifié, suspendu, terminé en attente de validation
        ot3 = M.OrdreTravail.objects.create(actif=a["GE-001"], titre="Vidange groupe électrogène 100 kVA", type_ot="preventif",
                                            statut="planifie", date_creation=t - timedelta(days=3), date_debut_prevue=t + timedelta(days=4),
                                            date_prevue=t + timedelta(days=4), technicien=self.tech[2], cree_par=sup,
                                            plan=self.plans_objs[8], cout_estime=D("210"))
        M.HistoriqueOT.objects.create(ordre=ot3, utilisateur=sup, nouveau_statut="planifie", commentaire="Planifié")
        ot4 = M.OrdreTravail.objects.create(actif=a["EN-002"], titre="Remplacement pompe hydraulique chargeuse", type_ot="correctif",
                                            priorite="haute", statut="en_attente", date_creation=t - timedelta(days=9), date_prevue=t + timedelta(days=5),
                                            cree_par=sup, date_panne=timezone.now() - timedelta(days=8), cout_estime=D("2100"))
        M.HistoriqueOT.objects.create(ordre=ot4, utilisateur=sup, nouveau_statut="en_attente", commentaire="Création")
        for statut, user in (("approuve", rsp), ("affecte", rsp), ("en_cours", rsp), ("suspendu", rsp)):
            if statut == "affecte":
                affecter(ot4, self.tech[1], None, rsp)
            else:
                changer_statut_ot(ot4, statut, user, "En attente de la pièce (commande en cours)" if statut == "suspendu" else "")
        a["EN-002"].statut = "panne"
        a["EN-002"].save(update_fields=["statut"])

        ot5 = M.OrdreTravail.objects.create(actif=a["VH-002"], titre="Remplacement plaquettes et disques avant", type_ot="correctif",
                                            priorite="normale", statut="en_attente", date_creation=t - timedelta(days=4), date_prevue=t - timedelta(days=1),
                                            cree_par=sup, date_panne=timezone.now() - timedelta(days=3), technicien=self.tech[0])
        M.HistoriqueOT.objects.create(ordre=ot5, utilisateur=sup, nouveau_statut="en_attente", commentaire="Création")
        changer_statut_ot(ot5, "en_cours", rsp)
        ajouter_piece(ot5, p["PF-220"], 1, rsp)
        ajouter_piece(ot5, p["DF-300"], 1, rsp)
        ot5.duree_heures, ot5.compteur_intervention = D("4.5"), a["VH-002"].compteur
        ot5.cause_panne, ot5.diagnostic, ot5.actions_correctives = "usure", "Garnitures usées à la limite.", "Remplacement des plaquettes et disques."
        ot5.save()
        changer_statut_ot(ot5, "termine", self.tech[0].utilisateur or rsp)

        # 4) Autres demandes à différents stades
        d2 = M.DemandeIntervention.objects.create(actif=a["GE-002"], type_demande="anomalie", priorite="normale", demandeur=tech_user,
                                                  description="Bruit anormal au démarrage, vibrations en charge.")
        changer_statut_demande(d2, "soumise", tech_user)
        d3 = M.DemandeIntervention.objects.create(actif=a["CP-001"], type_demande="entretien", priorite="basse", demandeur=self.u["magasinier"],
                                                  description="Fuite d'air sur un raccord du réseau d'atelier.")
        changer_statut_demande(d3, "soumise", self.u["magasinier"])
        changer_statut_demande(d3, "analysee", sup, "Raccord à resserrer ou à remplacer.")
        M.DemandeIntervention.objects.create(actif=a["VH-001"], type_demande="anomalie", priorite="normale", demandeur=tech_user,
                                             description="Voyant moteur allumé par intermittence.")
        d5 = M.DemandeIntervention.objects.create(actif=a["PO-001"], type_demande="entretien", priorite="basse", demandeur=tech_user,
                                                  description="Repeindre le carter de la pompe.")
        changer_statut_demande(d5, "soumise", tech_user)
        changer_statut_demande(d5, "rejetee", rsp, "Non prioritaire : à traiter lors de la prochaine révision.")
        d6 = M.DemandeIntervention.objects.create(actif=a["CM-003"], type_demande="securite", priorite="haute", demandeur=self.u["magasinier"],
                                                  description="Gyrophare et feux de recul hors service.")
        changer_statut_demande(d6, "soumise", self.u["magasinier"])
        changer_statut_demande(d6, "analysee", sup, "Faisceau à vérifier.")
        changer_statut_demande(d6, "approuvee", rsp, "Sécurité : traiter en priorité.")

        self.joindre("pickup.png", "Vue d'ensemble du pick-up", actif=a["VH-001"], categorie="photo")

        # un mouvement de transfert et un inventaire pour peupler l'historique du magasin
        enregistrer_mouvement(p["GR-EP2"], "transfert", 0, self.u["magasinier"], emplacement_dest="Rayon B1", motif="Réorganisation du magasin")

    def joindre(self, fichier, legende, categorie="photo", **cible):
        chemin = os.path.join(os.path.dirname(__file__), "..", "..", "demo_assets", fichier)
        if os.path.exists(chemin):
            with open(chemin, "rb") as fh:
                pj = M.PieceJointe(legende=legende, nom_original=fichier, categorie=categorie,
                                   ajoute_par=self.u["responsable"], **cible)
                pj.fichier.save(fichier, File(fh), save=True)

    # ------------------------------------------------------------------ achats
    def achats(self):
        t, f, p = self.today, self.four, self.pieces
        ach, mag, dr = self.u["acheteur"], self.u["magasinier"], self.u["directeur"]

        # DA soumise (à valider)
        da1 = M.DemandeAchat.objects.create(demandeur=mag, departement=self.dep["Atelier central"], urgence="urgente", statut="soumise",
                                            justification="Stock de filtres à gasoil sous le minimum.", date_demande=t - timedelta(days=2))
        for ref, q in [("FG-330", 12), ("FH-100", 10)]:
            M.LigneDemandeAchat.objects.create(demande=da1, piece=p[ref], designation=p[ref].nom, quantite=q, prix_estime=p[ref].prix_unitaire)
        # DA validée -> BC reçu partiellement
        da2 = M.DemandeAchat.objects.create(demandeur=self.u["superviseur"], departement=self.dep["Exploitation minière"], statut="commandee",
                                            justification="Réapprovisionnement lubrifiants.", date_demande=t - timedelta(days=22),
                                            valide_par=dr, valide_le=timezone.now() - timedelta(days=20))
        bc1 = M.BonCommande.objects.create(fournisseur=f["Lubrifiants du Sud"], demande=da2, statut="partiel", date_commande=t - timedelta(days=19),
                                           livraison_prevue=t - timedelta(days=5), cree_par=ach, valide_par=dr, valide_le=timezone.now() - timedelta(days=19))
        l1 = M.LigneBonCommande.objects.create(bon=bc1, piece=p["HM-5W40"], designation=p["HM-5W40"].nom, quantite=10, prix_unitaire=D("92"), quantite_recue=6)
        M.LigneBonCommande.objects.create(bon=bc1, piece=p["HH-46"], designation=p["HH-46"].nom, quantite=6, prix_unitaire=D("85"), quantite_recue=0)
        rec = M.Reception.objects.create(bon=bc1, recu_par=mag, date=t - timedelta(days=8), notes="BL n° 4471 — livraison partielle")
        M.LigneReception.objects.create(reception=rec, ligne_bon=l1, quantite=6)
        enregistrer_mouvement(p["HM-5W40"], "entree", 6, mag, reception=rec, reference=bc1.numero, motif=f"Réception {rec.numero}")
        for ref, q in [("HM-5W40", 10), ("HH-46", 6)]:
            M.LigneDemandeAchat.objects.create(demande=da2, piece=p[ref], designation=p[ref].nom, quantite=q, prix_estime=p[ref].prix_unitaire)
        # BC reçu + facture payée
        bc2 = M.BonCommande.objects.create(fournisseur=f["Katanga Pièces Auto SARL"], statut="recu", date_commande=t - timedelta(days=45),
                                           cree_par=ach, valide_par=dr, valide_le=timezone.now() - timedelta(days=45))
        l2 = M.LigneBonCommande.objects.create(bon=bc2, piece=p["PF-220"], designation=p["PF-220"].nom, quantite=6, prix_unitaire=D("60"), quantite_recue=6)
        rec2 = M.Reception.objects.create(bon=bc2, recu_par=mag, date=t - timedelta(days=38))
        M.LigneReception.objects.create(reception=rec2, ligne_bon=l2, quantite=6)
        enregistrer_mouvement(p["PF-220"], "entree", 6, mag, reception=rec2, reference=bc2.numero, motif=f"Réception {rec2.numero}")
        M.FactureFournisseur.objects.create(bon=bc2, fournisseur=f["Katanga Pièces Auto SARL"], numero_facture="FAC-2026-0412", montant=D("360"),
                                            date_facture=t - timedelta(days=37), echeance=t - timedelta(days=7), statut="payee",
                                            date_paiement=t - timedelta(days=12), cree_par=ach)
        M.FactureFournisseur.objects.create(bon=bc1, fournisseur=f["Lubrifiants du Sud"], numero_facture="LS-8891", montant=D("552"),
                                            date_facture=t - timedelta(days=7), echeance=t + timedelta(days=14), statut="a_payer", cree_par=ach)
        # BC à valider
        bc3 = M.BonCommande.objects.create(fournisseur=f["Hydro Services Congo"], statut="a_valider", date_commande=t - timedelta(days=1), cree_par=ach)
        M.LigneBonCommande.objects.create(bon=bc3, piece=p["PH-90"], designation=p["PH-90"].nom, quantite=1, prix_unitaire=D("1850"))

    # ------------------------------------------------------------------ finance
    def finance(self):
        an = self.today.year
        M.Budget.objects.create(annee=an, departement=None, montant=D("52000"), devise="USD", notes="Budget global de maintenance")
        for nom, mt in [("Exploitation minière", 21000), ("Transport & logistique", 18000), ("Énergie & utilités", 7000), ("Atelier central", 3000)]:
            M.Budget.objects.create(annee=an, departement=self.dep[nom], montant=D(mt), devise="USD")
