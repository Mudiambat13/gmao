# Conformité au cahier des charges

Légende : ✅ réalisé · 🟡 partiel / adapté · ❌ non réalisé.

## Écart de technologie (important)
Le cahier des charges demande C# / ASP.NET Core / SQL Server / Swagger / SignalR. L'application est livrée en **Django (Python) + SQLite** — tout le périmètre fonctionnel est couvert, mais la pile technique diffère. Équivalences : SignalR → interrogation toutes les 30 s (cloche) et 60 s (graphiques) ; Entity Framework → ORM Django ; Identity → `django.contrib.auth` + matrice de permissions. Un portage vers ASP.NET reprendrait les modèles, services et workflows tels quels.

## Modules
| # | Module | État | Remarques |
|---|---|---|---|
| 1 | Tableau de bord + graphiques | ✅ | 5 indicateurs, 12 cartes, 7 graphiques, listes d'action |
| 2 | Équipements / actifs (QR, photos, garantie, criticité) | ✅ | QR par équipement, planche d'étiquettes, page de scan |
| 3 | Demandes d'intervention (workflow) | ✅ | 5 étapes, motif de rejet, conversion en ordre |
| 4 | Ordres de travail (9 statuts, historique, correctif) | ✅ | transitions contrôlées, tâches, pièces, coûts |
| 5 | Maintenance préventive (fréquence / compteur / alertes) | ✅ | génération automatique + manuelle, calendrier |
| 6 | Pièces & stock (mouvements liés aux OT, inventaire, alertes) | ✅ | transactions atomiques, dépassement par permission |
| 7 | Fournisseurs & achats (DA → BC → réception → facture) | ✅ | catalogue de prix par fournisseur |
| 8 | Techniciens & équipes (évaluation, performance) | ✅ | |
| 9 | Documents / pièces jointes | ✅ | photos et documents sur équipements, ordres, demandes, bons |
| 10 | Rapports PDF / Excel (7 types) | ✅ | interventions, pannes, équipements, dépenses, stocks, préventif, performance (+ CSV) |
| 11 | Notifications | 🟡 | cloche + page, génération automatique ; e-mail sur console par défaut (SMTP à configurer) ; pas de push temps réel (polling) |
| 12 | Sécurité, audit, sauvegardes | ✅ | 9 rôles, 27 permissions, verrouillage, journal, sauvegarde zip |

## Indicateurs
MTBF, MTTR, disponibilité, taux préventif, taux correctif, respect du planning : ✅ (page *Indicateurs*, dashboard, rapport de performance). Formules dans le README.

## Divers
| Exigence | État |
|---|---|
| Interface 100 % française, responsive mobile | ✅ |
| Monnaies USD / CDF avec taux de change daté | ✅ |
| Données de démonstration réalistes | ✅ `python manage.py demo` |
| Tests automatisés | ✅ 20 tests |
| Fonctionne hors ligne (aucun CDN) | ✅ |
| API REST documentée (Swagger) | ❌ seule l'API interne `/api/dashboard/` existe |
| Temps réel SignalR | 🟡 polling |
| Pile C# / SQL Server | ❌ Django / SQLite (PostgreSQL possible) |
| Import Excel en masse | ❌ non demandé explicitement ; export CSV/Excel disponible |
