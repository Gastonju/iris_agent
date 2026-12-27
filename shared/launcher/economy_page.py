"""Onglet « Économie » du Portfolio : les chiffres officiels qui pèsent sur presque tout.

Chaque chiffre a sa date. Ce qu'il change d'habitude pour un placement est dit à côté, comme une
habitude et jamais comme une annonce : ces chiffres sont connus de tous, donc déjà dans les prix.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, timedelta

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, month_and_year, tr
from shared.launcher.economy_controls import (
    CountryItem,
    EconomyBookItem,
    LevelItem,
    PositionItem,
    RatesItem,
)
from shared.launcher.ideas_page import number, percent
from shared.launcher.module_screen import build_paused_card
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.trends_page import TOPIC_LABELS, crowd_text
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_pill,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_POINT = 0.01
_TRACK_PX, _TRACK_HEIGHT_PX, _DOT_PX = 160, 14, 10.0
# Les banques centrales visent 2 % de hausse des prix par an, aux États-Unis comme en Europe.
_TARGET = 0.02
_USUAL = "usual"
# Au-delà, un chiffre qui sort chaque jour, ou deux fois par semaine, n'est plus le dernier.
_OLD_RATES, _OLD_BETS = timedelta(days=7), timedelta(days=10)

# Textes sources en français, à traduire avec `tr()`.
ZONE_LABELS = {"euro_area": "Zone euro", "united_states": "États-Unis"}
PLACE_LABELS = {
    "EA": "Zone euro",
    "US": "États-Unis",
    "FR": "France",
    "DE": "Allemagne",
    "IT": "Italie",
    "ES": "Espagne",
    "BE": "Belgique",
    "GB": "Royaume-Uni",
    "CH": "Suisse",
    "NO": "Norvège",
    "CA": "Canada",
    "AU": "Australie",
    "JP": "Japon",
    "CN": "Chine",
    "IN": "Inde",
    "KR": "Corée du Sud",
    "BR": "Brésil",
    "ZA": "Afrique du Sud",
}
RATE_TEXTS = {
    "up": (
        "À dix ans, le taux a monté de {change} en un an. Les obligations déjà émises ont donc "
        "perdu de la valeur, surtout les plus longues."
    ),
    "down": (
        "À dix ans, le taux a baissé de {change} en un an. Les obligations déjà émises ont donc "
        "pris de la valeur, surtout les plus longues."
    ),
    "stable": "À dix ans, le taux n'a presque pas bougé en un an.",
    "unknown": "Iris ne connaît pas le taux à dix ans d'il y a un an.",
}
CROWD_LABELS = {
    "more_buying": "Bien plus acheteurs que d'habitude",
    "less_buying": "Bien moins acheteurs que d'habitude",
    _USUAL: "Comme d'habitude",
}
# Selon la zone où l'argent rapporte le plus.
GAP_TEXTS = {
    "united_states": (
        "Placé trois mois, l'argent rapporte {gap} de plus en dollars qu'en euros. Ce n'est pas un "
        "cadeau : si le dollar baisse, il peut tout reprendre."
    ),
    "euro_area": (
        "Placé trois mois, l'argent rapporte {gap} de plus en euros qu'en dollars. Ce n'est pas un "
        "cadeau : si l'euro baisse, il peut tout reprendre."
    ),
}


def why_no_economy(portfolio: PortfolioControls) -> tuple[str, str] | None:
    """Pourquoi aucun chiffre n'est montré : un titre et une phrase, `None` s'il y en a.

    Args:
        portfolio: Le module, allumé.
    """
    if portfolio.economy is not None:
        return None
    if portfolio.status is ModuleStatus.STARTING:
        return tr("Iris va chercher les chiffres de l'économie…"), ""
    return tr("Pas encore de chiffres"), tr(
        "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
        "si ton ordinateur est connecté à Internet."
    )


def points(change: float, *, signed: bool = False) -> str:
    """Écart entre deux taux, comme « 0,9 point »."""
    size = number(change / _POINT, 1, signed=signed)
    return tr("{n} points" if abs(round(change / _POINT, 1)) >= 2 else "{n} point").format(n=size)


class EconomyPage(QWidget):
    """Les taux, la hausse des prix, la croissance, et où sont les fonds qui parient."""

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, today: Callable[[], date] = date.today
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            today: Date du jour.
        """
        super().__init__()
        self._theme, self._portfolio, self._today = theme, portfolio, today
        self._shows_all = False
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._show()
        portfolio.changed.connect(self._show)

    def _show(self) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        if self._portfolio.status is ModuleStatus.PAUSED:
            text = tr("Iris ne va plus chercher les chiffres de l'économie.")
            return [build_paused_card(self._theme, self._portfolio, text)]
        why, book = why_no_economy(self._portfolio), self._portfolio.economy
        if why or book is None:
            return [build_message_card(self._theme, *(why or ("", "")))]
        intro = tr(
            "Les chiffres officiels qui pèsent sur presque tous les placements. Tout le monde les "
            "connaît déjà : ils servent à comprendre, pas à deviner la suite."
        )
        cards = (
            self._rates(book.rates) if book.rates else None,
            self._inflation(book) if book.inflation else None,
            self._positions(book) if book.positions or book.gas else None,
            self._countries(book.countries) if book.countries else None,
        )
        return [
            make_paragraph(intro, self._theme.slate_500),
            *(card for card in cards if card is not None),
            self._small_print(),
        ]

    def _card(self, title: str, explanation: str) -> tuple[Card, QVBoxLayout]:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
        layout.addWidget(make_paragraph(explanation, theme.slate_600))
        return card, layout

    def _grid(self, layout: QVBoxLayout, titles: Sequence[str]) -> QGridLayout:
        """Tableau dont la première colonne prend toute la place, et les autres sont à droite."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        for column, title in enumerate(titles, start=1):
            label = make_label(title, color=self._theme.slate_500, size=11)
            grid.addWidget(label, 0, column, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(grid)
        return grid

    # ─── Taux ─────────────────────────────────────────────────────────────────

    def _rates(self, zones: Sequence[RatesItem]) -> QWidget:
        card, layout = self._card(
            tr("Ce que rapporte l'argent prêté aux États"),
            tr(
                "C'est le minimum à battre : un placement risqué qui rapporte moins ne paie pas "
                "son risque."
            ),
        )
        grid = self._grid(layout, (tr("3 mois"), tr("2 ans"), tr("10 ans")))
        for row, rates in enumerate(zones, start=1):
            grid.addWidget(self._zone(rates), row, 0, Qt.AlignmentFlag.AlignTop)
            for column, level in enumerate(
                (rates.short, rates.two_years, rates.ten_years), start=1
            ):
                grid.addWidget(self._level(level), row, column, Qt.AlignmentFlag.AlignRight)
        for rates in zones:
            layout.addWidget(make_line(self._theme))
            title = make_label(tr(ZONE_LABELS[rates.zone]), color=self._theme.slate_500, size=12)
            layout.addWidget(title)
            for text in _rate_texts(rates):
                layout.addWidget(make_paragraph(text, self._theme.slate_900))
        if gap := _gap_text(zones):
            layout.addWidget(make_line(self._theme))
            layout.addWidget(make_paragraph(gap, self._theme.slate_900))
        return card

    def _zone(self, rates: RatesItem) -> QWidget:
        """Une zone, et la date de ses chiffres : la plus ancienne, s'ils n'ont pas tous la même."""
        cell = QWidget()
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        name = tr(ZONE_LABELS[rates.zone])
        layout.addWidget(make_label(name, color=self._theme.slate_900, bold=True))
        levels = (rates.short, rates.two_years, rates.ten_years, rates.policy, rates.real)
        oldest = min(level.day for level in levels if level is not None)
        text = tr("Au {day}").format(day=long_date(oldest))
        layout.addWidget(self._dated(text, oldest, _OLD_RATES))
        return cell

    def _dated(self, text: str, day: date, longest: timedelta) -> QWidget:
        """Texte avec sa date, signalé quand Iris aurait dû recevoir plus récent."""
        theme = self._theme
        if self._today() - day <= longest:
            return make_paragraph(text, theme.slate_500, size=11)
        late = tr("Iris n'a rien reçu de plus récent.")
        return make_paragraph(f"{text}. {late}", theme.amber_dark, size=11)

    def _level(self, level: LevelItem) -> QWidget:
        """Un taux, et son évolution sur un an en dessous."""
        theme = self._theme
        cell = QWidget()
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        value = make_label(percent(level.value, decimals=2), color=theme.slate_900, bold=True)
        layout.addWidget(value, 0, Qt.AlignmentFlag.AlignRight)
        if level.year_ago is not None:
            change = points(level.value - level.year_ago, signed=True)
            text = tr("{change} en un an").format(change=change)
            layout.addWidget(make_label(text, color=theme.slate_500, size=11))
        return cell

    # ─── Prix ─────────────────────────────────────────────────────────────────

    def _inflation(self, book: EconomyBookItem) -> QWidget:
        card, layout = self._card(
            tr("La hausse des prix"),
            tr(
                "Les banques centrales visent {target} par an. Quand les prix montent plus vite, "
                "elles gardent souvent des taux élevés, et l'argent qui dort perd de sa valeur."
            ).format(target=percent(_TARGET)),
        )
        grid = self._grid(layout, (tr("Sur un an"), tr("Un an plus tôt"), tr("Mois")))
        for row, found in enumerate(book.inflation, start=1):
            theme, level = self._theme, found.level
            is_high = level.value > _TARGET + _POINT
            self._fill_row(
                grid,
                row,
                tr(PLACE_LABELS.get(found.place, found.place)),
                (
                    (percent(level.value, decimals=1), theme.amber_dark if is_high else ""),
                    ("–" if level.year_ago is None else percent(level.year_ago, decimals=1), ""),
                    (month_and_year(level.day), ""),
                ),
            )
        return card

    def _fill_row(
        self, grid: QGridLayout, row: int, name: str, cells: Sequence[tuple[str, str]]
    ) -> None:
        """Une ligne : son nom, puis chaque texte avec sa couleur, vide pour la couleur normale."""
        theme = self._theme
        grid.addWidget(make_label(name, color=theme.slate_900), row, 0)
        for column, (text, color) in enumerate(cells, start=1):
            label = make_label(text, color=color or theme.slate_700, bold=column == 1)
            grid.addWidget(label, row, column, Qt.AlignmentFlag.AlignRight)

    # ─── Paris des fonds ──────────────────────────────────────────────────────

    def _positions(self, book: EconomyBookItem) -> QWidget:
        """Les sujets où ils penchent le plus d'abord, les autres sur demande."""
        theme = self._theme
        card, layout = self._card(
            tr("Où sont les fonds qui parient"),
            tr(
                "Deux fois par semaine, les États-Unis publient ce que les fonds spéculatifs ont "
                "acheté et vendu à terme. Quand ils penchent beaucoup plus que d'habitude d'un "
                "côté, un changement d'avis peut faire bouger le prix très vite dans l'autre sens."
            ),
        )
        ranked = sorted(book.positions, key=lambda found: abs(found.rank - 0.5), reverse=True)
        crowded = [found for found in ranked if found.crowd != _USUAL]
        shown = ranked if self._shows_all else crowded
        for position in shown:
            layout.addWidget(make_line(theme))
            self._add_position(layout, position)
        if not shown:
            text = tr("Aucun sujet suivi n'est dans ce cas cette semaine.")
            layout.addWidget(make_paragraph(text, theme.slate_600))
        if len(shown) < len(ranked):
            button = make_button(
                tr("Voir les {n} sujets").format(n=len(ranked)),
                bg=theme.bg_card,
                fg=theme.slate_700,
                border=theme.slate_200,
            )
            button.clicked.connect(self._show_all)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        if book.gas:
            layout.addWidget(make_line(theme))
            is_more = book.gas.from_usual >= 0
            text = tr(
                "Gaz en réserve aux États-Unis au {day} : {gap} de plus que d'habitude à cette "
                "date. Une réserve pleine pèse souvent sur le prix."
                if is_more
                else "Gaz en réserve aux États-Unis au {day} : {gap} de moins que d'habitude à "
                "cette date. Une réserve basse soutient souvent le prix."
            )
            gap = percent(abs(book.gas.from_usual), decimals=1)
            text = text.format(day=long_date(book.gas.day), gap=gap)
            layout.addWidget(make_paragraph(text, theme.slate_900))
        return card

    def _show_all(self) -> None:
        self._shows_all = True
        self._show()

    def _add_position(self, layout: QVBoxLayout, position: PositionItem) -> None:
        theme = self._theme
        row = QGridLayout()
        row.setHorizontalSpacing(16)
        row.setVerticalSpacing(2)
        row.setColumnStretch(1, 1)
        name = tr(TOPIC_LABELS[position.topic])
        row.addWidget(make_label(name, color=theme.slate_900, bold=True), 0, 0)
        is_crowded = position.crowd != _USUAL
        row.addWidget(
            make_pill(
                tr(CROWD_LABELS[position.crowd]),
                bg=theme.amber_surface if is_crowded else theme.slate_100,
                fg=theme.amber_dark if is_crowded else theme.slate_600,
                size=11,
            ),
            0,
            1,
            Qt.AlignmentFlag.AlignLeft,
        )
        row.addWidget(make_paragraph(crowd_text(position), theme.slate_600, size=12), 1, 0, 1, 2)
        counted = tr("Relevé du {day}").format(day=long_date(position.day))
        row.addWidget(self._dated(counted, position.day, _OLD_BETS), 2, 0, 1, 2)
        row.addWidget(RankTrack(theme, position.rank), 0, 2, 2, 1)
        layout.addLayout(row)

    # ─── Pays ─────────────────────────────────────────────────────────────────

    def _countries(self, countries: Sequence[CountryItem]) -> QWidget:
        card, layout = self._card(
            tr("La croissance des pays"),
            tr(
                "Dernière année complète connue. Un pays qui grandit vite ne donne pas forcément "
                "une bourse qui monte : ce que tout le monde attend est déjà dans les prix."
            ),
        )
        grid = self._grid(layout, (tr("Croissance"), tr("Hausse des prix"), tr("Année")))
        ranked = sorted(countries, key=lambda country: country.growth, reverse=True)
        for row, country in enumerate(ranked, start=1):
            prices = "–"
            if country.inflation is not None:
                prices = percent(country.inflation, decimals=1)
                if country.inflation_year != country.growth_year:
                    prices += f" ({country.inflation_year})"
            self._fill_row(
                grid,
                row,
                tr(PLACE_LABELS.get(country.code, country.code)),
                (
                    (percent(country.growth, signed=True, decimals=1), ""),
                    (prices, ""),
                    (str(country.growth_year), ""),
                ),
            )
        return card

    def _small_print(self) -> QWidget:
        """Ce qui manque, et les mentions des fournisseurs, mot pour mot."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "Il manque les réserves de pétrole, les prix à terme et les taux des autres pays : "
            "aucune source gratuite trouvée ne permet de les montrer à tout le monde."
        )
        layout.addWidget(make_paragraph(limits, theme.slate_600, size=12))
        notices = "\n".join(self._portfolio.economy_notices)
        layout.addWidget(make_paragraph(notices, theme.slate_500, size=10))
        return block


class RankTrack(QWidget):
    """Un point sur une ligne : à gauche moins acheteurs que d'habitude, à droite plus."""

    def __init__(self, theme: Theme, rank: float) -> None:
        """Crée le dessin.

        Args:
            theme: Thème actif.
            rank: Place du point, de 0 à 1.
        """
        super().__init__()
        self._theme, self._rank = theme, max(0.0, min(1.0, rank))
        self.setFixedSize(_TRACK_PX, _TRACK_HEIGHT_PX)
        self.setToolTip(tr("À gauche : moins acheteurs que d'habitude. À droite : plus."))

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la ligne, puis le point."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.height() / 2
        painter.setBrush(QColor(self._theme.slate_200))
        painter.drawRoundedRect(QRectF(0, middle - 2, self.width(), 4), 2, 2)
        painter.setBrush(QColor(self._theme.teal))
        x = self._rank * (self.width() - _DOT_PX)
        painter.drawEllipse(QRectF(x, middle - _DOT_PX / 2, _DOT_PX, _DOT_PX))
        painter.end()


