"""Les 7 rapports du cahier des charges. Chaque fonction renvoie un `Rapport` (affichage, PDF, Excel, CSV)."""
from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from ..models import (Actif, Budget, OrdreTravail, Piece, PlanMaintenance)
from . import kpi
from .devises import Convertisseur
from .exports import Rapport, Section

ZERO = Decimal(0)


def _sous_titre(debut, fin):
    return f"Période du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"


def rapport_interventions(debut, fin):
    conv = Convertisseur()
    ots = OrdreTravail.objects.filter(date_creation__range=(debut, fin)).exclude(statut="annule") \
        .select_related("actif", "technicien")
    lignes, total, terminees, retard = [], ZERO, 0, 0
    for o in ots:
        cout = conv.en_usd(o.cout_total, o.devise, o.date_cloture)
        total += cout if o.statut in OrdreTravail.TERMINES else ZERO
        terminees += o.statut in OrdreTravail.TERMINES
        retard += bool(o.en_retard)
        lignes.append([o.numero, o.actif.code, o.titre, o.get_type_ot_display(), o.get_priorite_display(),
                       o.get_statut_display(), o.technicien.nom if o.technicien else "", o.date_creation,
                       o.date_prevue, o.date_cloture, o.duree_heures, cout])
    return Rapport("interventions", "Rapport des interventions", _sous_titre(debut, fin),
                   [("Interventions", len(lignes)), ("Terminées / validées", terminees), ("En retard", retard),
                    ("Coût des interventions terminées (USD)", total)],
                   [Section("Interventions", ["N°", "Équipement", "Titre", "Type", "Priorité", "Statut", "Technicien",
                                              "Créée le", "Prévue le", "Clôturée le", "Durée (h)", "Coût (USD)"], lignes)])


def rapport_pannes(debut, fin):
    conv = Convertisseur()
    now = timezone.now()
    ots = [o for o in OrdreTravail.objects.filter(type_ot="correctif").exclude(statut="annule")
           .select_related("actif", "technicien") if debut <= kpi.date_panne(o) <= fin]
    lignes, arret_tot, reps, causes = [], ZERO, [], defaultdict(int)
    for o in sorted(ots, key=kpi.date_panne):
        a, r = kpi.arret_h(o, now), kpi.temps_reparation_h(o)
        arret_tot += a
        if r is not None:
            reps.append(r)
        causes[o.get_cause_panne_display() or "Non renseignée"] += 1
        lignes.append([kpi.date_panne(o), o.actif.code, o.actif.nom, o.numero, o.get_cause_panne_display(),
                       o.diagnostic[:120], o.actions_correctives[:120], a, r, conv.en_usd(o.cout_total, o.devise, o.date_cloture)])
    resume = [("Nombre de pannes", len(ots)), ("Durée totale d'arrêt (h)", arret_tot),
              ("MTTR – temps moyen de réparation (h)", (sum(reps, ZERO) / len(reps)) if reps else None)]
    sections = [Section("Pannes", ["Date", "Équipement", "Désignation", "OT", "Cause", "Diagnostic",
                                   "Actions correctives", "Arrêt (h)", "Réparation (h)", "Coût (USD)"], lignes),
                Section("Analyse des causes de panne", ["Cause", "Nombre", "Part (%)"],
                        [[c, n, Decimal(n) / len(ots) * 100] for c, n in sorted(causes.items(), key=lambda x: -x[1])]
                        if ots else [])]
    return Rapport("pannes", "Rapport des pannes", _sous_titre(debut, fin), resume, sections)


