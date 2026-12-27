"""Carte « Ce qu'on lit partout, vérifié » : les liens souvent cités, et ce que l'année en dit.

Un lien qui déçoit reste affiché : ne garder que les bons ferait croire qu'on peut s'y fier.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from shared.i18n import tr
from shared.launcher.ideas_page import number
from shared.launcher.trends_controls import LinkCheckItem, TrendBookItem
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
)
from shared.ui_theme.theme import Theme

_MORE_PX = 78
_HOLDS = "holds"

# Textes sources en français, à traduire avec `tr()`. Pour chaque lien : pourquoi on en parle, et ce
# qui peut l'expliquer autrement.
LINK_REASONS = {
    "oil_and_canadian_dollar": (
        "Le Canada vend beaucoup de pétrole.",
        "Les taux d'intérêt du Canada et des États-Unis pèsent aussi sur cette monnaie.",
    ),
    "oil_and_norwegian_krone": (
        "La Norvège vend beaucoup de pétrole et de gaz.",
        "Cette petite monnaie suit aussi l'humeur des bourses.",
    ),
    "copper_and_australian_dollar": (
        "L'Australie vend des métaux, surtout du fer.",
        "Les achats de la Chine font bouger les deux.",
    ),
    "copper_and_china": (
        "La Chine achète une grande partie du cuivre du monde.",
        "Une mine qui s'arrête change le prix du cuivre sans rien changer à la Chine.",
    ),
    "gold_and_american_bonds": (
        "L'or ne verse pas d'intérêts : il attire plus quand les taux baissent, donc quand les "
        "obligations montent.",
        "La peur et les achats des banques centrales comptent aussi.",
    ),
    "dollar_and_emerging": (
        "Beaucoup de pays émergents doivent de l'argent en dollars : un dollar cher leur pèse.",
        "La Chine et les puces de Taïwan comptent beaucoup dans ces fonds.",
    ),
    "real_estate_and_bonds": (
        "L'immobilier s'achète à crédit : des taux plus bas l'aident, et font monter les "
        "obligations.",
        "Les loyers et les bureaux vides comptent aussi.",
    ),
    "banks_and_bonds": (
        "Une banque gagne souvent plus quand les taux montent, donc quand les obligations "
        "baissent.",
        "Quand l'économie va mal, ses clients remboursent moins bien.",
    ),
    "chips_and_intelligence": (
        "L'intelligence artificielle a besoin de puces.",
        "Les deux fonds contiennent souvent les mêmes sociétés : c'est en partie le même prix.",
    ),
    "intelligence_and_grids": (
        "Les centres de calcul consomment beaucoup d'électricité.",
        "Les réseaux se modernisent aussi pour d'autres raisons.",
    ),
    "intelligence_and_uranium": (
        "Le nucléaire est souvent cité pour alimenter les centres de calcul.",
        "Les décisions des États sur le nucléaire comptent aussi.",
    ),
    "oil_and_energy": (
        "Ces sociétés vendent du pétrole et du gaz.",
        "Elles gagnent aussi de l'argent en les transportant et en les transformant.",
    ),
}
VERDICTS = {
    _HOLDS: ("Il tient", "Il se voit toute l'année : {strength}."),
    "one_currency": (
        "Surtout la monnaie",
        "Il se voit en {currency} ({strength}), presque plus en {other} ({elsewhere}) : c'est "
        "surtout la monnaie qui bouge.",
    ),
    "broken": ("Il s'est défait", "{before} il y a plus de six mois, {half_year} depuis."),
    "recent": (
        "Récent",
        "{before} il y a plus de six mois, {half_year} depuis. Il peut repartir aussi vite.",
    ),
    "weak": ("Faible", "Trop faible pour compter dessus : {strength}."),
    "absent": ("Pas visible", "L'année écoulée ne le montre pas : {strength}."),
    "opposite": (
        "À l'envers",
        "L'année écoulée montre plutôt le contraire de ce qu'on lit : {strength}.",
    ),
}


def verdict_text(check: LinkCheckItem, currency: str, other: str) -> str:
    """Phrase qui dit ce que l'année montre d'un lien, avec ses chiffres.

    Args:
        check: Le lien.
        currency: Devise choisie.
        other: Devise où il est mesuré une deuxième fois.
    """
    return tr(VERDICTS[check.state][1]).format(
        strength=number(check.strength, 2),
        before=number(check.before, 2),
        half_year=number(check.half_year, 2),
        elsewhere="–" if check.elsewhere is None else number(check.elsewhere, 2),
        currency=currency,
        other=other,
    )


def figure_texts(check: LinkCheckItem, ahead: str, other: str) -> list[str]:
    """Toutes les mesures d'un lien, en petit.

    Args:
        check: Le lien.
        ahead: Nom du sujet qui a bougé avant l'autre, vide si aucun ne l'a fait.
        other: Devise où il est mesuré une deuxième fois.
    """
    figures = tr(
        "Sur un an : {strength}, et la vraie force est sans doute entre {low} et {high}. Six "
        "derniers mois : {half_year}. Trois derniers mois : {quarter}. Sans les journées "
        "extrêmes : {by_rank}. {steps} périodes de trois jours."
    ).format(
        strength=number(check.strength, 2),
        low=number(check.low, 2),
        high=number(check.high, 2),
        half_year=number(check.half_year, 2),
        quarter=number(check.quarter, 2),
        by_rank=number(check.by_rank, 2),
        steps=check.steps,
    )
    if check.elsewhere is not None:
        again = tr("Mesuré en {other} : {elsewhere}.")
        figures += " " + again.format(other=other, elsewhere=number(check.elsewhere, 2))
    if not ahead:
        return [figures, tr("Aucun des deux n'annonce ce que fera l'autre.")]
    first = tr(
        "Cette année, « {topic} » a bougé avant l'autre, y compris dans la moitié qui n'a pas "
        "servi à le découvrir. Rien ne dit que cela continuera."
    )
    return [figures, first.format(topic=ahead)]


class LinksCard(Card):
    """Un lien par ligne, avec ce qu'il faut en retenir."""

    def __init__(
        self,
        theme: Theme,
        book: TrendBookItem,
        currency: str,
        labels: Callable[[str], str],
        opened: Collection[str],
        toggle: Callable[[str], None],
    ) -> None:
        """Construit la carte.

        Args:
            theme: Thème actif.
            book: Les tendances, dans la devise choisie.
            currency: Cette devise.
            labels: Donne le nom d'un sujet.
            opened: Liens dont le détail est ouvert.
            toggle: Appelée avec un lien quand on ouvre ou ferme son détail.
        """
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._theme, self._labels, self._toggle = theme, labels, toggle
        self._currencies = (currency, book.other_currency)
        layout = fill_card(self)
        title = tr("Ce qu'on lit partout, vérifié")
        layout.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        explanation = tr(
            "1 : toujours ensemble ; 0 : aucun lien ; −1 : toujours à l'opposé. Mesuré sur un an, "
            "sans les mouvements de toute la bourse. Deux prix qui bougent ensemble ne disent pas "
            "lequel entraîne l'autre."
        )
        layout.addWidget(make_paragraph(explanation, theme.slate_500, size=12))
        for check in book.checks:
            layout.addWidget(make_line(theme))
            self._add(layout, check, check.link in opened)
        if not book.checks:
            layout.addWidget(make_line(theme))
            nothing = tr("Aucun lien n'a pu être mesuré cette nuit.")
            layout.addWidget(make_paragraph(nothing, theme.slate_600))

    def _add(self, layout: QVBoxLayout, check: LinkCheckItem, is_open: bool) -> None:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        title = QHBoxLayout()
        title.setSpacing(8)
        name = f"{self._labels(check.first)} · {self._labels(check.second)}"
        title.addWidget(make_label(name, color=theme.slate_900, size=14, bold=True))
        color = theme.teal if check.state == _HOLDS else theme.amber_dark
        title.addWidget(make_label(tr(VERDICTS[check.state][0]), color=color, size=12, bold=True))
        title.addStretch(1)
        texts.addLayout(title)
        texts.addWidget(make_paragraph(verdict_text(check, *self._currencies), theme.slate_700))
        row.addLayout(texts, 1)
        more = make_button(
            tr("Fermer") if is_open else tr("Détail"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setFixedWidth(_MORE_PX)
        more.setAccessibleName(f"{more.text()} : {name}")
        more.clicked.connect(lambda: self._toggle(check.link))
        row.addWidget(more)
        layout.addLayout(row)
        if is_open:
            self._add_detail(layout, check)

    def _add_detail(self, layout: QVBoxLayout, check: LinkCheckItem) -> None:
        why, otherwise = (tr(text) for text in LINK_REASONS[check.link])
        parts: Sequence[tuple[str, Sequence[str]]] = (
            (tr("Pourquoi on en parle"), (why,)),
            (tr("Ce qui peut l'expliquer autrement"), (otherwise,)),
            (
                tr("Les mesures"),
                figure_texts(
                    check, self._labels(check.ahead) if check.ahead else "", self._currencies[1]
                ),
            ),
        )
        for title, texts in parts:
            layout.addSpacing(6)
            layout.addWidget(make_label(title, color=self._theme.slate_500, size=12, bold=True))
            for text in texts:
                layout.addWidget(make_paragraph(text, self._theme.slate_900))
