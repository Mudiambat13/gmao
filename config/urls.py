import os

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.staticfiles.views import serve as serve_static
from django.urls import include, path, re_path

from maintenance.views import ConnexionView

# Pages d'erreur sobres : aucune information sur la structure du projet n'est jamais affichée.
handler400 = "maintenance.views.erreurs.erreur_400"
handler403 = "maintenance.views.erreurs.erreur_403"
handler404 = "maintenance.views.erreurs.erreur_404"
handler500 = "maintenance.views.erreurs.erreur_500"

urlpatterns = [
    path("connexion/", ConnexionView.as_view(), name="login"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "service-worker.js",
        serve_static,
        {"path": "maintenance/service-worker.js", "insecure": True},
        name="service_worker",
    ),
    path("", include("maintenance.urls")),
    # fichiers statiques (CSS/JS) servis directement, y compris hors mode debug
    re_path(r"^static/(?P<path>.*)$", serve_static, {"insecure": True}),
]

# L'interface d'administration Django n'est exposée que si on choisit explicitement une adresse secrète.
_admin = os.environ.get("GMAO_ADMIN_URL", "").strip("/")
if _admin:
    urlpatterns.insert(0, path(_admin + "/", admin.site.urls))
