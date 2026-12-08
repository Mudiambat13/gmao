"""Gestion cohérente des devises USD et CDF. Devise de référence pour les totaux : USD."""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

TAUX_DEFAUT = Decimal("2800")   # utilisé tant qu'aucun taux n'a été saisi
CENT = Decimal("0.01")


class Convertisseur:
    """Charge les taux une seule fois (évite une requête par montant dans les boucles de calcul)."""

    def __init__(self):
        from ..models import TauxChange
        self._taux = [(d, Decimal(t)) for d, t in TauxChange.objects.order_by("date").values_list("date", "usd_vers_cdf")]

    def taux_a(self, date=None):
        date = date or timezone.localdate()
        courant = None
        for d, t in self._taux:
            if d <= date:
                courant = t
            else:
                break
        if courant is None and self._taux:
            courant = self._taux[0][1]
        return courant or TAUX_DEFAUT

    def en_usd(self, montant, devise, date=None):
        montant = Decimal(montant or 0)
        if devise == "CDF":
            return montant / self.taux_a(date)
        return montant

    def depuis_usd(self, montant, devise, date=None):
        montant = Decimal(montant or 0)
        return montant * self.taux_a(date) if devise == "CDF" else montant

    def convertir(self, montant, de, vers, date=None):
        if de == vers:
            return Decimal(montant or 0)
        return self.depuis_usd(self.en_usd(montant, de, date), vers, date)


def taux_courant(date=None):
    return Convertisseur().taux_a(date)


def en_usd(montant, devise, date=None):
    return Convertisseur().en_usd(montant, devise, date)


def arrondi(x):
    return Decimal(x or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def format_montant(montant, devise="USD"):
    m = arrondi(montant)
    txt = f"{m:,.2f}".replace(",", " ").replace(".", ",")
    return f"{txt} {'$' if devise == 'USD' else 'FC'}"
