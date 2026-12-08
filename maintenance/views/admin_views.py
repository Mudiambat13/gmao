"""Administration : utilisateurs, sessions, matrice des permissions, journal d'audit, sauvegardes."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import MotDePasseForm, UtilisateurEditForm, UtilisateurForm
from ..models import AuditLog, Profil, RolePermission
from ..roles import PERMISSIONS, ROLE_LABELS, ROLES, get_role, requires, seed_defaults, set_role
from ..services import sauvegarde
from ..services.audit import journaliser
from ._common import paginer, reponse_csv


def _sessions_de(user):
    """Sessions actives de l'utilisateur."""
    res = []
    for s in Session.objects.filter(expire_date__gt=timezone.now()):
        if s.get_decoded().get("_auth_user_id") == str(user.pk):
            res.append(s)
    return res


@requires("utilisateur_gerer")
def utilisateurs(request):
    User = get_user_model()
    form = UtilisateurForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        u = User.objects.create_user(d["username"], email=d["email"], password=d["password"], first_name=d["prenom_nom"])
        set_role(u, d["role"])
        Profil.objects.update_or_create(utilisateur=u, defaults={"departement": d["departement"]})
        journaliser(request, "utilisateur créé", u, f"rôle : {ROLE_LABELS[d['role']]}")
        messages.success(request, f"Utilisateur « {u.username} » créé.")
        return redirect("utilisateurs")
    lignes = [{"u": u, "role": get_role(u), "role_label": ROLE_LABELS[get_role(u)]}
              for u in User.objects.order_by("username")]
    return render(request, "maintenance/utilisateurs.html", {"lignes": lignes, "form": form})


@requires("utilisateur_gerer")
def utilisateur_detail(request, pk):
    u = get_object_or_404(get_user_model(), pk=pk)
    profil, _ = Profil.objects.get_or_create(utilisateur=u)
    role_actuel = get_role(u)
    protege = u.is_superuser or u == request.user
    form = UtilisateurEditForm(request.POST or None, initial={
        "prenom_nom": u.first_name, "email": u.email, "departement": profil.departement, "telephone": profil.telephone,
        "email_notif": profil.email_notif, "role": role_actuel})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        u.first_name, u.email = d["prenom_nom"], d["email"]
        u.save()
        profil.departement, profil.telephone, profil.email_notif = d["departement"], d["telephone"], d["email_notif"]
        profil.save()
        if not protege and d["role"] != role_actuel:
            if d["role"] == "super_admin" and not request.user.is_superuser:
                raise PermissionDenied
            set_role(u, d["role"])
            journaliser(request, "rôle modifié", u, f"{ROLE_LABELS[role_actuel]} → {ROLE_LABELS[d['role']]}")
        journaliser(request, "utilisateur modifié", u)
        messages.success(request, "Utilisateur mis à jour.")
        return redirect("utilisateur_detail", pk=pk)
    return render(request, "maintenance/utilisateur_detail.html", {
        "u": u, "form": form, "protege": protege, "mdp_form": MotDePasseForm(), "sessions": _sessions_de(u),
        "activite": AuditLog.objects.filter(utilisateur=u)[:15], "role_label": ROLE_LABELS[role_actuel]})


@requires("utilisateur_gerer")
@require_POST
def utilisateur_action(request, pk, action):
    u = get_object_or_404(get_user_model(), pk=pk)
    if u == request.user or u.is_superuser:
        messages.error(request, "Ce compte ne peut pas être modifié ici (compte courant ou super-utilisateur).")
        return redirect("utilisateur_detail", pk=pk)
    if action == "activer":
        u.is_active = not u.is_active
        u.save(update_fields=["is_active"])
        if not u.is_active:
            for s in _sessions_de(u):
                s.delete()
        journaliser(request, "compte activé" if u.is_active else "compte désactivé", u)
        messages.success(request, f"Compte « {u.username} » {'activé' if u.is_active else 'désactivé'}.")
    elif action == "mot_de_passe":
        form = MotDePasseForm(request.POST)
        if form.is_valid():
            u.set_password(form.cleaned_data["password"])
            u.save()
            for s in _sessions_de(u):
                s.delete()
            journaliser(request, "mot de passe réinitialisé", u)
            messages.success(request, "Mot de passe réinitialisé ; les sessions ouvertes ont été fermées.")
        else:
            for e in sum(form.errors.values(), []):
                messages.error(request, e)
    elif action == "sessions":
        n = 0
        for s in _sessions_de(u):
            s.delete()
            n += 1
        journaliser(request, "sessions fermées", u, f"{n} session(s)")
        messages.success(request, f"{n} session(s) fermée(s).")
    else:
        raise Http404
    return redirect("utilisateur_detail", pk=pk)