def rapport_equipements(debut, fin):
    conv = Convertisseur()
    actifs = Actif.objects.select_related("categorie", "departement", "site", "fournisseur")
    lignes = [[a.code, a.nom, a.get_type_actif_display(), a.categorie, a.departement, a.site, a.marque, a.modele,
               a.get_statut_display(), a.get_criticite_display(), a.garantie_fin,
               f"{a.compteur:.0f} {a.unite}".strip(), a.cout_maintenance_total] for a in actifs]
    par_statut = defaultdict(int)
    for a in actifs:
        par_statut[a.get_statut_display()] += 1
    return Rapport("equipements", "Rapport des équipements", f"État du parc au {timezone.localdate():%d/%m/%Y}",
                   [("Nombre d'équipements", len(lignes))] + [(k, v) for k, v in par_statut.items()],
                   [Section("Équipements", ["Code", "Désignation", "Type", "Catégorie", "Département", "Localisation",
                                            "Marque", "Modèle", "État", "Criticité", "Fin de garantie", "Compteur",
                                            "Coût maintenance (USD)"], lignes)])


def rapport_depenses(debut, fin):
    conv = Convertisseur()
    mois_dict, tot = defaultdict(lambda: {"mo": ZERO, "pieces": ZERO, "ext": ZERO}), ZERO
    par_dep = defaultdict(lambda: ZERO)
    for o in OrdreTravail.objects.filter(statut__in=OrdreTravail.TERMINES, date_cloture__range=(debut, fin)) \
            .select_related("actif__departement"):
        d = o.date_cloture
        m = mois_dict[(d.year, d.month)]
        m["mo"] += conv.en_usd(o.cout_main_oeuvre, o.devise, d)
        m["pieces"] += conv.en_usd(o.cout_pieces, o.devise, d)
        m["ext"] += conv.en_usd(o.cout_externe, o.devise, d)
        c = conv.en_usd(o.cout_total, o.devise, d)
        tot += c
        par_dep[str(o.actif.departement) if o.actif.departement else "Sans département"] += c
    lignes = [[f"{kpi.MOIS_FR[m - 1]} {a}", v["mo"], v["pieces"], v["ext"], v["mo"] + v["pieces"] + v["ext"]]
              for (a, m), v in sorted(mois_dict.items())]
    budget = kpi.budget_annuel_usd(fin.year, conv) if debut.year == fin.year else None
    resume = [("Dépenses de la période (USD)", tot)]
    if budget:
        resume += [("Budget annuel prévu (USD)", budget), ("Écart budget − dépenses (USD)", budget - tot)]
    return Rapport("depenses", "Rapport des dépenses de maintenance", _sous_titre(debut, fin) + " – montants en USD", resume,
                   [Section("Dépenses par mois", ["Mois", "Main-d'œuvre", "Pièces", "Sous-traitance", "Total"], lignes),
                    Section("Dépenses par département", ["Département", "Total (USD)"],
                            [[k, v] for k, v in sorted(par_dep.items(), key=lambda x: -x[1])])])


def rapport_stocks(debut, fin):
    conv = Convertisseur()
    lignes, valeur, bas = [], ZERO, 0
    for p in Piece.objects.select_related("categorie", "fournisseur"):
        v = conv.en_usd(p.prix_unitaire * max(p.quantite, 0), p.devise)
        valeur += v
        etat = "Rupture" if p.quantite <= 0 else ("Stock bas" if p.stock_bas else ("Sur-stock" if p.sur_stock else "OK"))
        bas += etat in ("Rupture", "Stock bas")
        lignes.append([p.reference, p.nom, p.categorie, p.quantite, p.get_unite_display(), p.seuil_alerte,
                       p.stock_max or None, p.prix_unitaire, p.devise, v, p.emplacement, etat])
    return Rapport("stocks", "Rapport des stocks", f"Inventaire au {timezone.localdate():%d/%m/%Y}",
                   [("Références", len(lignes)), ("Valeur du stock (USD)", valeur), ("Pièces à réapprovisionner", bas)],
                   [Section("Stock", ["Référence", "Désignation", "Catégorie", "Quantité", "Unité", "Min.", "Max.",
                                      "Prix unitaire", "Devise", "Valeur (USD)", "Emplacement", "État"], lignes)])


