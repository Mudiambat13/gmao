"""Formulaires (validation des entrées). Un mixin applique le style commun."""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import (Actif, ArticleFournisseur, Budget, BonCommande, Categorie, CategoriePiece, DemandeAchat,
                     DemandeIntervention, Departement, Equipe, EvaluationTechnicien, FactureFournisseur,
                     Fournisseur, LigneBonCommande, LigneDemandeAchat, MouvementStock, OrdreTravail, Parametre, Piece,
                     PieceJointe, PlanMaintenance, ReleveCompteur, Site, TacheOT, TauxChange, Technicien)
from .models.documents import valider_fichier
from .roles import ROLES


class StyledMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check"
            else:
                w.attrs["class"] = "form-input"
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault("rows", 3)


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        kwargs.setdefault("format", "%Y-%m-%d")
        super().__init__(**kwargs)


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        kwargs.setdefault("format", "%Y-%m-%dT%H:%M")
        super().__init__(**kwargs)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        un = super().clean
        if isinstance(data, (list, tuple)):
            fichiers = [un(d, initial) for d in data if d]
        else:
            fichiers = [un(data, initial)] if data else []
        for f in fichiers:
            valider_fichier(f)
        return fichiers


def _dt(**kw):
    return {"widget": DateInput(), **kw}


# ---------- Référentiels ----------
class DepartementForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Departement
        fields = "__all__"


class CategorieForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Categorie
        fields = ["nom", "description"]


class SiteForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Site
        fields = ["nom", "adresse"]


class CategoriePieceForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = CategoriePiece
        fields = ["nom"]


class FournisseurForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Fournisseur
        fields = "__all__"
        widgets = {"notes": forms.Textarea()}


class ArticleFournisseurForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = ArticleFournisseur
        fields = ["designation", "reference_fournisseur", "piece", "prix", "devise", "delai_jours"]


# ---------- Parc ----------
class ActifForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Actif
        exclude = ["uid", "cree_le", "modifie_le"]
        widgets = {"date_acquisition": DateInput(), "date_mise_service": DateInput(), "garantie_fin": DateInput(),
                   "notes": forms.Textarea(), "description": forms.Textarea()}

    def clean(self):
        d = super().clean()
        a, m = d.get("date_acquisition"), d.get("date_mise_service")
        if a and m and m < a:
            self.add_error("date_mise_service", "La mise en service ne peut pas précéder l'acquisition.")
        return d


class ReleveForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = ReleveCompteur
        fields = ["date", "valeur", "note"]
        widgets = {"date": DateInput()}


class PlanForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = PlanMaintenance
        fields = ["actif", "nom", "description", "frequence", "intervalle_jours", "intervalle_compteur",
                  "rappel_jours", "derniere_date", "dernier_compteur", "actif_plan"]
        widgets = {"derniere_date": DateInput(), "description": forms.Textarea()}

    def clean(self):
        d = super().clean()
        f = d.get("frequence")
        if f == "compteur" and not d.get("intervalle_compteur"):
            self.add_error("intervalle_compteur", "Indiquez l'intervalle en km / heures / cycles.")
        elif f == "personnalisee" and not (d.get("intervalle_jours") or d.get("intervalle_compteur")):
            raise forms.ValidationError("Indiquez un intervalle en jours et/ou en km / heures / cycles.")
        return d