@requires("permission_gerer")
def permissions(request):
    roles = [r for r in ROLES]
    if request.method == "POST":
        for role, _ in roles:
            if role == "super_admin":
                continue
            choisies = set(request.POST.getlist(role)) & set(PERMISSIONS)
            choisies.add("consulter")
            if role == "admin":
                choisies |= {"permission_gerer", "utilisateur_gerer"}   # l'administrateur ne peut pas se verrouiller
            RolePermission.objects.filter(role=role).exclude(code__in=choisies).delete()
            for code in choisies:
                RolePermission.objects.get_or_create(role=role, code=code)
        journaliser(request, "matrice des permissions modifiée")
        messages.success(request, "Permissions enregistrées.")
        return redirect("permissions")
    attribuees = {}
    for rp in RolePermission.objects.all():
        attribuees.setdefault(rp.role, set()).add(rp.code)
    themes = {}
    for code, (lib, theme) in PERMISSIONS.items():
        themes.setdefault(theme, []).append({
            "code": code, "libelle": lib,
            "cases": [{"role": r, "coche": (r == "super_admin" or code in attribuees.get(r, set())),
                       "fige": r == "super_admin" or code == "consulter" or (r == "admin" and code in (
                           "permission_gerer", "utilisateur_gerer"))} for r, _ in roles]})
    return render(request, "maintenance/permissions.html", {"roles": roles, "themes": themes})


@requires("permission_gerer")
@require_POST
def permissions_reset(request):
    RolePermission.objects.all().delete()
    seed_defaults()
    journaliser(request, "permissions réinitialisées")
    messages.success(request, "Permissions par défaut rétablies.")
    return redirect("permissions")


@requires("audit_voir")
def audit_log(request):
    qs = AuditLog.objects.select_related("utilisateur")
    g = request.GET
    if g.get("q"):
        from django.db.models import Q
        qs = qs.filter(Q(action__icontains=g["q"]) | Q(objet__icontains=g["q"]) | Q(detail__icontains=g["q"]) |
                       Q(nom_utilisateur__icontains=g["q"]))
    if g.get("debut"):
        qs = qs.filter(date__date__gte=g["debut"])
    if g.get("fin"):
        qs = qs.filter(date__date__lte=g["fin"])
    if g.get("export") == "csv":
        return reponse_csv("journal_audit", ["Date", "Utilisateur", "Action", "Objet", "Détail", "IP"],
                           [[timezone.localtime(a.date).strftime("%d/%m/%Y %H:%M:%S"), a.nom_utilisateur, a.action,
                             a.objet, a.detail, a.ip or ""] for a in qs[:5000]])
    page, base_qs = paginer(request, qs, 30)
    return render(request, "maintenance/audit.html", {"page": page, "base_qs": base_qs, "g": g})


@requires("sauvegarde")
def sauvegardes(request):
    if request.method == "POST":
        chemin = sauvegarde.creer_sauvegarde()
        journaliser(request, "sauvegarde créée", detail=chemin.name)
        messages.success(request, f"Sauvegarde créée : {chemin.name}")
        return redirect("sauvegardes")
    return render(request, "maintenance/sauvegardes.html", {"fichiers": sauvegarde.lister()})


@requires("sauvegarde")
def sauvegarde_telecharger(request, nom):
    chemin = sauvegarde.chemin_valide(nom)
    if not chemin:
        raise Http404
    journaliser(request, "sauvegarde téléchargée", detail=nom)
    return FileResponse(open(chemin, "rb"), as_attachment=True, filename=nom)
