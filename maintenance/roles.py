"""Rôles et permissions configurables.

Neuf rôles (groupes Django). Chaque rôle possède un jeu de permissions stocké en base (RolePermission),
modifiable par un administrateur ; les valeurs par défaut ci-dessous sont installées au premier
démarrage (`seed_defaults`). Le super administrateur possède toujours toutes les permissions.
"""
from functools import wraps

from django.contrib.auth.models import Group
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

ROLES = [
    ("super_admin", "Super administrateur"),
    ("admin", "Administrateur"),
    ("directeur", "Directeur"),
    ("responsable", "Responsable maintenance"),
    ("superviseur", "Superviseur"),
    ("technicien", "Technicien"),
    ("magasinier", "Magasinier"),
    ("acheteur", "Responsable des achats"),
    ("lecteur", "Lecteur / Auditeur"),
]
ROLE_LABELS = dict(ROLES)
LABEL_TO_ROLE = {label: key for key, label in ROLES}

# code -> (libellé, thème)
PERMISSIONS = {
    "consulter": ("Consulter les données", "Général"),
    "rapport_voir": ("Voir les rapports, KPI et coûts", "Général"),
    "fichier_ajouter": ("Ajouter photos et documents", "Documents"),
    "fichier_supprimer": ("Supprimer tous les documents", "Documents"),
    "demande_creer": ("Créer une demande d'intervention", "Demandes"),
    "demande_traiter": ("Analyser, approuver ou rejeter les demandes", "Demandes"),
    "ot_gerer": ("Créer, planifier et affecter les ordres de travail", "Ordres de travail"),
    "ot_executer": ("Exécuter les ordres de travail (démarrer, pièces, clôturer)", "Ordres de travail"),
    "ot_valider": ("Valider les ordres terminés / remise en service", "Ordres de travail"),
    "actif_gerer": ("Gérer équipements, catégories, localisations, départements", "Parc"),
    "plan_gerer": ("Gérer les plans de maintenance préventive", "Parc"),
    "releve_saisir": ("Saisir les relevés de compteur", "Parc"),
    "stock_mouvement": ("Enregistrer entrées, sorties, transferts, inventaires", "Stock"),
    "stock_sans_limite": ("Autoriser une sortie supérieure au stock disponible", "Stock"),
    "piece_gerer": ("Gérer le catalogue des pièces", "Stock"),
    "fournisseur_gerer": ("Gérer les fournisseurs", "Achats"),
    "achat_demander": ("Créer des demandes d'achat", "Achats"),
    "achat_valider": ("Valider demandes d'achat et bons de commande", "Achats"),
    "achat_gerer": ("Gérer bons de commande, réceptions, factures", "Achats"),
    "technicien_gerer": ("Gérer techniciens et équipes", "Équipes"),
    "evaluer": ("Évaluer les techniciens", "Équipes"),
    "budget_gerer": ("Gérer budgets et taux de change", "Finance"),
    "utilisateur_gerer": ("Gérer utilisateurs et sessions", "Administration"),
    "permission_gerer": ("Configurer les permissions des rôles", "Administration"),
    "audit_voir": ("Consulter le journal d'audit", "Administration"),
    "parametre_gerer": ("Modifier les paramètres généraux", "Administration"),
    "sauvegarde": ("Créer et télécharger les sauvegardes", "Administration"),
}
TOUTES = set(PERMISSIONS)

DEFAUTS = {
    "super_admin": TOUTES,
    "admin": TOUTES,
    "directeur": {"consulter", "rapport_voir", "demande_creer", "demande_traiter", "ot_valider", "achat_valider",
                  "budget_gerer", "evaluer", "audit_voir", "fichier_ajouter"},
    "responsable": {"consulter", "rapport_voir", "demande_creer", "demande_traiter", "ot_gerer", "ot_executer",
                    "ot_valider", "actif_gerer", "plan_gerer", "releve_saisir", "stock_mouvement", "piece_gerer",
                    "achat_demander", "technicien_gerer", "evaluer", "fichier_ajouter", "fichier_supprimer"},
    "superviseur": {"consulter", "rapport_voir", "demande_creer", "demande_traiter", "ot_gerer", "ot_executer",
                    "releve_saisir", "plan_gerer", "achat_demander", "evaluer", "fichier_ajouter"},
    "technicien": {"consulter", "demande_creer", "ot_executer", "releve_saisir", "fichier_ajouter"},
    "magasinier": {"consulter", "demande_creer", "stock_mouvement", "piece_gerer", "achat_demander",
                   "fichier_ajouter"},
    "acheteur": {"consulter", "rapport_voir", "demande_creer", "achat_demander", "achat_valider", "achat_gerer",
                 "fournisseur_gerer", "fichier_ajouter"},
    "lecteur": {"consulter", "rapport_voir", "audit_voir"},
}
PRIORITE_ROLES = ["super_admin", "admin", "directeur", "responsable", "superviseur", "acheteur",
                  "magasinier", "technicien", "lecteur"]


def seed_defaults(**kwargs):
    """Crée les groupes et installe les permissions par défaut des rôles qui n'en ont encore aucune."""
    from .models import RolePermission
    for label in ROLE_LABELS.values():
        Group.objects.get_or_create(name=label)
    for role, codes in DEFAUTS.items():
        if not RolePermission.objects.filter(role=role).exists():
            RolePermission.objects.bulk_create([RolePermission(role=role, code=c) for c in sorted(codes)])


def get_role(user):
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return "super_admin"
    noms = set(user.groups.values_list("name", flat=True))
    for key in PRIORITE_ROLES:
        if ROLE_LABELS[key] in noms:
            return key
    return "lecteur"


def permissions_du_role(role):
    from .models import RolePermission
    if role == "super_admin":
        return set(TOUTES)
    codes = set(RolePermission.objects.filter(role=role).values_list("code", flat=True))
    return (codes & TOUTES) | {"consulter"}


def perms_user(user, request=None):
    """Ensemble des permissions de l'utilisateur (mis en cache sur la requête)."""
    if request is not None and hasattr(request, "_gmao_perms"):
        return request._gmao_perms
    if not user.is_authenticated or not user.is_active:
        p = set()
    else:
        p = permissions_du_role(get_role(user))
    if request is not None:
        request._gmao_perms = p
    return p


def has_perm(user, code, request=None):
    return code in perms_user(user, request)


def set_role(user, role):
    groupes = Group.objects.filter(name__in=ROLE_LABELS.values())
    user.groups.remove(*groupes)
    user.groups.add(Group.objects.get_or_create(name=ROLE_LABELS[role])[0])


class Can:
    """Objet utilisable dans les gabarits : {% if can.ot_gerer %}."""
    def __init__(self, perms):
        self._p = perms

    def __getattr__(self, name):
        return name in self._p


def requires(*codes):
    """Décorateur : connexion obligatoire + au moins une des permissions (403 sinon)."""
    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            p = perms_user(request.user, request)
            if not any(c in p for c in codes):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return deco
