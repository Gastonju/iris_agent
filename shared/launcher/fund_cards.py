"""Cartes qui ouvrent les fonds : ce que contient un ETF, et ce que la personne possède vraiment.

Tout y est une estimation, lue dans le rapport d'un fonds américain qui suit le même indice ou un
indice voisin. La page le dit, donne la date de ce rapport, et permet de l'ouvrir.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from shared.i18n import long_date, tr
from shared.launcher.country_names import country_of
from shared.launcher.fund_controls import InsideItem, OverlapItem, OwnedCompanyItem, OwnershipItem
from shared.launcher.ideas_page import CURRENCY_LABELS, number, percent
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_label,
    make_line,
    make_paragraph,
    make_rich_text,
)
from shared.ui_theme.theme import Theme

_TOP = 10
_SHOWN_PARTS = 5
# Présentes dans beaucoup de fonds, sans être proposées pour afficher les montants.
_OTHER_CURRENCIES = {
    "BRL": "Real brésilien",
    "DKK": "Couronne danoise",
    "HKD": "Dollar de Hong Kong",
    "INR": "Roupie indienne",
    "KRW": "Won sud-coréen",
    "NOK": "Couronne norvégienne",
    "SEK": "Couronne suédoise",
    "SGD": "Dollar de Singapour",
    "TWD": "Dollar taïwanais",
}
# Avoir deux fonds aussi proches ne change presque rien à avoir l'un des deux.
_NEARLY_THE_SAME = 0.8


def currency_name(code: str) -> str:
    """Nom d'une monnaie dans la langue d'Iris, ou son code si elle est rare.

    Args:
        code: Ses trois lettres.
    """
    return tr((CURRENCY_LABELS | _OTHER_CURRENCIES).get(code, code))


def build_inside_card(theme: Theme, inside: InsideItem) -> Card:
    """Ce que contient un ETF.

    Args:
        theme: Thème actif.
        inside: Son contenu.
    """
    contents = inside.contents
    top = contents.largest[:_TOP]
    note = tr("{n} sociétés. Les {top} plus grosses pèsent {share} du fonds.").format(
        n=number(contents.companies, 0),
        top=len(top),
        share=percent(sum(company.weight for company in top)),
    )
    card, layout = _card(theme, tr("Ce qu'il y a dedans (estimation)"), note)
    columns = QHBoxLayout()
    columns.setSpacing(32)
    companies = [(company.name, company.weight) for company in top]
    columns.addLayout(_column(theme, tr("Les plus grosses sociétés"), companies), 3)
    others = QVBoxLayout()
    others.setSpacing(14)
    for title, shares, name in (
        (tr("Pays"), contents.countries, _country),
        (tr("Monnaies"), contents.currencies, currency_name),
    ):
        # Une seule part vaut 100 % : la carte précédente a déjà dit laquelle.
        if len(shares) > 1:
            others.addLayout(_column(theme, title, _main_parts(shares, name)))
    if others.count():
        others.addStretch(1)
        columns.addLayout(others, 2)
    layout.addLayout(columns)
    layout.addWidget(make_rich_text(_origin(theme, inside), theme.slate_600, size=12))
    if inside.is_by_contract:
        text = tr(
            "Cet ETF reçoit sans doute le résultat de l'indice par contrat (« swap ») : il peut "
            "détenir d'autres actions, mais c'est bien l'indice qui fait bouger son cours."
        )
        layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
    return card


def build_ownership_card(theme: Theme, ownership: OwnershipItem) -> Card:
    """Les sociétés que la personne possède vraiment, une fois ses fonds ouverts.

    Args:
        theme: Thème actif.
        ownership: Ce qu'elle possède.
    """
    total = percent(sum(company.share for company in ownership.largest))
    note = tr(
        "Iris ouvre tes fonds et additionne chaque société. Les {n} plus grosses pèsent {share} de "
        "ton argent."
    ).format(n=len(ownership.largest), share=total)
    card, layout = _card(theme, tr("Ce que tu possèdes vraiment (estimation)"), note)
    for company in ownership.largest:
        layout.addLayout(_row(theme, company.name, company.share, _ways(company)))
    if ownership.overlaps:
        layout.addWidget(make_line(theme))
        layout.addWidget(
            make_paragraph(tr("Tes fonds se ressemblent-ils ?"), theme.slate_900, bold=True)
        )
        for overlap in ownership.overlaps:
            layout.addWidget(make_paragraph(_overlap_text(overlap), theme.slate_700))
        if any(o.is_same_index or o.share >= _NEARLY_THE_SAME for o in ownership.overlaps):
            text = tr(
                "Quand deux fonds sont presque identiques, avoir les deux n'étale pas plus "
                "ton risque."
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark, size=12))
    for text in _limits(ownership):
        layout.addWidget(make_paragraph(text, theme.slate_500, size=12))
    return card


def _card(theme: Theme, title: str, note: str) -> tuple[Card, QVBoxLayout]:
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = fill_card(card)
    layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
    layout.addWidget(make_paragraph(note, theme.slate_600, size=12))
    return card, layout


def _column(theme: Theme, title: str, parts: Iterable[tuple[str, float]]) -> QVBoxLayout:
    column = QVBoxLayout()
    column.setSpacing(6)
    column.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
    for name, share in parts:
        column.addLayout(_row(theme, name, share))
    column.addStretch(1)
    return column


def _row(theme: Theme, name: str, share: float, note: str = "") -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(make_paragraph(name, theme.slate_700))
    if note:
        texts.addWidget(make_paragraph(note, theme.slate_500, size=11))
    row.addLayout(texts, 1)
    value = make_label(percent(share, decimals=1), color=theme.slate_900, size=13, bold=True)
    row.addWidget(value, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
    return row


def _country(code: str) -> str:
    return country_of(code) if code else tr("Pays inconnu")


def _main_parts(shares: Mapping[str, float], name: Callable[[str], str]) -> list[tuple[str, float]]:
    """Les plus grosses parts, et tout le reste en une ligne."""
    ordered = sorted(shares.items(), key=lambda part: -part[1])
    main = [(name(code), share) for code, share in ordered[:_SHOWN_PARTS]]
    rest = sum(share for _, share in ordered[_SHOWN_PARTS:])
    return [*main, (tr("Le reste"), rest)] if rest else main


def _origin(theme: Theme, inside: InsideItem) -> str:
    """D'où vient l'estimation, avec un lien vers le document."""
    contents = inside.contents
    text = (
        tr("D'après {fund}, un fonds américain qui suit le même indice, {index} : {report}.")
        if inside.index.is_same
        else tr(
            "D'après {fund}, un fonds américain qui suit un indice voisin de {index} : les plus "
            "gros noms sont les mêmes, les parts peuvent différer. Source : {report}."
        )
    )
    shown = tr("son rapport du {day}").format(day=long_date(contents.day))
    link = f'<a href="{escape(contents.page)}" style="color: {theme.teal}">{escape(shown)}</a>'
    return text.format(fund=escape(contents.fund), index=escape(inside.index.name), report=link)


def _ways(company: OwnedCompanyItem) -> str:
    """Par où elle est possédée."""
    ways = []
    if company.direct:
        ways.append(tr("{share} en direct").format(share=percent(company.direct, decimals=1)))
    if company.funds:
        ways.append(
            tr("à travers {n} fonds").format(n=company.funds)
            if company.funds > 1
            else tr("à travers un fonds")
        )
    return tr(" et ").join(ways)


def _overlap_text(overlap: OverlapItem) -> str:
    share = percent(overlap.share)
    if overlap.is_same_index:
        text = tr("{first} et {second} suivent le même indice.")
    elif overlap.is_rough:
        text = tr("{first} et {second} : autour de {share} en commun.")
    else:
        text = tr("{first} et {second} : au moins {share} en commun.")
    return text.format(first=overlap.first, second=overlap.second, share=share)


def _limits(ownership: OwnershipItem) -> list[str]:
    texts = [
        tr(
            "D'après des fonds américains qui suivent les mêmes indices que les tiens, ou des "
            "indices voisins. Le détail et la date sont dans la fiche de chaque fonds."
        )
    ]
    if ownership.unknown:
        text = tr("Contenu inconnu, donc non compté : {names}. Soit {share} de ton argent.")
        texts.append(
            text.format(names=", ".join(ownership.unknown), share=percent(1 - ownership.covered))
        )
    return texts
