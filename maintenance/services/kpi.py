"""Indicateurs de performance (KPI) et données du tableau de bord.

Formules (documentées aussi dans docs/KPI.md et dans l'écran « Indicateurs ») :

- Temps requis        = heures requises par jour × nombre de jours de la période (depuis la mise en service).
- Temps d'arrêt       = somme des durées d'arrêt des pannes (début de panne → remise en service).
- Disponibilité (%)   = (temps requis − temps d'arrêt) / temps requis × 100.
- MTBF (h)            = temps de fonctionnement (requis − arrêt) / nombre de pannes.
- MTTR (h)            = moyenne des durées de réparation des interventions correctives.
- Taux préventif (%)  = préventifs réalisés / préventifs planifiés (dans la période) × 100.
- Taux correctif (%)  = interventions correctives / total des interventions × 100.
- Respect du planning = ordres terminés au plus tard à la date prévue / ordres terminés ayant une date prévue.
- Coût par équipement = main-d'œuvre + pièces + sous-traitance des ordres terminés/validés, converti en USD.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import F
from django.utils import timezone

from ..models import (Actif, Budget, DemandeIntervention, EvaluationTechnicien, OrdreTravail, Parametre, Piece,
                      PlanMaintenance, Technicien)
from .devises import Convertisseur

ZERO = Decimal(0)
MOIS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def f(x, nd=1):
    """Decimal → float arrondi (None conservé) pour le JSON."""
    return None if x is None else round(float(x), nd)


def periode_annee(annee=None):
    annee = annee or timezone.localdate().year
    fin = min(date(annee, 12, 31), timezone.localdate()) if annee == timezone.localdate().year else date(annee, 12, 31)
    return date(annee, 1, 1), fin


def date_panne(ot):
    return ot.date_panne.astimezone(timezone.get_current_timezone()).date() if ot.date_panne else ot.date_creation


def temps_reparation_h(ot):
    if ot.duree_heures and ot.duree_heures > 0:
        return Decimal(ot.duree_heures)
    if ot.debut_reel and ot.fin_reel:
        return max(ZERO, Decimal((ot.fin_reel - ot.debut_reel).total_seconds()) / 3600)
    return None


def arret_h(ot, now=None):
    """Durée d'arrêt de l'équipement causée par un correctif (heures)."""
    now = now or timezone.now()
    if ot.date_panne:
        fin = ot.date_remise_service or ot.fin_reel or (now if ot.statut in OrdreTravail.OUVERTS else None)
        if fin:
            return max(ZERO, Decimal((fin - ot.date_panne).total_seconds()) / 3600)
    return temps_reparation_h(ot) or ZERO


def mois_glissants(fin, n=12):
    out, a, m = [], fin.year, fin.month
    for _ in range(n):
        out.append((a, m))
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    return out[::-1]


def _libelle(am):
    return f"{MOIS_FR[am[1] - 1]} {str(am[0])[2:]}"


def kpi_equipements(debut, fin, departement=None):
    """Indicateurs par équipement + totaux globaux sur la période [debut, fin]."""
    now = timezone.now()
    heures_jour = Decimal(Parametre.get().heures_requises_jour)
    conv = Convertisseur()
    actifs = Actif.objects.exclude(statut="reforme").select_related("departement")
    if departement:
        actifs = actifs.filter(departement=departement)
    ids = list(actifs.values_list("id", flat=True))
    ots = list(OrdreTravail.objects.exclude(statut="annule").filter(actif_id__in=ids))

    correctifs = defaultdict(list)
    couts = defaultdict(lambda: ZERO)
    for ot in ots:
        if ot.type_ot == "correctif" and debut <= date_panne(ot) <= fin:
            correctifs[ot.actif_id].append(ot)
        if ot.statut in OrdreTravail.TERMINES and ot.date_cloture and debut <= ot.date_cloture <= fin:
            couts[ot.actif_id] += conv.en_usd(ot.cout_total, ot.devise, ot.date_cloture)

    lignes, tot_requis, tot_arret, tot_pannes, reparations = [], ZERO, ZERO, 0, []
    for a in actifs:
        depart = max(debut, a.date_mise_service or a.date_acquisition or debut)
        jours = max(0, (fin - depart).days + 1)
        requis = heures_jour * jours
        cs = correctifs.get(a.id, [])
        arret = min(requis, sum((arret_h(o, now) for o in cs), ZERO))
        reps = [r for r in (temps_reparation_h(o) for o in cs) if r is not None]
        fonctionnement = requis - arret
        lignes.append({
            "actif": a, "pannes": len(cs), "requis": requis, "arret": arret,
            "dispo": (fonctionnement / requis * 100) if requis else None,
            "mtbf": (fonctionnement / len(cs)) if cs else None,
            "mttr": (sum(reps, ZERO) / len(reps)) if reps else None,
            "cout": couts.get(a.id, ZERO),
        })
        tot_requis += requis
        tot_arret += arret
        tot_pannes += len(cs)
        reparations += reps

    fonct = tot_requis - tot_arret
    globaux = {
        "pannes": tot_pannes, "requis": tot_requis, "arret": tot_arret,
        "dispo": (fonct / tot_requis * 100) if tot_requis else None,
        "mtbf": (fonct / tot_pannes) if tot_pannes else None,
        "mttr": (sum(reparations, ZERO) / len(reparations)) if reparations else None,
        "cout": sum(couts.values(), ZERO),
    }
    return lignes, globaux


def kpi_interventions(debut, fin, departement=None):
    """Taux préventif/correctif, respect du planning et répartition."""
    qs = OrdreTravail.objects.exclude(statut="annule")
    if departement:
        qs = qs.filter(actif__departement=departement)
    ots = list(qs)

    def dans(d):
        return d is not None and debut <= d <= fin

    periode = [o for o in ots if dans(o.date_prevue or o.date_creation)]
    prev = [o for o in periode if o.type_ot == "preventif"]
    prev_ok = [o for o in prev if o.statut in OrdreTravail.TERMINES]
    corr = [o for o in periode if o.type_ot == "correctif"]
    avec_prevue = [o for o in ots if o.statut in OrdreTravail.TERMINES and o.date_prevue and dans(o.date_cloture)]
    ponctuels = [o for o in avec_prevue if o.date_cloture <= o.date_prevue]
    return {
        "total": len(periode), "preventifs": len(prev), "preventifs_realises": len(prev_ok),
        "correctifs": len(corr), "inspections": len([o for o in periode if o.type_ot == "inspection"]),
        "taux_preventif": (len(prev_ok) / len(prev) * 100) if prev else None,
        "taux_correctif": (len(corr) / len(periode) * 100) if periode else None,
        "respect_planning": (len(ponctuels) / len(avec_prevue) * 100) if avec_prevue else None,
        "terminees_planifiees": len(avec_prevue),
    }


def performance_techniciens(debut, fin):
    res = []
    for t in Technicien.objects.filter(actif=True):
        ots = [o for o in t.ordres.filter(statut__in=OrdreTravail.TERMINES, date_cloture__range=(debut, fin))]
        avec = [o for o in ots if o.date_prevue]
        ok = [o for o in avec if o.date_cloture <= o.date_prevue]
        notes = list(EvaluationTechnicien.objects.filter(technicien=t, date__range=(debut, fin))
                     .values_list("note", flat=True))
        res.append({
            "technicien": t, "terminees": len(ots), "heures": sum((Decimal(o.duree_heures) for o in ots), ZERO),
            "ponctualite": (len(ok) / len(avec) * 100) if avec else None,
            "note": (sum(notes) / len(notes)) if notes else None,
            "en_cours": t.ordres.filter(statut__in=OrdreTravail.OUVERTS).count(),
        })
    return sorted(res, key=lambda r: -r["terminees"])


def budget_annuel_usd(annee, conv=None):
    conv = conv or Convertisseur()
    budgets = list(Budget.objects.filter(annee=annee))
    glob = [b for b in budgets if b.departement_id is None]
    retenus = glob or budgets
    return sum((conv.en_usd(b.montant, b.devise) for b in retenus), ZERO)


def depenses_mensuelles(fin, n=12):
    conv = Convertisseur()
    mois = mois_glissants(fin, n)
    deb = date(mois[0][0], mois[0][1], 1)
    ser = {am: {"mo": ZERO, "pieces": ZERO, "ext": ZERO} for am in mois}
    for ot in OrdreTravail.objects.filter(statut__in=OrdreTravail.TERMINES, date_cloture__gte=deb,
                                          date_cloture__lte=fin):
        am = (ot.date_cloture.year, ot.date_cloture.month)
        if am in ser:
            d = ot.date_cloture
            ser[am]["mo"] += conv.en_usd(ot.cout_main_oeuvre, ot.devise, d)
            ser[am]["pieces"] += conv.en_usd(ot.cout_pieces, ot.devise, d)
            ser[am]["ext"] += conv.en_usd(ot.cout_externe, ot.devise, d)
    return mois, ser


def donnees_dashboard(annee=None):
    """Toutes les données du tableau de bord (JSON-sérialisables pour les graphiques)."""
    today = timezone.localdate()
    debut, fin = periode_annee(annee)
    conv = Convertisseur()
    lignes, glob = kpi_equipements(debut, fin)
    inter = kpi_interventions(debut, fin)
    mois, dep = depenses_mensuelles(fin, 12)
    budget_mensuel = budget_annuel_usd(fin.year, conv) / 12

    # pannes par mois (12 mois glissants)
    deb12 = date(mois[0][0], mois[0][1], 1)
    pannes = defaultdict(int)
    reparations = defaultdict(list)
    for ot in OrdreTravail.objects.exclude(statut="annule").filter(type_ot="correctif"):
        d = date_panne(ot)
        if deb12 <= d <= fin:
            pannes[(d.year, d.month)] += 1
            r = temps_reparation_h(ot)
            if r is not None:
                reparations[(d.year, d.month)].append(r)

    cout_equip = sorted([l for l in lignes if l["cout"] > 0], key=lambda l: -l["cout"])[:8]
    dispo_equip = sorted([l for l in lignes if l["dispo"] is not None], key=lambda l: l["dispo"])[:8]
    perf = [p for p in performance_techniciens(debut, fin) if p["terminees"] or p["en_cours"]][:8]

    plans = [p for p in PlanMaintenance.objects.filter(actif_plan=True).select_related("actif")
             if p.actif.statut not in ("hors_service", "reforme")]
    en_retard_plans = [p for p in plans if p.etat == "retard"]
    a_venir = sorted([p for p in plans if p.etat == "bientot"],
                     key=lambda p: p.prochaine_date or today + timedelta(days=999))
    ots_ouverts = OrdreTravail.objects.filter(statut__in=OrdreTravail.OUVERTS)
    ots_retard = [o for o in ots_ouverts.select_related("actif", "technicien") if o.en_retard]
    ce_mois = (today.year, today.month)
    depenses_mois = sum(dep[ce_mois].values(), ZERO) if ce_mois in dep else ZERO
    stock_bas = list(Piece.objects.filter(quantite__lte=F("seuil_alerte")).order_by("quantite")[:8])

    statuts = {s: Actif.objects.filter(statut=s).count() for s, _ in Actif.STATUT_CHOICES}
    return {
        "annee": fin.year, "debut": debut, "fin": fin,
        "cartes": {
            "equipements": sum(statuts.values()), "operationnels": statuts["actif"], "pannes": statuts["panne"],
            "maintenance": statuts["maintenance"], "en_cours": ots_ouverts.filter(statut="en_cours").count(),
            "ouverts": ots_ouverts.count(),
            "terminees": OrdreTravail.objects.filter(statut__in=OrdreTravail.TERMINES,
                                                     date_cloture__range=(debut, fin)).count(),
            "retard": len(ots_retard), "preventifs_a_venir": len(a_venir), "preventifs_retard": len(en_retard_plans),
            "depenses_mois": depenses_mois, "alertes_stock": Piece.objects.filter(quantite__lte=F("seuil_alerte")).count(),
            "demandes_attente": DemandeIntervention.objects.filter(
                statut__in=["soumise", "analysee", "approuvee"]).count(),
        },
        "kpi": {**glob, **inter},
        "listes": {"a_venir": a_venir[:6], "retard_plans": en_retard_plans[:6], "ots_retard": ots_retard[:6],
                   "stock_bas": stock_bas},
        "graphiques": {
            "mois": [_libelle(am) for am in mois],
            "pannes": [pannes.get(am, 0) for am in mois],
            "mttr": [f(sum(reparations[am], ZERO) / len(reparations[am])) if reparations.get(am) else None
                     for am in mois],
            "depenses": [f(sum(dep[am].values(), ZERO), 2) for am in mois],
            "dep_mo": [f(dep[am]["mo"], 2) for am in mois],
            "dep_pieces": [f(dep[am]["pieces"], 2) for am in mois],
            "dep_ext": [f(dep[am]["ext"], 2) for am in mois],
            "budget_mensuel": f(budget_mensuel, 2) if budget_mensuel else None,
            "cout_equip": {"labels": [l["actif"].code for l in cout_equip],
                           "noms": [l["actif"].nom for l in cout_equip], "valeurs": [f(l["cout"], 2) for l in cout_equip]},
            "repartition": {"labels": ["Préventive", "Corrective", "Inspection"],
                            "valeurs": [inter["preventifs"], inter["correctifs"], inter["inspections"]]},
            "perf": {"labels": [p["technicien"].nom for p in perf], "terminees": [p["terminees"] for p in perf],
                     "heures": [f(p["heures"]) for p in perf],
                     "ponctualite": [f(p["ponctualite"], 0) for p in perf]},
            "dispo": {"labels": [l["actif"].code for l in dispo_equip], "noms": [l["actif"].nom for l in dispo_equip],
                      "valeurs": [f(l["dispo"], 1) for l in dispo_equip]},
            "statuts": {"labels": [dict(Actif.STATUT_CHOICES)[s] for s in statuts], "cles": list(statuts),
                        "valeurs": list(statuts.values())},
        },
    }


def donnees_json(data):
    """Partie sérialisable (cartes + graphiques + KPI arrondis) pour les graphiques et l'API."""
    k = data["kpi"]
    return {
        "annee": data["annee"],
        "cartes": {**{a: (f(b, 2) if isinstance(b, Decimal) else b) for a, b in data["cartes"].items()}},
        "kpi": {"dispo": f(k["dispo"]), "mtbf": f(k["mtbf"]), "mttr": f(k["mttr"]), "pannes": k["pannes"],
                "taux_preventif": f(k["taux_preventif"]), "taux_correctif": f(k["taux_correctif"]),
                "respect_planning": f(k["respect_planning"]), "cout": f(k["cout"], 2)},
        "graphiques": data["graphiques"],
    }
