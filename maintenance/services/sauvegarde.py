"""Sauvegardes : base de données + fichiers joints dans une archive ZIP datée."""
import io
import re
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command

MOTIF = re.compile(r"^gmao-sauvegarde-\d{8}-\d{6}\.zip$")
CONSERVER = 20


def dossier():
    d = Path(getattr(settings, "BACKUP_DIR", settings.BASE_DIR / "backups"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def creer_sauvegarde():
    rep, ts = dossier(), datetime.now().strftime("%Y%m%d-%H%M%S")
    chemin = rep / f"gmao-sauvegarde-{ts}.zip"
    db = settings.DATABASES["default"]
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        if "sqlite3" in db["ENGINE"]:
            tmp = rep / f".tmp-{ts}.sqlite3"
            src, dst = sqlite3.connect(db["NAME"]), sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            z.write(tmp, "db.sqlite3")
            tmp.unlink()
        else:   # autres moteurs (PostgreSQL, SQL Server…) : export JSON portable
            out = io.StringIO()
            call_command("dumpdata", "--natural-foreign", "--exclude", "contenttypes", "--exclude", "auth.permission",
                         "--exclude", "sessions", stdout=out)
            z.writestr("donnees.json", out.getvalue())
        media = Path(settings.MEDIA_ROOT)
        if media.exists():
            for f in media.rglob("*"):
                if f.is_file():
                    z.write(f, f"media/{f.relative_to(media).as_posix()}")
    anciennes = sorted(lister(), key=lambda x: x["nom"], reverse=True)[CONSERVER:]
    for a in anciennes:
        (rep / a["nom"]).unlink(missing_ok=True)
    return chemin


def lister():
    res = []
    for f in dossier().iterdir():
        if MOTIF.match(f.name):
            s = f.stat()
            res.append({"nom": f.name, "taille": s.st_size, "date": datetime.fromtimestamp(s.st_mtime)})
    return sorted(res, key=lambda x: x["nom"], reverse=True)


def chemin_valide(nom):
    if not MOTIF.match(nom):
        return None
    p = dossier() / nom
    return p if p.exists() else None
