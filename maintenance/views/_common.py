import csv

from django.core.paginator import Paginator
from django.http import HttpResponse


def paginer(request, qs, par_page=15):
    """Renvoie (page, querystring-sans-page) pour la pagination des listes."""
    page = Paginator(qs, par_page).get_page(request.GET.get("page"))
    q = request.GET.copy()
    q.pop("page", None)
    return page, q.urlencode()


def reponse_csv(nom, entetes, lignes):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{nom}.csv"'
    resp.write("﻿")
    w = csv.writer(resp, delimiter=";")
    w.writerow(entetes)
    w.writerows(lignes)
    return resp


def entier(valeur, defaut=None):
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return defaut
