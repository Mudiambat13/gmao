from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from maintenance.views import ConnexionView

handler403 = "django.views.defaults.permission_denied"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("connexion/", ConnexionView.as_view(), name="login"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("maintenance.urls")),
]