# ---------- Demandes ----------
class DemandeForm(StyledMixin, forms.ModelForm):
    photos = MultipleFileField(label="Photographies (facultatif)", required=False)

    class Meta:
        model = DemandeIntervention
        fields = ["actif", "type_demande", "priorite", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["actif"].queryset = Actif.objects.exclude(statut="reforme")
        self.fields["photos"].widget.attrs.update({"accept": "image/*", "class": "form-input"})


class TexteDecisionForm(StyledMixin, forms.Form):
    texte = forms.CharField(label="Commentaire", required=False, widget=forms.Textarea(attrs={"rows": 2}))


class ConversionForm(StyledMixin, forms.Form):
    technicien = forms.ModelChoiceField(Technicien.objects.filter(actif=True), required=False,
                                        label="Technicien")
    equipe = forms.ModelChoiceField(Equipe.objects.all(), required=False, label="Équipe")
    date_prevue = forms.DateField(label="Fin prévue", required=False, widget=DateInput())
    type_ot = forms.ChoiceField(label="Type de maintenance", choices=OrdreTravail.TYPE_CHOICES, initial="correctif")


# ---------- Ordres de travail ----------
class OrdreForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = OrdreTravail
        fields = ["actif", "plan", "titre", "type_ot", "priorite", "description", "technicien", "equipe",
                  "date_debut_prevue", "date_prevue", "devise", "cout_estime", "duree_heures", "cout_main_oeuvre",
                  "cout_externe", "compteur_intervention", "date_panne", "cause_panne", "diagnostic",
                  "actions_correctives", "observations", "rapport"]
        widgets = {"date_debut_prevue": DateInput(), "date_prevue": DateInput(), "date_panne": DateTimeInput(),
                   "description": forms.Textarea(), "diagnostic": forms.Textarea(),
                   "actions_correctives": forms.Textarea(), "observations": forms.Textarea(),
                   "rapport": forms.Textarea()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["technicien"].queryset = Technicien.objects.filter(actif=True)
        self.fields["plan"].required = False
        self.fields["date_panne"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]

    def clean(self):
        d = super().clean()
        a, b = d.get("date_debut_prevue"), d.get("date_prevue")
        if a and b and b < a:
            self.add_error("date_prevue", "La fin prévue ne peut pas précéder le début prévu.")
        if d.get("plan") and d.get("actif") and d["plan"].actif_id != d["actif"].pk:
            self.add_error("plan", "Ce plan appartient à un autre équipement.")
        return d


class OrdreExecutionForm(StyledMixin, forms.ModelForm):
    """Formulaire restreint pour les techniciens : exécution et compte rendu uniquement."""
    class Meta:
        model = OrdreTravail
        fields = ["duree_heures", "compteur_intervention", "date_panne", "cause_panne", "diagnostic",
                  "actions_correctives", "cout_externe", "observations", "rapport"]
        widgets = {"date_panne": DateTimeInput(), "diagnostic": forms.Textarea(),
                   "actions_correctives": forms.Textarea(), "observations": forms.Textarea(),
                   "rapport": forms.Textarea()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["date_panne"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]


class AffectationForm(StyledMixin, forms.Form):
    technicien = forms.ModelChoiceField(Technicien.objects.filter(actif=True), required=False, label="Technicien")
    equipe = forms.ModelChoiceField(Equipe.objects.all(), required=False, label="Équipe")

    def clean(self):
        d = super().clean()
        if not d.get("technicien") and not d.get("equipe"):
            raise forms.ValidationError("Choisissez un technicien et/ou une équipe.")
        return d


class TacheForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = TacheOT
        fields = ["libelle"]


class LignePieceForm(StyledMixin, forms.Form):
    piece = forms.ModelChoiceField(Piece.objects.all(), label="Pièce")
    quantite = forms.IntegerField(min_value=1, initial=1, label="Quantité")
    autoriser_depassement = forms.BooleanField(required=False, label="Autoriser un dépassement du stock")


# ---------- Stock ----------
class PieceForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Piece
        fields = ["reference", "nom", "categorie", "unite", "fournisseur", "seuil_alerte", "stock_max",
                  "prix_unitaire", "devise", "emplacement", "quantite"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance.pk:   # le stock ne se corrige que par un mouvement (traçabilité)
            self.fields["quantite"].disabled = True
            self.fields["quantite"].help_text = "Modifiable uniquement via un mouvement de stock ou un inventaire."

    def clean(self):
        d = super().clean()
        if d.get("stock_max") and d.get("seuil_alerte") is not None and d["stock_max"] < d["seuil_alerte"]:
            self.add_error("stock_max", "Le stock maximum doit être supérieur au stock minimum.")
        return d


class MouvementForm(StyledMixin, forms.Form):
    piece = forms.ModelChoiceField(Piece.objects.all(), label="Pièce")
    type_mouvement = forms.ChoiceField(label="Type", choices=MouvementStock.TYPES)
    quantite = forms.IntegerField(min_value=0, label="Quantité (comptée pour un inventaire)")
    ordre = forms.ModelChoiceField(OrdreTravail.objects.none(), required=False, label="Lié à l'ordre de travail")
    reference = forms.CharField(max_length=100, required=False, label="Référence / document")
    motif = forms.CharField(max_length=200, required=False, label="Motif")
    emplacement_dest = forms.CharField(max_length=100, required=False, label="Emplacement de destination (transfert)")
    autoriser_depassement = forms.BooleanField(required=False, label="Autoriser un dépassement du stock")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["ordre"].queryset = OrdreTravail.objects.filter(statut__in=OrdreTravail.OUVERTS)


# ---------- Achats ----------
class DemandeAchatForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = DemandeAchat
        fields = ["departement", "urgence", "devise", "justification"]
        widgets = {"justification": forms.Textarea()}


class LigneDAForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = LigneDemandeAchat
        fields = ["piece", "designation", "quantite", "prix_estime"]

    def clean(self):
        d = super().clean()
        if not d.get("designation") and d.get("piece"):
            d["designation"] = d["piece"].nom
        if not d.get("designation"):
            raise forms.ValidationError("Choisissez une pièce ou saisissez une désignation.")
        return d


class BonCommandeForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = BonCommande
        fields = ["fournisseur", "demande", "devise", "date_commande", "livraison_prevue", "notes"]
        widgets = {"date_commande": DateInput(), "livraison_prevue": DateInput(), "notes": forms.Textarea()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["demande"].queryset = DemandeAchat.objects.filter(statut__in=["validee", "commandee"])
        self.fields["fournisseur"].queryset = Fournisseur.objects.filter(actif=True)


class LigneBCForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = LigneBonCommande
        fields = ["piece", "designation", "quantite", "prix_unitaire"]

    def clean(self):
        d = super().clean()
        if not d.get("designation") and d.get("piece"):
            d["designation"] = d["piece"].nom
        if not d.get("designation"):
            raise forms.ValidationError("Choisissez une pièce ou saisissez une désignation.")
        return d


class FactureForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = FactureFournisseur
        fields = ["fournisseur", "bon", "numero_facture", "date_facture", "echeance", "montant", "devise", "notes"]
        widgets = {"date_facture": DateInput(), "echeance": DateInput()}


# ---------- Équipes ----------
class TechnicienForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Technicien
        fields = ["nom", "utilisateur", "departement", "specialites", "competences", "telephone", "email",
                  "taux_horaire", "devise_taux", "disponible", "actif"]
        widgets = {"competences": forms.Textarea()}


class EquipeForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Equipe
        fields = ["nom", "chef", "membres", "description"]
        widgets = {"membres": forms.SelectMultiple(attrs={"size": 8})}


class EvaluationForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = EvaluationTechnicien
        fields = ["ordre", "note", "commentaire"]

    def clean_note(self):
        n = self.cleaned_data["note"]
        if not 1 <= n <= 5:
            raise forms.ValidationError("La note doit être comprise entre 1 et 5.")
        return n


# ---------- Finance ----------
class TauxChangeForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = TauxChange
        fields = ["date", "usd_vers_cdf", "note"]
        widgets = {"date": DateInput()}

    def clean_usd_vers_cdf(self):
        t = self.cleaned_data["usd_vers_cdf"]
        if t <= 0:
            raise forms.ValidationError("Le taux doit être positif.")
        return t


class BudgetForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Budget
        fields = ["annee", "departement", "montant", "devise", "notes"]


class ParametreForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Parametre
        fields = ["nom_entreprise", "heures_requises_jour", "emails_actifs"]

    def clean_heures_requises_jour(self):
        h = self.cleaned_data["heures_requises_jour"]
        if not 0 < h <= 24:
            raise forms.ValidationError("Entre 0 et 24 heures par jour.")
        return h


# ---------- Documents ----------
class PieceJointeForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = PieceJointe
        fields = ["fichier", "categorie", "legende"]
        widgets = {"fichier": forms.ClearableFileInput(
            attrs={"accept": "image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.csv"})}


# ---------- Utilisateurs ----------
class UtilisateurForm(StyledMixin, forms.Form):
    username = forms.CharField(label="Identifiant", max_length=150)
    prenom_nom = forms.CharField(label="Nom complet", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)
    departement = forms.ModelChoiceField(Departement.objects.all(), required=False, label="Département")
    password = forms.CharField(label="Mot de passe", widget=forms.PasswordInput)
    role = forms.ChoiceField(label="Rôle", choices=[r for r in ROLES if r[0] != "super_admin"], initial="technicien")

    def clean_username(self):
        u = self.cleaned_data["username"]
        if get_user_model().objects.filter(username__iexact=u).exists():
            raise forms.ValidationError("Cet identifiant existe déjà.")
        return u

    def clean(self):
        d = super().clean()
        if d.get("password"):
            try:
                validate_password(d["password"])
            except forms.ValidationError as e:
                self.add_error("password", e)
        return d


class UtilisateurEditForm(StyledMixin, forms.Form):
    prenom_nom = forms.CharField(label="Nom complet", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)
    departement = forms.ModelChoiceField(Departement.objects.all(), required=False, label="Département")
    telephone = forms.CharField(label="Téléphone", max_length=40, required=False)
    email_notif = forms.BooleanField(label="Notifications par e-mail", required=False)
    role = forms.ChoiceField(label="Rôle", choices=ROLES)


class MotDePasseForm(StyledMixin, forms.Form):
    password = forms.CharField(label="Nouveau mot de passe", widget=forms.PasswordInput)

    def clean_password(self):
        validate_password(self.cleaned_data["password"])
        return self.cleaned_data["password"]


class PeriodeForm(StyledMixin, forms.Form):
    debut = forms.DateField(label="Du", widget=DateInput())
    fin = forms.DateField(label="Au", widget=DateInput())

    def clean(self):
        d = super().clean()
        if d.get("debut") and d.get("fin") and d["fin"] < d["debut"]:
            raise forms.ValidationError("La date de fin précède la date de début.")
        return d
