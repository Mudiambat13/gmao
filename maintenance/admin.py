from django.contrib import admin

from .models import (Actif, Categorie, LignePiece, OrdreTravail, Piece, PlanMaintenance,
                     ReleveCompteur, Site)

for m in (Actif, Categorie, Site, Piece, PlanMaintenance, ReleveCompteur, OrdreTravail, LignePiece):
    admin.site.register(m)
