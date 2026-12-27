"""Le rapport d'une société, à enregistrer en PDF : la même fiche que l'écran, mise en page."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

from shared.i18n import tr
from shared.launcher.company_study import StudyTexts
from shared.launcher.company_texts import (
    CATEGORY_LABELS,
    ChangeTexts,
    CompanyTexts,
    FigureTexts,
)

_MARGIN_MM = 16.0
_DOTS_PER_INCH = 96
_PDF_END = b"%%EOF"
_STYLE = """
body { font-family: 'Segoe UI', 'Helvetica Neue', Arial; font-size: 9pt; color: #1e293b; }
h1 { font-size: 18pt; margin-bottom: 0; }
h2 { font-size: 12pt; color: #0f766e; margin-top: 16px; margin-bottom: 4px; }
p { margin-top: 3px; margin-bottom: 3px; }
th { color: #64748b; font-size: 8pt; font-weight: normal; }
.small { color: #64748b; font-size: 7.5pt; }
"""


def save_report(texts: CompanyTexts, notices: Sequence[str], path: Path) -> bool:
    """Écrit le rapport dans un fichier PDF.

    Args:
        texts: La fiche.
        notices: Mentions demandées par les fournisseurs des données.
        path: Fichier à créer. S'il existe, la personne a déjà accepté de le remplacer.

    Returns:
        Faux si le fichier n'a pas pu être écrit. Celui qui y était, s'il y en avait un, y est
        encore.
    """
    draft = path.with_name(f"{path.name}.part")
    try:
        _print(texts, notices, draft)
        # Qt ne dit pas si l'écriture a réussi : un disque plein laisse un fichier sans sa fin.
        if not draft.read_bytes().rstrip().endswith(_PDF_END):
            return False
        draft.replace(path)
        return True
    except OSError:
        return False
    finally:
        draft.unlink(missing_ok=True)


def _print(texts: CompanyTexts, notices: Sequence[str], path: Path) -> None:
    writer = QPdfWriter(str(path))
    writer.setTitle(texts.name)
    writer.setCreator("Iris")
    writer.setResolution(_DOTS_PER_INCH)
    margins = QMarginsF(_MARGIN_MM, _MARGIN_MM, _MARGIN_MM, _MARGIN_MM)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(margins, QPageLayout.Unit.Millimeter)
    document = QTextDocument()
    document.setDefaultStyleSheet(_STYLE)
    document.setHtml(report_html(texts, notices))
    # Sans cette taille, Qt ajoute ses propres marges à celles de la page.
    document.documentLayout().setPaintDevice(writer)
    document.setPageSize(QSizeF(writer.width(), writer.height()))
    document.print_(writer)


def report_html(texts: CompanyTexts, notices: Sequence[str]) -> str:
    """Contenu du rapport. Tout ce qui vient des comptes est échappé.

    Args:
        texts: La fiche.
        notices: Mentions demandées par les fournisseurs des données.
    """
    facts = "".join(
        f"<td><span class='small'>{escape(title)}</span><br><b>{escape(value)}</b>"
        f"<br><span class='small'>{escape(note)}</span></td>"
        for title, value, note in texts.facts()
    )
    years, amounts = texts.years()
    parts = [
        f"<h1>{escape(texts.name)}</h1>",
        _paragraph(texts.subtitle),
        _paragraph(texts.period),
        _paragraph(texts.calculated),
        _paragraph(texts.disclaimer, "small"),
        f"<table width='100%' cellpadding='4'><tr>{facts}</tr></table>",
        _heading(tr("1. Son activité")),
        _figures(texts.angle("activity")),
        _heading(tr("2. Sa santé financière")),
        _figures(texts.angle("health")),
        _paragraph(texts.study.shares()),
        _heading(tr("3. Son prix")),
        _figures(texts.angle("price")),
        _paragraph(texts.study.usual_price()),
        _heading(tr("4. Sa vie en bourse")),
        *map(_paragraph, texts.study.behaviour()),
        _heading(tr("5. Ce qui peut changer")),
        *map(_paragraph, texts.ahead()),
        *_price_story(texts.study),
        *_insiders(texts.study),
        *_changes(tr("Ce qui a changé en un an"), texts.year_changes()),
        *_changes(tr("Ce qui a changé au dernier trimestre"), texts.quarter_changes()),
        _heading(tr("À vérifier dans les comptes")),
        *_warnings(texts),
        _heading(tr("Ses derniers exercices")),
        _table(("", *years), [(title, *row) for title, row in amounts]),
    ]
    for category, label in CATEGORY_LABELS.items():
        if rows := texts.category(category):
            parts += [_heading(tr(label)), _figures(rows)]
    parts += [
        _heading(tr("Limites et sources")),
        *(_paragraph(text, "small") for text in (texts.peers_text(), *texts.limits())),
        _paragraph(texts.source, "small"),
        *(_paragraph(notice, "small") for notice in notices),
    ]
    return f"<body>{''.join(parts)}</body>"


def _price_story(study: StudyTexts) -> list[str]:
    needs = study.needs()
    parts = [_heading(tr("Ce que son prix raconte")), *map(_paragraph, study.moves())]
    parts.append(_paragraph(needs.intro))
    if needs.cases:
        titles = ("", *(wanted for wanted, _ in needs.cases))
        needed = (tr("Ce qu'il faut"), *(needed for _, needed in needs.cases))
        parts.append(_table(titles, [needed]))
    return [*parts, *(_paragraph(note, "small") for note in needs.notes)]


def _insiders(study: StudyTexts) -> list[str]:
    sentences = study.insiders()
    if not sentences:
        return []
    return [
        _heading(tr("Ce que font ses dirigeants")),
        *map(_paragraph, sentences),
        _paragraph(f"{study.insiders_note()} {study.insiders_source}", "small"),
    ]


def _heading(text: str) -> str:
    return f"<h2>{escape(text)}</h2>"


def _paragraph(text: str, style: str = "") -> str:
    if not text:
        return ""
    return f"<p class='{style}'>{escape(text)}</p>"


def _figures(rows: Iterable[FigureTexts]) -> str:
    titles = ("", tr("Aujourd'hui"), tr("Son habitude"), tr("Ses semblables"))
    return _table(
        titles,
        [(row.name, row.value, row.usual, row.peers) for row in rows],
        [" ".join(filter(None, (row.meaning, row.note))) for row in rows],
    )


def _table(titles: Sequence[str], rows: Sequence[Sequence[str]], notes: Sequence[str] = ()) -> str:
    """Tableau dont la première colonne est à gauche, avec une explication sous chaque nom."""
    head = "".join(f"<th align='right'>{escape(title)}</th>" for title in titles[1:])
    lines = [f"<tr><th align='left'>{escape(titles[0])}</th>{head}</tr>"]
    for number, (name, *cells) in enumerate(rows):
        note = f"<br><span class='small'>{escape(notes[number])}</span>" if notes else ""
        values = "".join(f"<td align='right'>{escape(cell)}</td>" for cell in cells)
        lines.append(f"<tr><td>{escape(name)}{note}</td>{values}</tr>")
    return f"<table width='100%' cellpadding='3' cellspacing='0'>{''.join(lines)}</table>"


def _changes(title: str, changes: Sequence[ChangeTexts]) -> list[str]:
    if not changes:
        return []
    signs = {True: "+", False: "−", None: "·"}
    return [
        _heading(title),
        *(_paragraph(f"{signs[c.is_better]}  {c.title}. {c.reading}") for c in changes),
    ]


def _warnings(texts: CompanyTexts) -> list[str]:
    found = [
        f"<p><b>{escape(w.title)}</b><br>{escape(w.reading)} {escape(w.limits)}</p>"
        for w in texts.warnings()
    ]
    return [*found, _paragraph(texts.checks_text())]
