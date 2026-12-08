"""Balises de gabarit : icônes, libellés et petites aides d'affichage."""
from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(nom, taille=None):
    """{% icon "tool" %} : icône Feather (sprite local, fonctionne hors ligne)."""
    style = format_html(' style="width:{0}px;height:{0}px"', taille) if taille else ""
    return format_html('<svg class="i" aria-hidden="true"{}><use href="{}#{}"/></svg>',
                       style, static("maintenance/vendor/feather-sprite.svg"), nom)


@register.filter
def get(dico, cle):
    try:
        return dico.get(cle)
    except AttributeError:
        return None


@register.filter
def pct(valeur, decimales=0):
    """85.3 -> « 85 % » ; None -> « — »."""
    if valeur is None or valeur == "":
        return "—"
    return f"{float(valeur):.{int(decimales)}f} %".replace(".", ",")


@register.filter
def heures(valeur):
    """12.5 -> « 12,5 h » ; None -> « — »."""
    if valeur is None or valeur == "":
        return "—"
    return f"{float(valeur):.1f} h".replace(".", ",")


@register.filter
def usd(valeur, decimales=0):
    """1234.5 -> « 1 235 $ » (espace insécable) ; None -> « — »."""
    if valeur is None or valeur == "":
        return "—"
    txt = f"{float(valeur):,.{int(decimales)}f}".replace(",", " ").replace(".", ",")
    return f"{txt} $"


@register.filter
def montant(valeur, devise="USD"):
    if valeur is None or valeur == "":
        return "—"
    txt = f"{float(valeur):,.2f}".replace(",", " ").replace(".", ",")
    return f"{txt} {'FC' if devise == 'CDF' else '$'}"


@register.filter
def etoiles(note):
    if note is None:
        return "—"
    n = round(float(note))
    return "★" * n + "☆" * (5 - n) + f" {float(note):.1f}".replace(".", ",")


@register.filter
def classe_dispo(valeur):
    """Couleur selon le taux de disponibilité."""
    if valeur is None:
        return "muted"
    v = float(valeur)
    return "ok" if v >= 90 else ("warn" if v >= 75 else "bad")


@register.filter
def range_to(debut, fin):
    return range(int(debut), int(fin) + 1)


@register.simple_tag(takes_context=True)
def on(context, *prefixes):
    """Classe « on » pour l'entrée de menu active : {% on "actif_" "etiquettes" %}."""
    m = getattr(context.get("request"), "resolver_match", None)
    nom = m.url_name if m else ""
    ok = any(nom == p or (p.endswith("_") and nom.startswith(p)) for p in prefixes)
    return "on" if ok else ""


@register.simple_tag
def plage(page):
    """Numéros de pages à afficher (avec points de suspension) pour la pagination."""
    return list(page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1))


@register.filter
def etapes_etat(etapes, statut):
    """[(code, libellé)] -> [(code, libellé, 'done'|'now'|'')] selon le statut courant (suspendu = en cours, annulé/rejeté = bad)."""
    codes = [c for c, _ in etapes]
    courant = {"suspendu": "en_cours", "annule": None, "rejetee": None}.get(statut, statut)
    i = codes.index(courant) if courant in codes else -1
    res = []
    for n, (c, l) in enumerate(etapes):
        etat = "done" if n < i else ("now" if n == i else "")
        if i == len(codes) - 1 and n == i:
            etat = "done"
        res.append((c, l, etat))
    return res


@register.filter
def libelle_statut(code):
    from ..models import OrdreTravail
    return dict(OrdreTravail.STATUT_CHOICES).get(code, code)


@register.filter
def nom_user(u, defaut="—"):
    """Nom affiché d'un utilisateur (nom complet, sinon identifiant) ; tolère None."""
    if not u:
        return defaut
    return u.first_name or u.username
