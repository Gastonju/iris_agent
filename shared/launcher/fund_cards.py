"""Cartes qui ouvrent les fonds : ce qu'ils contiennent, ce que ça coûte, ce qui les sépare.

Le contenu est une estimation, lue dans le rapport d'un fonds américain qui suit le même indice ou
un indice voisin. La page le dit, donne la date de ce rapport, et permet de l'ouvrir.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from shared.i18n import long_date, tr
from shared.launcher.country_names import country_of
from shared.launcher.dashboard import (
    RankedBar,
    make_chart_card,
    make_legend,
    make_ranked_bars,
)
from shared.launcher.fund_controls import (
    IndexFundItem,
    IndexPriceItem,
    InsideItem,
    OverlapItem,
    OwnedCompanyItem,
    OwnershipItem,
    PeersItem,
)
from shared.launcher.ideas_page import CURRENCY_LABELS, number, percent
from shared.launcher.securities_page import INCOME_LABELS
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_label,
    make_line,
    make_paragraph,
    make_rich_text,
)
from shared.ui_theme.theme import Theme

# Valeurs de `IndexFundItem.likeness`.
HIDDEN_HEDGE, _APART = "hedged", "apart"
_TOP = 10
_SHOWN_FUNDS = 6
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


def build_index_price_card(
    theme: Theme, index: str, price: IndexPriceItem, others: Mapping[str, float], followed: str
) -> Card:
    """Ce que coûtent les sociétés d'un indice, face à ce qu'elles gagnent.

    Args:
        theme: Thème actif.
        index: Son nom.
        price: Son prix.
        others: Années de bénéfices que coûtent les autres indices, par nom.
        followed: Indice que suit l'ETF de la page. Celui du prix peut n'en être qu'un voisin.
    """
    note = tr("Calculé par Iris avec les derniers comptes publiés, sur {share} du fonds.").format(
        share=percent(price.covered)
    )
    card, layout = _card(theme, tr("Ce que coûtent ses sociétés"), note)
    text = tr(
        "Ensemble, les sociétés du {index} valent {n} fois leurs bénéfices d'un an : c'est le "
        "nombre d'années de bénéfices actuels contenues dans leur prix."
    ).format(index=index, n=number(price.earnings_multiple, 1))
    if index != followed:
        near = tr("C'est un indice voisin de celui de cet ETF, {index}.").format(index=followed)
        text = f"{text} {near}"
    layout.addWidget(make_paragraph(text, theme.slate_700))
    if others:
        known = ", ".join(f"{name} {number(n, 1)}" for name, n in sorted(others.items()))
        text = tr("Pour comparer : {others}.").format(others=known)
        layout.addWidget(make_paragraph(text, theme.slate_700))
    text = tr(
        "Un chiffre plus haut veut dire que les acheteurs attendent plus de croissance, pas que "
        "c'est trop cher. Un chiffre bas n'est pas forcément une bonne affaire."
    )
    layout.addWidget(make_paragraph(text, theme.slate_500, size=12))
    return card


def build_peers_card(theme: Theme, peers: PeersItem) -> Card:
    """Les ETF qui suivent le même indice, et ce qui les sépare.

    Args:
        theme: Thème actif.
        peers: L'ETF de la page, et les autres.
    """
    count = len(peers.others)
    note = tr("{index} : Iris en connaît {n} autres.") if count > 1 else ""
    card, layout = _card(
        theme,
        tr("Les ETF du même indice"),
        (note or tr("{index} : Iris en connaît un autre.")).format(n=count, index=peers.own.index),
    )
    is_odd = peers.own.likeness in (HIDDEN_HEDGE, _APART)
    color = theme.amber_dark if is_odd else theme.slate_700
    layout.addWidget(make_paragraph(_own_text(peers.own), color))
    layout.addWidget(make_line(theme))
    title = make_label(tr("Écart par an"), color=theme.slate_500, size=12)
    layout.addWidget(title, 0, Qt.AlignmentFlag.AlignRight)
    for fund in peers.others[:_SHOWN_FUNDS]:
        parts = [fund.isin, tr(INCOME_LABELS[fund.income])]
        parts.append(tr("échangé sur {n} marchés").format(n=fund.places))
        if fund.likeness == HIDDEN_HEDGE:
            parts.append(tr("annule les mouvements du dollar"))
        layout.addLayout(_line(theme, fund.name, " · ".join(parts), _gap_text(fund)))
    text = tr(
        "Les plus échangés d'abord : ce n'est pas un classement. L'écart est mesuré sur un an de "
        "cours, par rapport au milieu de ceux qui gardent leurs dividendes. Il vient surtout des "
        "frais, et l'erreur possible est entre parenthèses. Pour ceux qui versent leurs "
        "dividendes, les cours seuls ne le disent pas."
    )
    layout.addWidget(make_paragraph(text, theme.slate_500, size=12))
    return card


def build_ownership_card(theme: Theme, ownership: OwnershipItem) -> Card:
    """Les sociétés que la personne possède vraiment, une fois ses fonds ouverts.

    Args:
        theme: Thème actif.
        ownership: Ce qu'elle possède.
    """
    note = tr("Iris ouvre tes fonds et additionne chaque société.")
    if len(ownership.largest) > 1:
        total = percent(sum(company.share for company in ownership.largest))
        weight = tr("Les {n} plus grosses pèsent {share} de ton argent.")
        note = f"{note} {weight.format(n=len(ownership.largest), share=total)}"
    title = tr("Ce que tu possèdes vraiment (estimation)")
    card, layout = make_chart_card(theme, title, info=" ".join((note, *_limits(ownership))))
    names = ((tr("En direct"), theme.chart[0]), (tr("À travers tes fonds"), theme.chart[1]))
    layout.addWidget(make_legend(theme, names))
    bars = [
        RankedBar(
            company.name,
            company.share,
            percent(company.share, decimals=1),
            # Écrit aussi : les deux couleurs se confondent pour certains yeux.
            _ways(company) if company.direct else "",
            first=company.direct,
            detail=_ways(company),
        )
        for company in ownership.largest
    ]
    layout.addWidget(make_ranked_bars(theme, bars))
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
    if ownership.unknown:
        layout.addWidget(make_paragraph(_limits(ownership)[-1], theme.slate_500, size=12))
    layout.addStretch(1)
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
    bars = [RankedBar(name, share, percent(share, decimals=1)) for name, share in parts]
    column.addWidget(make_ranked_bars(theme, bars))
    column.addStretch(1)
    return column


def _line(theme: Theme, name: str, note: str, figure: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(make_paragraph(name, theme.slate_700))
    if note:
        texts.addWidget(make_paragraph(note, theme.slate_500, size=11))
    row.addLayout(texts, 1)
    value = make_label(figure, color=theme.slate_900, size=13, bold=True)
    row.addWidget(value, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
    return row


def _own_text(fund: IndexFundItem) -> str:
    """Ce que ses cours disent de l'ETF de la page."""
    if fund.likeness == HIDDEN_HEDGE:
        return tr(
            "Attention : celui-ci annule les mouvements du dollar, et son nom ne le dit pas "
            "clairement. Iris l'a vu dans ses cours : il ne suit pas les autres."
        )
    if fund.gap is None or fund.margin is None:
        return (
            tr("Iris n'a pas assez de cours pour comparer celui-ci aux autres.")
            if fund.income == "kept"
            else tr(
                "Celui-ci verse ses dividendes : ses cours seuls ne disent pas s'il suit bien son "
                "indice."
            )
        )
    if abs(fund.gap) <= fund.margin:
        return tr(
            "Celui-ci a fait comme les autres : l'écart mesuré sur un an est trop petit pour être "
            "sûr."
        )
    text = (
        tr("Celui-ci fait {gap} de plus par an que le milieu des autres, à {margin} près.")
        if fund.gap > 0
        else tr("Celui-ci fait {gap} de moins par an que le milieu des autres, à {margin} près.")
    ).format(gap=percent(abs(fund.gap), decimals=1), margin=percent(fund.margin, decimals=1))
    if fund.likeness != _APART:
        return text
    return " ".join(
        (
            text,
            tr(
                "C'est trop pour des frais : il verse peut-être ses dividendes, ou annule les "
                "mouvements d'une monnaie. Vérifie dans son document d'informations clés."
            ),
        )
    )


def _gap_text(fund: IndexFundItem) -> str:
    if fund.gap is None or fund.margin is None:
        return "–"
    gap = percent(fund.gap, signed=True, decimals=1)
    return f"{gap} (±\u202f{percent(fund.margin, decimals=1)})"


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
