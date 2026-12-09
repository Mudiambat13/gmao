"""Gestionnaires d'erreurs : jamais de trace, jamais de liste d'URL.

Un visiteur non connecté qui tape une adresse inconnue est simplement renvoyé vers la page de connexion,
pour qu'on ne puisse pas deviner quelles adresses existent.
"""
from django.http import HttpResponse
from django.shortcuts import redirect, render


def _page(request, gabarit, statut):
    try:
        return render(request, gabarit, status=statut)
    except Exception:  # dernier recours : page minimale
        return HttpResponse("Une erreur est survenue.", status=statut, content_type="text/plain; charset=utf-8")


def erreur_404(request, exception=None):
    if not request.user.is_authenticated:
        return redirect("login")
    return _page(request, "404.html", 404)


def erreur_403(request, exception=None):
    if not request.user.is_authenticated:
        return redirect("login")
    return _page(request, "403.html", 403)


def erreur_400(request, exception=None):
    return HttpResponse("Requête invalide.", status=400, content_type="text/plain; charset=utf-8")


def erreur_500(request):
    return HttpResponse("Une erreur interne est survenue. Réessayez ou contactez l'administrateur.", status=500,
                        content_type="text/plain; charset=utf-8")
