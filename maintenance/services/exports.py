"""Modèle de rapport + exports PDF, Excel (xlsx) et CSV."""
import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone


@dataclass
class Section:
    titre: str
    colonnes: list
    lignes: list

    def __post_init__(self):
        simples = (str, int, float, Decimal, bool, date, datetime, type(None))
        self.lignes = [[v if isinstance(v, simples) else str(v) for v in l] for l in self.lignes]


@dataclass
class Rapport:
    slug: str
    titre: str
    sous_titre: str = ""
    resume: list = field(default_factory=list)      # [(libellé, valeur)]
    sections: list = field(default_factory=list)


def fmt(v):
    """Valeur → texte d'affichage (français)."""
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if isinstance(v, (Decimal, float)):
        return f"{v:,.2f}".replace(",", " ").replace(".", ",")
    if isinstance(v, datetime):
        return timezone.localtime(v).strftime("%d/%m/%Y %H:%M") if timezone.is_aware(v) else v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return str(v)


def est_nombre(v):
    return isinstance(v, (int, Decimal, float)) and not isinstance(v, bool)


def vers_csv(rapport):
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=";")
    w.writerow([rapport.titre])
    w.writerow([rapport.sous_titre])
    for lib, val in rapport.resume:
        w.writerow([lib, fmt(val)])
    for s in rapport.sections:
        w.writerow([])
        w.writerow([s.titre])
        w.writerow(s.colonnes)
        for l in s.lignes:
            w.writerow([fmt(v) for v in l])
    return buf.getvalue()


def vers_xlsx(rapport, entreprise="MaintPro"):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Résumé"
    ws["A1"] = rapport.titre
    ws["A1"].font = Font(size=16, bold=True, color="1C2330")
    ws["A2"] = rapport.sous_titre
    ws["A3"] = f"{entreprise} – généré le {timezone.localtime():%d/%m/%Y %H:%M}"
    ws["A3"].font = Font(italic=True, color="6B7587")
    r = 5
    for lib, val in rapport.resume:
        ws.cell(r, 1, lib).font = Font(bold=True)
        c = ws.cell(r, 2, float(val) if isinstance(val, Decimal) else val)
        c.alignment = Alignment(horizontal="left")
        r += 1
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 26

    entete = PatternFill("solid", fgColor="1C2330")
    pris = {"Résumé"}
    for s in rapport.sections:
        nom = "".join(ch for ch in s.titre if ch not in '[]:*?/\\')[:31] or "Données"
        base, i = nom, 2
        while nom in pris:
            nom = f"{base[:28]}_{i}"
            i += 1
        pris.add(nom)
        sh = wb.create_sheet(nom)
        sh.append(s.colonnes)
        for c in sh[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = entete
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for l in s.lignes:
            sh.append([float(v) if isinstance(v, Decimal) else
                       (timezone.localtime(v).replace(tzinfo=None) if isinstance(v, datetime) and timezone.is_aware(v) else v)
                       for v in l])
        for ci, col in enumerate(s.colonnes, 1):
            largeur = max([len(str(col))] + [len(fmt(l[ci - 1])) for l in s.lignes[:200]] + [8])
            sh.column_dimensions[get_column_letter(ci)].width = min(largeur + 3, 48)
            for row in sh.iter_rows(min_row=2, min_col=ci, max_col=ci):
                for c in row:
                    if isinstance(c.value, float):
                        c.number_format = "#,##0.00"
                    elif isinstance(c.value, datetime):
                        c.number_format = "DD/MM/YYYY HH:MM"
                    elif isinstance(c.value, date):
                        c.number_format = "DD/MM/YYYY"
        sh.freeze_panes = "A2"
        sh.auto_filter.ref = sh.dimensions
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf_texte(t):
    return str(t).replace("→", "->").replace("≈", "~").replace("≤", "<=").replace("≥", ">=").replace("✔", "Oui")


def vers_pdf(rapport, entreprise="MaintPro"):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    sortie = io.BytesIO()
    doc = SimpleDocTemplate(sortie, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=rapport.titre, author=entreprise)
    st = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=st["Title"], fontSize=18, textColor=colors.HexColor("#1c2330"), alignment=0)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], fontSize=12, textColor=colors.HexColor("#d9730d"), spaceBefore=10)
    pt = ParagraphStyle("pt", parent=st["BodyText"], fontSize=7.5, leading=9)
    pth = ParagraphStyle("pth", parent=pt, textColor=colors.white, fontName="Helvetica-Bold")
    ptr = ParagraphStyle("ptr", parent=pt, alignment=2)
    gris = colors.HexColor("#6b7587")

    el = [Paragraph(_pdf_texte(rapport.titre), h1),
          Paragraph(_pdf_texte(f"{rapport.sous_titre} – {entreprise} – généré le {timezone.localtime():%d/%m/%Y %H:%M}"),
                    ParagraphStyle("sub", parent=st["BodyText"], textColor=gris, fontSize=9)), Spacer(1, 6)]
    if rapport.resume:
        data = [[Paragraph(f"<b>{_pdf_texte(l)}</b>", pt), Paragraph(_pdf_texte(fmt(v)), pt)] for l, v in rapport.resume]
        t = Table(data, colWidths=[75 * mm, 60 * mm], hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f5f7")),
                               ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#e3e6ec")),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        el += [t, Spacer(1, 6)]
    largeur = landscape(A4)[0] - 24 * mm
    for s in rapport.sections:
        el.append(Paragraph(_pdf_texte(s.titre), h2))
        if not s.lignes:
            el.append(Paragraph("Aucune donnée pour cette période.", pt))
            continue
        nb = len(s.colonnes)
        data = [[Paragraph(_pdf_texte(c), pth) for c in s.colonnes]]
        for l in s.lignes:
            data.append([Paragraph(_pdf_texte(fmt(v)), ptr if est_nombre(v) else pt) for v in l])
        t = Table(data, colWidths=[largeur / nb] * nb, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1c2330")),
                 ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#e3e6ec")),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        for i in range(2, len(data), 2):
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f8f9fb")))
        t.setStyle(TableStyle(style))
        el.append(t)

    def pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(gris)
        canvas.drawString(12 * mm, 8 * mm, _pdf_texte(f"{entreprise} – {rapport.titre}"))
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(el, onFirstPage=pied, onLaterPages=pied)
    return sortie.getvalue()
