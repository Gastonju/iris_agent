"""La fiche d'une société en texte simple, pour une IA : les mêmes phrases que l'écran.

Une IA lit mal un tableau et se trompe dans un calcul. Chaque chiffre est donc déjà écrit en
entier, avec son habitude et ses semblables à côté. Rien n'est ajouté : ce que l'IA lit est ce que
la personne voit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from shared.i18n import tr
from shared.launcher.company_study import StudyTexts
from shared.launcher.company_texts import CATEGORY_LABELS, DASH, CompanyTexts, FigureTexts

_ANGLES = (
    ("1. Son activité", "activity"),
    ("2. Sa santé financière", "health"),
    ("3. Son prix", "price"),
)


def write_company_brief(
    document: Mapping[str, Any], notices: Sequence[str], *, is_short: bool = False
) -> tuple[str, ...]:
    """Écrit la fiche en morceaux, le plus utile d'abord : une IA pressée n'en lit que le début.

    Args:
        document: La fiche.
        notices: Mentions demandées par les fournisseurs des données.
        is_short: Laisse de côté ce que veut dire chaque indicateur, pour une IA qui lit peu.

    Returns:
        Un texte par morceau, son titre sur la première ligne. Le premier dit qui est la société,
        ce que la fiche n'est pas, et d'où viennent les chiffres.

    Raises:
        ValueError: Elle est écrite pour une autre version d'Iris.
    """
    texts = CompanyTexts(document)
    study, years = texts.study, texts.years()
    shown: set[str] = set()
    needs = study.needs()
    parts = [
        _part(
            texts.name,
            (
                texts.subtitle,
                texts.period,
                texts.calculated,
                *(f"{title} : {value} ({note})" for title, value, note in texts.facts()),
                texts.disclaimer,
                texts.source,
                *notices,
            ),
        ),
        *(
            _part(tr(title), _figures(texts.angle(angle), shown, is_short))
            for title, angle in _ANGLES
        ),
        _part(tr("Santé et prix, en une phrase"), (study.shares(), study.usual_price())),
        _part(tr("4. Sa vie en bourse"), study.behaviour()),
        _part(tr("5. Ce qui peut changer"), texts.ahead()),
        _part(
            tr("À vérifier dans les comptes"),
            (
                *(f"{w.title} : {w.reading} {w.limits}" for w in texts.warnings()),
                texts.checks_text(),
            ),
        ),
        _part(
            tr("Ce que son prix raconte"),
            (
                *study.moves(),
                needs.intro,
                *(f"{wanted} : {needed}" for wanted, needed in needs.cases),
                *needs.notes,
            ),
        ),
        _part(tr("Ce que font ses dirigeants"), _insiders(study)),
        _part(
            tr("Ce qui a changé en un an"),
            (f"{change.title}. {change.reading}" for change in texts.year_changes()),
        ),
        _part(
            tr("Ce qui a changé au dernier trimestre"),
            (f"{change.title}. {change.reading}" for change in texts.quarter_changes()),
        ),
        _part(
            tr("Ses derniers exercices"),
            (
                f"{title} : " + " ; ".join(f"{y} {a}" for y, a in zip(years[0], row, strict=True))
                for title, row in years[1]
            ),
        ),
        _part(tr("Limites et sources"), (texts.peers_text(), *texts.limits())),
        *(
            _part(tr(label), _figures(texts.category(category), shown, is_short))
            for category, label in CATEGORY_LABELS.items()
        ),
    ]
    return tuple(part for part in parts if part)


def _part(title: str, lines: Iterable[str]) -> str:
    """Un morceau, vide s'il n'a rien à dire."""
    kept = [line for line in lines if line]
    return "\n".join((f"## {title}", *kept)) if kept else ""


def _insiders(study: StudyTexts) -> tuple[str, ...]:
    sentences = study.insiders()
    return (*sentences, study.insiders_note(), study.insiders_source) if sentences else ()


def _figures(rows: Iterable[FigureTexts], shown: set[str], is_short: bool) -> list[str]:
    """Une ligne par indicateur connu. Celui d'un morceau précédent n'est pas répété."""
    lines, unknown = [], []
    for row in rows:
        if row.name in shown:
            continue
        shown.add(row.name)
        if row.value == DASH:
            unknown.append(row.name)
            continue
        beside = [
            f"{title} {value}"
            for title, value in (
                (tr("son habitude"), row.usual),
                (tr("ses semblables"), row.peers),
            )
            if value != DASH
        ]
        known = f"{row.name} : {row.value}" + (f" ({', '.join(beside)})" if beside else "")
        meaning = "" if is_short else row.meaning.rstrip(".")
        lines.append(". ".join(filter(None, (known, meaning, row.note))))
    if unknown:
        lines.append(tr("Inconnu : {names}.").format(names=", ".join(unknown)))
    return lines
