# MaintPro — GMAO (gestion de maintenance assistée par ordinateur)

Application web en **français** pour gérer la maintenance des équipements, engins, véhicules et autres actifs : demandes de panne, ordres de travail, maintenance préventive, pièces de rechange, achats, techniciens, coûts (USD / CDF), indicateurs (MTBF, MTTR, disponibilité…), rapports PDF/Excel, QR codes, audit et sauvegardes.

![Tableau de bord](docs/screenshots/01-tableau-de-bord.png)

> **Stack** : Django 6 / Python 3.13, SQLite (PostgreSQL possible), HTML rendu côté serveur, Chart.js et icônes Feather embarqués (fonctionne **hors ligne**). Le cahier des charges évoquait C# / ASP.NET / SQL Server ; l'application a été réalisée en Django — voir [docs/CONFORMITE.md](docs/CONFORMITE.md) pour le détail point par point.

## Démarrage rapide

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py demo            # 12 mois de données réalistes (optionnel)
python manage.py runserver
```
Ouvrir <http://127.0.0.1:8000>.

## Installation PWA

MaintPro peut être installée depuis un navigateur compatible avec les applications web. Lancez le serveur, ouvrez l'application sur `http://127.0.0.1:8000` (ou en HTTPS en production), puis utilisez **Installer l'application** dans l'interface ou la commande d'installation du navigateur. Sur iPhone/iPad, utilisez **Partager → Sur l'écran d'accueil** dans Safari.

Le service worker conserve les ressources statiques et affiche une page hors connexion si le serveur est inaccessible. Les écrans, données métier et modifications nécessitent toujours une connexion au serveur : ils ne sont pas enregistrés hors ligne.

| Compte | Mot de passe | Rôle |
|---|---|---|
| `admin` | `admin1234` | Super administrateur |
| `directeur`, `responsable`, `superviseur`, `tech`, `magasinier`, `acheteur`, `auditeur` | `demo12345` | un compte par rôle |

Sans `demo` : `python manage.py createsuperuser`. `python manage.py demo --reset` recharge les données de démonstration.
Tests : `python manage.py test maintenance` (26 tests). Sauvegarde : `python manage.py sauvegarde` (ou page *Sauvegardes*).

## Modules

| Module | Contenu |
|---|---|
| Tableau de bord | 5 indicateurs clés + jauge de disponibilité, 12 cartes, 7 graphiques (pannes & MTTR, préventif/correctif, dépenses vs budget, état du parc, coût par équipement, disponibilité, performance des techniciens), listes d'action, rafraîchissement automatique |
| Équipements | Fiche complète (série, immatriculation, criticité, garantie, compteur km/heures, fournisseur), photos et documents, **QR code** + planche d'étiquettes, page de scan mobile |
| Demandes d'intervention | Créée → soumise → analysée → approuvée / rejetée → convertie en ordre |
| Ordres de travail | 9 statuts (en attente, approuvé, planifié, affecté, en cours, suspendu, terminé, validé, annulé), tâches, pièces sorties du stock, panne/diagnostic/cause (correctif), historique, coûts estimé/réel |
| Maintenance préventive | Plans par fréquence (quotidienne → annuelle), par jours ou par compteur, rappels, **génération automatique des ordres**, calendrier mensuel |
| Pièces & stock | Entrées, sorties liées aux ordres, transferts, inventaire physique avec écarts, seuils d'alerte, surstock, refus des sorties supérieures au stock |
| Achats | Fournisseurs + catalogue de prix → demande d'achat → validation → bon de commande → réception (entrée en stock) → facture / paiement |
| Techniciens & équipes | Compétences, taux horaire, disponibilité, performance (ponctualité, heures), évaluations |
| Finance | Budgets par département, dépenses réelles, **taux de change USD/CDF** daté |
| Indicateurs & rapports | MTBF, MTTR, disponibilité, taux préventif / correctif, respect du planning ; 7 rapports exportables en PDF, Excel, CSV |
| Administration | Utilisateurs, **9 rôles** + matrice de permissions modifiable, journal d'audit, sauvegardes, paramètres, notifications |

## Les 9 rôles