def rapport_preventif(debut, fin):
    plans = list(PlanMaintenance.objects.select_related("actif"))
    etat_lib = {"retard": "En retard", "bientot": "Bientôt", "ok": "À jour"}
    lignes = [[p.actif.code, p.actif.nom, p.nom, p.get_frequence_display(), p.derniere_date, p.prochaine_date,
               p.prochain_compteur, etat_lib[p.etat]] for p in plans]
    inter = kpi.kpi_interventions(debut, fin)
    histo = [[o.date_cloture, o.actif.code, o.titre, o.numero, o.duree_heures]
             for o in OrdreTravail.objects.filter(type_ot="preventif", statut__in=OrdreTravail.TERMINES,
                                                  date_cloture__range=(debut, fin)).select_related("actif")]
    return Rapport("preventif", "Rapport de maintenance préventive", _sous_titre(debut, fin),
                   [("Plans actifs", len(plans)), ("En retard", sum(1 for p in plans if p.etat == "retard")),
                    ("Préventifs planifiés (période)", inter["preventifs"]),
                    ("Préventifs réalisés", inter["preventifs_realises"]),
                    ("Taux de maintenance préventive (%)", inter["taux_preventif"]),
                    ("Respect du planning (%)", inter["respect_planning"])],
                   [Section("Plans et échéances", ["Équipement", "Désignation", "Tâche", "Fréquence", "Dernière",
                                                    "Prochaine échéance", "Prochain compteur", "État"], lignes),
                    Section("Historique des maintenances préventives", ["Date", "Équipement", "Tâche", "OT", "Durée (h)"],
                            histo)])


def rapport_performance(debut, fin):
    lignes, glob = kpi.kpi_equipements(debut, fin)
    inter = kpi.kpi_interventions(debut, fin)
    perf = kpi.performance_techniciens(debut, fin)
    return Rapport("performance", "Rapport de performance", _sous_titre(debut, fin),
                   [("Disponibilité globale (%)", glob["dispo"]), ("MTBF (h)", glob["mtbf"]), ("MTTR (h)", glob["mttr"]),
                    ("Nombre de pannes", glob["pannes"]), ("Taux de maintenance préventive (%)", inter["taux_preventif"]),
                    ("Taux de maintenance corrective (%)", inter["taux_correctif"]),
                    ("Respect du planning (%)", inter["respect_planning"]), ("Coût total (USD)", glob["cout"])],
                   [Section("Indicateurs par équipement",
                            ["Équipement", "Désignation", "Pannes", "Temps requis (h)", "Arrêt (h)", "Disponibilité (%)",
                             "MTBF (h)", "MTTR (h)", "Coût (USD)"],
                            [[l["actif"].code, l["actif"].nom, l["pannes"], l["requis"], l["arret"], l["dispo"],
                              l["mtbf"], l["mttr"], l["cout"]] for l in lignes]),
                    Section("Performance des techniciens",
                            ["Technicien", "Interventions terminées", "En cours", "Heures", "Ponctualité (%)", "Note moyenne"],
                            [[p["technicien"].nom, p["terminees"], p["en_cours"], p["heures"], p["ponctualite"], p["note"]]
                             for p in perf])])


RAPPORTS = {
    "interventions": ("Interventions", "Liste, statuts, délais et coûts des interventions", rapport_interventions),
    "pannes": ("Pannes", "Pannes, durées d'arrêt, causes et MTTR", rapport_pannes),
    "equipements": ("Équipements", "État du parc, criticité, garantie et coûts", rapport_equipements),
    "depenses": ("Dépenses", "Dépenses mensuelles, par département, budget", rapport_depenses),
    "stocks": ("Stocks", "Inventaire valorisé et alertes de réapprovisionnement", rapport_stocks),
    "preventif": ("Maintenance préventive", "Plans, échéances, retards et réalisation", rapport_preventif),
    "performance": ("Performance", "Disponibilité, MTBF, MTTR, techniciens", rapport_performance),
}
