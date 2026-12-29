"""Onglet « Économie » du Portfolio : les chiffres officiels qui pèsent sur presque tout.

Chaque chiffre a sa date. Ce qu'il change d'habitude pour un placement est dit à côté, comme une
habitude et jamais comme une annonce : ces chiffres sont connus de tous, donc déjà dans les prix.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, month_and_year, tr
from shared.launcher.charts import Column, Columns, Level
from shared.launcher.dashboard import (
    GAP_PX,
    Figure,
    RankedBar,
    make_chart_card,
    make_figure_card,
    make_ranked_bars,
    make_row,
)
from shared.launcher.economy_controls import (
    CountryItem,
    EconomyBookItem,
    LevelItem,
    PositionItem,
    RatesItem,
    StorageItem,
)
from shared.launcher.ideas_page import number, percent
from shared.launcher.module_screen import build_paused_card
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.trends_page import TOPIC_LABELS, crowd_text
from shared.launcher.widgets import (
    build_message_card,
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
_MAIN_PLACES = ("EA", "US")
# Au-delà, un chiffre qui sort chaque jour, ou deux fois par semaine, n'est plus le dernier.
_OLD_RATES, _OLD_BETS = timedelta(days=7), timedelta(days=10)
# Une réserve est relevée chaque semaine et publiée cinq ou six jours après. L'agence peut en sauter
# une : au-delà, Iris aurait dû recevoir la suivante.
_OLD_STORAGES = timedelta(days=20)
# Écart qui remplit une barre : toujours le même, pour comparer d'une semaine à l'autre. La réserve
# de l'État n'est jamais descendue plus bas que 44 % de moins.
_FULL_GAP = 0.5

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
_INVERTED = (
    "Prêter deux ans rapporte plus que prêter dix ans. C'est rare, et cela a souvent "
    "précédé un ralentissement, sans jamais dire quand."
)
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
STORAGE_LABELS = {
    "gas": "Gaz naturel",
    "oil": "Pétrole brut, hors réserve de l'État",
    "oil_emergency": "Pétrole brut, réserve d'urgence de l'État",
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
    """Les taux, les prix, la croissance, les fonds qui parient et l'énergie en réserve."""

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
        cards: list[QWidget] = []
        if figures := self._figures(book):
            cards.append(figures)
        if book.rates:
            cards.append(self._rates(book.rates))
        if book.inflation:
            cards.append(self._inflation(book))
        storages = _storages(book)
        beside = [
            *([self._positions(book.positions)] if book.positions else ()),
            *([self._energy(storages)] if storages else ()),
        ]
        halves = [
            *([self._countries(book.countries)] if book.countries else ()),
            *([_stacked(beside)] if beside else ()),
        ]
        if halves:
            cards.append(make_row(*halves))
        return [*cards, self._small_print()]

    # ─── Les chiffres du jour ─────────────────────────────────────────────────

    def _figures(self, book: EconomyBookItem) -> QWidget | None:
        """Le taux à dix ans et la hausse des prix, des deux côtés de l'Atlantique."""
        figures = [
            self._figure(
                tr("Taux à 10 ans · {zone}").format(zone=tr(ZONE_LABELS[rates.zone])),
                rates.ten_years,
                2,
                tr(
                    "Ce que rapporte l'argent prêté à un État pendant dix ans : le minimum à "
                    "battre pour un placement risqué."
                ),
                long_date(rates.ten_years.day),
            )
            for rates in book.rates
        ]
        figures += [
            self._figure(
                tr("Hausse des prix · {zone}").format(zone=tr(PLACE_LABELS[found.place])),
                found.level,
                1,
                _inflation_text(),
                month_and_year(found.level.day),
            )
            for found in book.inflation
            if found.place in _MAIN_PLACES
        ]
        if not figures:
            return None
        return make_row(
            *(
                make_figure_card(self._theme, figure, is_strong=index == 0)
                for index, figure in enumerate(figures)
            )
        )

    def _figure(self, title: str, level: LevelItem, decimals: int, info: str, day: str) -> Figure:
        note = day
        if level.year_ago is not None:
            change = points(level.value - level.year_ago, signed=True)
            note = f"{tr('{change} en un an').format(change=change)} · {day}"
        return Figure(title, percent(level.value, decimals=decimals), note, info=info)

    # ─── Taux ─────────────────────────────────────────────────────────────────

    def _rates(self, zones: Sequence[RatesItem]) -> QWidget:
        """Une carte par zone, à la même échelle : leurs barres se comparent."""
        levels = [(rates.short, rates.two_years, rates.ten_years) for rates in zones]
        values = [level.value for zone in levels for level in zone]
        ends = (min(values), max(values))
        gap = _gap_text(zones)
        return make_row(*(self._zone(rates, ends, gap) for rates in zones))

    def _zone(self, rates: RatesItem, ends: tuple[float, float], gap: str) -> QWidget:
        theme = self._theme
        title = tr("Ce que rapporte l'argent prêté · {zone}").format(
            zone=tr(ZONE_LABELS[rates.zone])
        )
        card, layout = make_chart_card(
            theme, title, info=" ".join(filter(None, (*_rate_texts(rates), gap)))
        )
        columns = []
        for name, level in (
            (tr("3 mois"), rates.short),
            (tr("2 ans"), rates.two_years),
            (tr("10 ans"), rates.ten_years),
        ):
            note = ""
            if level.year_ago is not None:
                note = points(level.value - level.year_ago, signed=True)
            text = percent(level.value, decimals=2)
            columns.append(Column(name, level.value, text, theme.chart[0], note))
        layout.addWidget(Columns(theme, columns, lowest=ends[0], highest=ends[1]))
        if any(column.note for column in columns):
            text = tr("Sous chaque barre : son évolution en un an.")
            layout.addWidget(make_paragraph(text, theme.slate_500, size=11))
        if rates.policy is not None:
            text = tr("La banque centrale paie {rate} à l'argent que les banques lui laissent.")
            text = text.format(rate=percent(rates.policy.value, decimals=2))
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        if rates.is_inverted:
            layout.addWidget(make_paragraph(tr(_INVERTED), theme.amber_dark, size=12))
        known = (rates.short, rates.two_years, rates.ten_years, rates.policy, rates.real)
        # La plus ancienne, si les chiffres n'ont pas tous la même date.
        oldest = min(level.day for level in known if level is not None)
        text = tr("Au {day}").format(day=long_date(oldest))
        layout.addWidget(self._dated(text, oldest, _OLD_RATES))
        layout.addStretch(1)
        return card

    def _dated(self, text: str, day: date, longest: timedelta) -> QWidget:
        """Texte avec sa date, signalé quand Iris aurait dû recevoir plus récent."""
        theme = self._theme
        if not self._is_old(day, longest):
            return make_paragraph(text, theme.slate_500, size=11)
        late = tr("Iris n'a rien reçu de plus récent.")
        return make_paragraph(f"{text}. {late}", theme.amber_dark, size=11)

    def _is_old(self, day: date, longest: timedelta) -> bool:
        return self._today() - day > longest

    # ─── Prix ─────────────────────────────────────────────────────────────────

    def _inflation(self, book: EconomyBookItem) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(
            theme, tr("La hausse des prix sur un an"), info=_inflation_text()
        )
        columns = []
        for found in book.inflation:
            level = found.level
            is_high = level.value > _TARGET + _POINT
            before = "" if level.year_ago is None else percent(level.year_ago, decimals=1)
            columns.append(
                Column(
                    tr(PLACE_LABELS.get(found.place, found.place)),
                    level.value,
                    percent(level.value, decimals=1),
                    theme.chart[1 if is_high else 0],
                    tr("avant {rate}").format(rate=before) if before else "",
                )
            )
        target = Level(_TARGET, tr("objectif {rate}").format(rate=percent(_TARGET)))
        layout.addWidget(Columns(theme, columns, height=180, level=target))
        newest = month_and_year(max(found.level.day for found in book.inflation))
        text = tr("Derniers chiffres connus : {month}.").format(month=newest)
        months = (
            (tr(PLACE_LABELS.get(found.place, found.place)), month_and_year(found.level.day))
            for found in book.inflation
        )
        if older := ", ".join(f"{place} ({month})" for place, month in months if month != newest):
            text = tr("Derniers chiffres connus : {month}, sauf {older}.").format(
                month=newest, older=older
            )
        layout.addWidget(make_paragraph(text, theme.slate_500, size=11))
        return card

    # ─── Paris des fonds ──────────────────────────────────────────────────────

    def _positions(self, positions: Sequence[PositionItem]) -> QWidget:
        """Les sujets où ils penchent le plus d'abord, les autres sur demande."""
        theme = self._theme
        card, layout = make_chart_card(
            theme,
            tr("Où sont les fonds qui parient"),
            info=tr(
                "Deux fois par semaine, les États-Unis publient ce que les fonds spéculatifs ont "
                "acheté et vendu à terme. Quand ils penchent beaucoup plus que d'habitude d'un "
                "côté, un changement d'avis peut faire bouger le prix très vite dans l'autre sens."
            ),
        )
        ranked = sorted(positions, key=lambda found: abs(found.rank - 0.5), reverse=True)
        crowded = [found for found in ranked if found.crowd != _USUAL]
        shown = ranked if self._shows_all else crowded
        days = {position.day for position in shown}
        for position in shown:
            layout.addWidget(make_line(theme))
            self._add_position(layout, position, is_dated=len(days) > 1)
        if len(days) == 1:
            layout.addWidget(self._counted_on(days.pop()))
        if not shown:
            text = tr("Cette semaine, ils ne penchent nulle part beaucoup plus que d'habitude.")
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
        layout.addStretch(1)
        return card

    def _show_all(self) -> None:
        self._shows_all = True
        self._show()

    def _counted_on(self, day: date) -> QWidget:
        counted = tr("Relevé du {day}").format(day=long_date(day))
        return self._dated(counted, day, _OLD_BETS)

    def _add_position(self, layout: QVBoxLayout, position: PositionItem, *, is_dated: bool) -> None:
        theme = self._theme
        row = QGridLayout()
        row.setHorizontalSpacing(16)
        row.setVerticalSpacing(2)
        row.setColumnStretch(1, 1)
        name = tr(TOPIC_LABELS[position.topic])
        row.addWidget(make_label(name, color=theme.slate_900, bold=True), 0, 0)
        is_crowded = position.crowd != _USUAL
        row.addWidget(RankTrack(theme, position.rank), 0, 2, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(
            make_pill(
                tr(CROWD_LABELS[position.crowd]),
                bg=theme.amber_surface if is_crowded else theme.slate_100,
                fg=theme.amber_dark if is_crowded else theme.slate_600,
                size=11,
            ),
            1,
            0,
            1,
            3,
            Qt.AlignmentFlag.AlignLeft,
        )
        row.addWidget(make_paragraph(crowd_text(position), theme.slate_600, size=12), 2, 0, 1, 3)
        if is_dated:
            row.addWidget(self._counted_on(position.day), 3, 0, 1, 3)
        layout.addLayout(row)

    # ─── Énergie en réserve ───────────────────────────────────────────────────

    def _energy(self, storages: Mapping[str, StorageItem]) -> QWidget:
        """Une barre à droite de zéro : plus de réserve que d'habitude. À gauche : moins."""
        theme = self._theme
        card, layout = make_chart_card(
            theme,
            tr("L'énergie en réserve aux États-Unis"),
            info=tr(
                "Quand il y a bien plus de gaz ou de pétrole en réserve que d'habitude, son prix a "
                "souvent tendance à baisser. Quand il y en a bien moins, à monter. C'est une "
                "habitude, pas une annonce. La réserve d'urgence est à part : l'État la remplit "
                "ou la vide quand il le décide, pour le cas où le pétrole viendrait à manquer."
            ),
            note=tr("Comparée à la moyenne des cinq années d'avant, à la même date."),
        )
        days = {storage.day for storage in storages.values()}
        bars = []
        for name, storage in storages.items():
            is_old = self._is_old(storage.day, _OLD_STORAGES)
            note = tr("{day}, rien de plus récent") if is_old else "{day}"
            bars.append(
                RankedBar(
                    tr(STORAGE_LABELS[name]),
                    storage.from_usual,
                    percent(storage.from_usual, signed=True, decimals=1),
                    note=note.format(day=long_date(storage.day)) if len(days) > 1 else "",
                    note_color=theme.amber_dark if is_old else "",
                )
            )
        layout.addWidget(make_ranked_bars(theme, bars, is_signed=True, largest=_FULL_GAP))
        if len(days) == 1:
            (day,) = days
            text = tr("Au {day}").format(day=long_date(day))
            layout.addWidget(self._dated(text, day, _OLD_STORAGES))
        layout.addStretch(1)
        return card

    # ─── Pays ─────────────────────────────────────────────────────────────────

    def _countries(self, countries: Sequence[CountryItem]) -> QWidget:
        card, layout = make_chart_card(
            self._theme,
            tr("La croissance des pays"),
            info=tr(
                "Dernière année complète connue. Ce que tout le monde attend est déjà dans les "
                "prix."
            ),
            note=tr("Un pays qui grandit vite n'a pas forcément une bourse qui monte."),
        )
        ranked = sorted(countries, key=lambda country: country.growth, reverse=True)
        bars = [
            RankedBar(
                tr(PLACE_LABELS.get(country.code, country.code)),
                country.growth,
                percent(country.growth, signed=True, decimals=1),
                _country_note(country),
            )
            for country in ranked
        ]
        falls = any(country.growth < 0 for country in countries)
        layout.addWidget(make_ranked_bars(self._theme, bars, is_signed=falls))
        layout.addStretch(1)
        return card

    def _small_print(self) -> QWidget:
        """Ce qui manque, et les mentions des fournisseurs, mot pour mot."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "Il manque les prix à terme et les taux des autres pays : aucune source gratuite "
            "trouvée ne permet de les montrer à tout le monde."
        )
        use = tr(
            "Des chiffres officiels que tout le monde connaît déjà : ils servent à comprendre, pas "
            "à deviner la suite. Les évolutions et les écarts sont calculés par Iris."
        )
        layout.addWidget(make_paragraph(f"{use} {limits}", theme.slate_600, size=12))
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


def _storages(book: EconomyBookItem) -> dict[str, StorageItem]:
    """Réserves connues, dans l'ordre de l'écran."""
    storages = {"gas": book.gas, "oil": book.oil, "oil_emergency": book.oil_emergency}
    return {name: storage for name, storage in storages.items() if storage}


def _stacked(cards: Sequence[QWidget]) -> QWidget:
    """Des cartes l'une sous l'autre, à côté d'une plus haute."""
    block = QWidget()
    layout = QVBoxLayout(block)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(GAP_PX)
    for card in cards:
        layout.addWidget(card)
    return block


def _inflation_text() -> str:
    return tr(
        "Les banques centrales visent {target} par an. Quand les prix montent plus vite, "
        "elles gardent souvent des taux élevés, et l'argent qui dort perd de sa valeur."
    ).format(target=percent(_TARGET))


def _country_note(country: CountryItem) -> str:
    """Année du chiffre, et hausse des prix quand elle est connue."""
    if country.inflation is None:
        return str(country.growth_year)
    text = tr("{year} · prix {rate}")
    if country.inflation_year != country.growth_year:
        text = tr("{year} · prix {rate} en {other}")
    return text.format(
        year=country.growth_year,
        rate=percent(country.inflation, signed=True, decimals=1),
        other=country.inflation_year,
    )


def _rate_texts(rates: RatesItem) -> list[str]:
    """Ce que les taux d'une zone changent d'habitude pour les autres placements."""
    texts = [
        tr(
            "C'est le minimum à battre : un placement risqué qui rapporte moins ne paie pas "
            "son risque."
        )
    ]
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
    return texts


def _gap_text(zones: Sequence[RatesItem]) -> str:
    """Ce que rapporte en plus la monnaie la mieux payée, et pourquoi ce n'est pas un cadeau."""
    if len(zones) != 2:
        return ""
    best, other = sorted(zones, key=lambda rates: rates.short.value, reverse=True)
    gap = points(best.short.value - other.short.value)
    return tr(GAP_TEXTS[best.zone]).format(gap=gap)