| Rôle | Principales capacités |
|---|---|
| Super administrateur | Tout, droits fixes |
| Administrateur | Tout sauf droits fixes du super administrateur ; gère utilisateurs, rôles, paramètres, sauvegardes |
| Directeur | Consultation complète, rapports/coûts, validation des achats et des ordres, budgets |
| Responsable maintenance | Gère équipements, plans, ordres, demandes, techniciens, stock, achats ; valide les interventions |
| Superviseur | Crée / planifie / affecte les ordres, traite les demandes, évalue les techniciens |
| Technicien | Déclare une panne, exécute **ses** ordres (tâches, pièces, compte rendu), relevés de compteur |
| Magasinier | Mouvements de stock, inventaire, catalogue de pièces, réceptions |
| Acheteur | Fournisseurs, demandes d'achat, bons de commande, factures |
| Lecteur / Auditeur | Consultation, rapports et journal d'audit — aucune modification |

La matrice complète (27 permissions) est consultable et modifiable dans *Rôles & permissions* ; elle est appliquée côté serveur sur chaque vue et masque les boutons correspondants.

## Indicateurs

- **Disponibilité** = (heures requises − heures d'arrêt) / heures requises × 100 (heures requises/jour paramétrables)
- **MTBF** = (heures requises − arrêts) / nombre de pannes — **MTTR** = temps de réparation cumulé / nombre de pannes
- **Taux préventif / correctif** = part de chaque type dans les interventions ; **respect du planning** = interventions terminées à la date prévue ou avant

## Sécurité

Authentification Django, mots de passe validés, verrouillage après 5 échecs de connexion (15 min), sessions fermables par l'administrateur, CSRF, contrôle d'accès par permission sur chaque vue, téléchargement des fichiers joints contrôlé (types et taille 10 Mo), journal d'audit (qui / quoi / quand / IP).

## Captures d'écran

| | |
|---|---|
| ![KPI](docs/screenshots/02-indicateurs-kpi.png) **Indicateurs** | ![Équipement](docs/screenshots/04-fiche-equipement.png) **Fiche équipement + QR code** |
| ![OT](docs/screenshots/06-ordre-detail.png) **Ordre de travail** (workflow, pièces, photos) | ![Calendrier](docs/screenshots/08-calendrier.png) **Calendrier** |
| ![Stock](docs/screenshots/09-pieces-stock.png) **Pièces & stock** | ![BC](docs/screenshots/10-bon-de-commande.png) **Bon de commande** |
| ![Budgets](docs/screenshots/12-budgets.png) **Budgets & coûts** | ![Rapport](docs/screenshots/14-rapport-pannes.png) **Rapport des pannes** |
| ![Permissions](docs/screenshots/17-permissions.png) **Matrice des rôles** | ![Technicien](docs/screenshots/19-vue-technicien.png) **Vue technicien** |
| ![Mobile](docs/screenshots/20-mobile-dashboard.png) **Mobile** | ![Scan](docs/screenshots/21-mobile-scan-qr.png) **Scan d'un QR code** |

Autres écrans : [connexion](docs/screenshots/00-connexion.png), [équipements](docs/screenshots/03-equipements.png), [ordres](docs/screenshots/05-ordres-de-travail.png), [préventif](docs/screenshots/07-maintenance-preventive.png), [techniciens](docs/screenshots/11-techniciens.png), [rapports](docs/screenshots/13-rapports.png), [étiquettes QR](docs/screenshots/15-etiquettes-qr.png), [utilisateurs](docs/screenshots/16-utilisateurs.png), [audit](docs/screenshots/18-audit.png).

## Structure

```
config/                 réglages Django
maintenance/models/     34 modèles (core, ordres, stock, achats, équipes, finance, documents, sécurité)
maintenance/services/   logique métier : KPI, stock, ordres, devises, alertes, rapports, exports, QR, sauvegarde
maintenance/views/      vues par domaine ; roles.py = matrice de permissions
maintenance/templates/  interface ; static/ = CSS, JS, Chart.js et icônes locaux
maintenance/tests/      tests automatisés
```

## Production

variables `GMAO_SECRET_KEY`, `GMAO_DEBUG=0` (défaut ; `GMAO_DEBUG=1` seulement en développement), `GMAO_ADMIN_URL` (admin Django masqué tant qu'il n'est pas défini), `GMAO_ALLOWED_HOSTS`, serveur WSGI (gunicorn/waitress) derrière HTTPS, PostgreSQL recommandé au-delà de quelques utilisateurs simultanés, tâche planifiée nocturne `python manage.py sauvegarde`. Les e-mails sortent sur la console par défaut ; configurer un serveur SMTP pour les envoyer réellement.
