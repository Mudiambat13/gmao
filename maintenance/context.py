from .roles import ROLE_LABELS, Can, get_role, perms_user


def gmao(request):
    user = request.user
    if not user.is_authenticated:
        return {}
    from .models import Notification, Parametre
    r = get_role(user)
    p = perms_user(user, request)
    return {
        "role": r, "role_label": ROLE_LABELS[r], "can": Can(p),
        "nb_notifs": Notification.objects.filter(destinataire=user, lue=False).count(),
        "notif_dernier": (Notification.objects.filter(destinataire=user, lue=False).order_by("-pk")
                          .values_list("pk", flat=True).first() or 0),
        "entreprise": Parametre.get().nom_entreprise,
    }
