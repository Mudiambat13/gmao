"""Authentification : connexion protégée contre la force brute, changement de mot de passe."""
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.cache import cache
from django.shortcuts import render
from django.urls import reverse_lazy

from ..services.audit import _ip, journaliser

MAX_ECHECS, FENETRE = 5, 15 * 60


class ConnexionView(LoginView):
    template_name = "maintenance/login.html"
    redirect_authenticated_user = True

    def _cle(self, request):
        return f"login:{request.POST.get('username', '').strip().lower()}:{_ip(request)}"

    def post(self, request, *args, **kwargs):
        if cache.get(self._cle(request), 0) >= MAX_ECHECS:
            journaliser(request, "connexion bloquée", detail=f"identifiant : {request.POST.get('username', '')}")
            form = self.get_form()
            return render(request, self.template_name,
                          {**self.get_context_data(form=form), "bloque": True}, status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        cle = self._cle(self.request)
        cache.set(cle, cache.get(cle, 0) + 1, FENETRE)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._cle(self.request))
        return super().form_valid(form)


class MotDePasseView(PasswordChangeView):
    template_name = "maintenance/mot_de_passe.html"
    success_url = reverse_lazy("dashboard")

    def form_valid(self, form):
        journaliser(self.request, "changement de mot de passe")
        messages.success(self.request, "Mot de passe modifié.")
        return super().form_valid(form)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for f in form.fields.values():
            f.widget.attrs["class"] = "form-input"
        return form