def _rate_texts(rates: RatesItem) -> list[str]:
    """Ce que les taux d'une zone changent d'habitude pour les autres placements."""
    texts = []
    if rates.policy is not None:
        text = tr("La banque centrale paie {rate} à l'argent que les banques lui laissent.")
        texts.append(text.format(rate=percent(rates.policy.value, decimals=2)))
    ten = rates.ten_years
    change = points(abs(ten.value - (ten.value if ten.year_ago is None else ten.year_ago)))
    texts.append(tr(RATE_TEXTS[ten.direction]).format(change=change))
    if rates.real is not None:
        text = tr(
            "Sur dix ans, une fois retirée la hausse des prix qu'attendent les marchés, il reste "
            "{rate} par an. Plus ce chiffre monte, plus l'or, qui ne verse rien, a de la "
            "concurrence."
        )
        texts.append(text.format(rate=percent(rates.real.value, decimals=1)))
    if rates.is_inverted:
        texts.append(
            tr(
                "Prêter deux ans rapporte plus que prêter dix ans. C'est rare, et cela a souvent "
                "précédé un ralentissement, sans jamais dire quand."
            )
        )
    return texts


def _gap_text(zones: Sequence[RatesItem]) -> str:
    """Ce que rapporte en plus la monnaie la mieux payée, et pourquoi ce n'est pas un cadeau."""
    if len(zones) != 2:
        return ""
    best, other = sorted(zones, key=lambda rates: rates.short.value, reverse=True)
    gap = points(best.short.value - other.short.value)
    return tr(GAP_TEXTS[best.zone]).format(gap=gap)
