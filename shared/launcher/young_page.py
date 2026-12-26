"""Onglet « Jeunes sociétés » du Portfolio : en bourse depuis peu, ou pas du tout.

Rien n'y est classé par mérite, et rien n'y est conseillé : une société qui débute a peu prouvé. Ce
qui s'achète et ce qui ne s'achète pas ne sont jamais dans la même liste.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from shared.i18n import long_date, month_and_year, tr
from shared.launcher.country_names import country_name
from shared.launcher.ideas_page import big_money, money, number, one_line, percent
from shared.launcher.module_screen import build_paused_card
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_choice_button,
    make_label,
    make_line,
    make_paragraph,
    make_pill,
    make_rich_text,
    swap_widget,
)
from shared.launcher.young_controls import ArrivalItem, PrivateCompanyItem, YoungBookItem
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_EURO = "EUR"
# En dessous, « 0,0 M » : une précision qui n'en est pas une.
_SMALLEST_SHOWN = 50_000
_ALL_FIELDS = ""
_ARRIVALS, _RAISED, _AIDED = "arrivals", "raised", "aided"
_SHOWN_FIRST = 6
_SHOWN_MORE = 20
_FIGURE_PX, _PRICE_PX, _COLUMN_GAP_PX = 96, 136, 12
# Une trésorerie qui tient plus longtemps n'apprend rien sur le risque.
_TWO_MONTHS = 2
_STUDY = "https://site.warrington.ufl.edu/ritter/files/IPOs-long-run-returns-on-IPOs.pdf"

# Textes sources en français, à traduire avec `tr()`.
FIELD_LABELS = {
    "technology": "Technologie",
    "health": "Santé",
    "energy": "Énergie et environnement",
    "industry": "Industrie",
    "agriculture": "Agriculture et alimentation",
    "consumer": "Consommation",
    "other": "Autre",
}
FLAG_TEXTS = {
    "no_sales": "Elle n'a rien vendu sur cette période.",
    "falling_sales": "Ses ventes baissent.",
    "loses_money": "Elle perd de l'argent.",
    "short_cash": "À ce rythme, son argent disponible tient {months} mois.",
    "very_expensive": (
        "Elle vaut {years} années de ventes. En moyenne, celles qui en valaient plus de 40 ont "
        "fait bien moins bien que la bourse dans les trois ans."
    ),
}
_ALMOST_NO_CASH = "À ce rythme, son argent disponible tient moins de deux mois."


def why_no_young(portfolio: PortfolioControls) -> tuple[str, str] | None:
    """Pourquoi aucune société n'est montrée : un titre et une phrase, `None` s'il y en a.

    Args:
        portfolio: Le module, allumé.
    """
    if portfolio.young is not None:
        return None
    if portfolio.status is ModuleStatus.STARTING:
        return tr("Iris va chercher les jeunes sociétés…"), ""
    return tr("Pas encore de jeunes sociétés"), tr(
        "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
        "si ton ordinateur est connecté à Internet."
    )


def flag_text(flag: str, arrival: ArrivalItem) -> str:
    """Un signal d'alerte, avec son chiffre.

    Args:
        flag: Parmi `FLAG_TEXTS`.
        arrival: La société.
    """
    months, years = arrival.cash_months or 0.0, arrival.price_to_sales or 0.0
    if flag == "short_cash" and months < _TWO_MONTHS:
        return tr(_ALMOST_NO_CASH)
    return tr(FLAG_TEXTS[flag]).format(months=number(int(months), 0), years=number(years, 0))


class YoungPage(QWidget):
    """Les entrées en bourse, les levées de fonds, et les sociétés choisies par l'Europe."""

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, on_company: Callable[[str], None]
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            on_company: Appelé avec le code d'une société dont voir la fiche.
        """
        super().__init__()
        self._theme, self._portfolio, self._on_company = theme, portfolio, on_company
        self._field = _ALL_FIELDS
        self._shown = dict.fromkeys((_ARRIVALS, _RAISED, _AIDED), _SHOWN_FIRST)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._show()
        portfolio.changed.connect(self._show)
        portfolio.companies.changed.connect(self._show)
        if portfolio.status is not ModuleStatus.PAUSED:
            portfolio.companies.open()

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
            text = tr("Iris ne va plus chercher les jeunes sociétés.")
            return [build_paused_card(self._theme, self._portfolio, text)]
        why, book = why_no_young(self._portfolio), self._portfolio.young
        if why or book is None:
            return [build_message_card(self._theme, *(why or ("", "")))]
        return [
            self._warning(),
            self._filter_row(book),
            self._arrivals(book),
            self._raised(book),
            self._aided(book),
            self._small_print(),
        ]

    def _warning(self) -> QWidget:
        """Ce qu'il faut savoir avant de regarder la liste."""
        theme = self._theme
        card = Card(bg=theme.amber_surface, border=theme.amber_surface, shadow=False)
        layout = fill_card(card, spacing=6)
        title = tr("Une jeune société promet beaucoup et a peu prouvé")
        layout.addWidget(make_paragraph(title, theme.amber_dark, size=15, bold=True))
        fact = escape(
            tr(
                "Sur 9 195 entrées en bourse américaines de 1975 à 2021, 60\u202f% valaient moins "
                "trois ans après leur premier jour ({study})."
            )
        ).format(study=self._link(tr("étude de Jay Ritter, université de Floride"), _STUDY))
        layout.addWidget(make_rich_text(fact, theme.slate_900))
        text = tr(
            "Une levée de fonds prouve que quelqu'un y a cru, pas que la société réussira. Aucune "
            "liste n'est rangée de la meilleure à la moins bonne."
        )
        layout.addWidget(make_paragraph(text, theme.slate_900))
        return card

    # ─── Domaine ──────────────────────────────────────────────────────────────

    def _filter_row(self, book: YoungBookItem) -> QWidget:
        """Un seul filtre pour les trois listes, avec les domaines qui ont au moins une société."""
        present = {arrival.field for arrival in book.arrivals}
        present |= {company.field for company in (*book.raised, *book.aided)}
        choices = {_ALL_FIELDS: tr("Tous les domaines")}
        choices |= {key: tr(text) for key, text in FIELD_LABELS.items() if key in present}
        if self._field not in choices:
            self._field = _ALL_FIELDS
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(make_label(tr("Domaine"), color=self._theme.slate_600, size=13))
        choice = make_choice_button(self._theme, choices, self._field, self._choose_field)
        choice.setAccessibleName(tr("Domaine"))
        layout.addWidget(choice)
        layout.addStretch(1)
        return row

    def _choose_field(self, field: str) -> None:
        self._field = field
        self._shown = dict.fromkeys(self._shown, _SHOWN_FIRST)
        self._show()

    # ─── Une liste ────────────────────────────────────────────────────────────

    def _card(self, title: str, count: int, explanation: str) -> tuple[Card, QVBoxLayout]:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        top.addWidget(make_pill(number(count, 0), fg=theme.slate_600, bg=theme.slate_100, size=11))
        top.addStretch(1)
        layout.addLayout(top)
        layout.addWidget(make_paragraph(explanation, theme.slate_600))
        return card, layout

    def _add_more_button(self, layout: QVBoxLayout, section: str, count: int, title: str) -> None:
        """Bouton pour la suite d'une liste : des centaines de lignes d'un coup figeraient Iris."""
        left = count - self._shown[section]
        if count == 0:
            text = tr("Aucune société de ce domaine dans cette liste.")
            layout.addWidget(make_paragraph(text, self._theme.slate_500))
        if left <= 0:
            return
        theme = self._theme
        more = make_button(
            tr("Voir {n} sociétés de plus").format(n=min(left, _SHOWN_MORE))
            if left > 1
            else tr("Voir la dernière"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setAccessibleName(f"{more.text()} : {title}")
        more.clicked.connect(lambda: self._show_more(section))
        layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

    def _show_more(self, section: str) -> None:
        self._shown[section] += _SHOWN_MORE
        self._show()

    def _is_wanted(self, field: str) -> bool:
        return self._field in (_ALL_FIELDS, field)

    # ─── Entrées en bourse ────────────────────────────────────────────────────

    def _arrivals(self, book: YoungBookItem) -> QWidget:
        found = [arrival for arrival in book.arrivals if self._is_wanted(arrival.field)]
        title = tr("En bourse depuis moins de deux ans")
        card, layout = self._card(
            title,
            len(found),
            tr(
                "Entrées en bourse aux États-Unis, dont les actions s'achètent aussi en Europe. La "
                "plus récente d'abord."
            ),
        )
        for arrival in found[: self._shown[_ARRIVALS]]:
            layout.addWidget(make_line(self._theme))
            self._add_arrival(layout, arrival)
        self._add_more_button(layout, _ARRIVALS, len(found), title)
        return card

    def _add_arrival(self, layout: QVBoxLayout, arrival: ArrivalItem) -> None:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(_COLUMN_GAP_PX)
        row.addLayout(self._names(arrival), 1)
        for width, figure in zip(
            (_FIGURE_PX, _FIGURE_PX, _PRICE_PX), _figures(arrival), strict=True
        ):
            row.addWidget(self._figure(width, *figure), 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        if arrival.red_flags:
            said = " ".join(flag_text(flag, arrival) for flag in arrival.red_flags)
            layout.addWidget(make_paragraph(said, theme.amber_dark, size=12))
        if arrival.usual_unlock > arrival.price_day:
            text = tr(
                "Les premiers actionnaires ont souvent le droit de vendre 180 jours après "
                "l'entrée en bourse, donc vers le {day}. Ce jour-là, le cours peut baisser. La "
                "vraie date est dans le prospectus."
            ).format(day=long_date(arrival.usual_unlock))
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        if not arrival.has_sheet:
            text = tr("Sa fiche complète viendra quand elle aura publié un an de comptes.")
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        layout.addLayout(self._links(arrival))

    def _names(self, arrival: ArrivalItem) -> QVBoxLayout:
        theme = self._theme
        names = QVBoxLayout()
        names.setSpacing(3)
        name = one_line(arrival.name)
        names.addWidget(make_paragraph(name, theme.slate_900, size=14, bold=True))
        text = tr("{field} · prospectus du {day}").format(
            field=tr(FIELD_LABELS[arrival.field]), day=long_date(arrival.day)
        )
        names.addWidget(make_paragraph(text, theme.slate_600, size=12))
        names.addStretch(1)
        return names

    def _figure(self, width: int, title: str, value: str, detail: str) -> QWidget:
        """Un chiffre, son nom au-dessus et ce qui l'accompagne en dessous."""
        theme = self._theme
        cell = QWidget()
        cell.setFixedWidth(width)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        for text, color, size in (
            (title, theme.slate_500, 11),
            (value, theme.slate_900, 14),
            (detail, theme.slate_600, 11),
        ):
            label = make_paragraph(text, color, size=size, bold=text is value)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            layout.addWidget(label)
        return cell

    def _links(self, arrival: ArrivalItem) -> QHBoxLayout:
        theme, name = self._theme, one_line(arrival.name)
        row = QHBoxLayout()
        row.setSpacing(_COLUMN_GAP_PX)
        if arrival.has_sheet and self._portfolio.companies.knows(arrival.company):
            row.addWidget(self._sheet_button(arrival, name))
        link = self._link(tr("Prospectus officiel"), arrival.page)
        row.addWidget(make_rich_text(link, theme.slate_500, size=12))
        dates = tr("Comptes au {end}, sur {n} mois. Cours du {day}.").format(
            end=long_date(arrival.accounts_end),
            n=arrival.months,
            day=long_date(arrival.price_day),
        )
        row.addWidget(make_label(dates, color=theme.slate_500, size=11))
        row.addStretch(1)
        return row

    def _sheet_button(self, arrival: ArrivalItem, name: str) -> QPushButton:
        theme = self._theme
        sheet = make_button(
            tr("Voir sa fiche"), bg=theme.bg_card, fg=theme.teal, border=theme.slate_200
        )
        sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=name))
        sheet.clicked.connect(lambda: self._on_company(arrival.company))
        return sheet

    # ─── Pas en bourse ────────────────────────────────────────────────────────

    def _raised(self, book: YoungBookItem) -> QWidget:
        until = book.raised_until
        explanation = tr(
            "Ce que des sociétés ont déclaré aux États-Unis avoir reçu en un an, la plus grosse "
            "somme d'abord. Leurs actions ne s'achètent pas chez un courtier. Leurs ventes et leur "
            "valeur ne sont pas publiques : Iris ne les devine pas. Depuis, certaines ont pu être "
            "rachetées ou fermer."
        )
        if until is not None:
            explanation += " " + tr("Déclarations jusqu'au {day}.").format(day=long_date(until))
        return self._private(
            _RAISED,
            tr("Pas en bourse : elles ont levé des fonds"),
            explanation,
            book.raised,
            tr("Déclaration"),
        )

    def _aided(self, book: YoungBookItem) -> QWidget:
        explanation = tr(
            "Des sociétés dont l'invention est risquée, choisies par un jury de l'Union "
            "européenne qui leur donne jusqu'à 2,5 millions d'euros. La plus récente d'abord. "
            "Leurs actions ne s'achètent pas chez un courtier."
        )
        return self._private(
            _AIDED,
            tr("Pas en bourse : l'Europe les aide"),
            explanation,
            book.aided,
            tr("Page du projet"),
        )

    def _private(
        self,
        section: str,
        title: str,
        explanation: str,
        companies: Sequence[PrivateCompanyItem],
        link: str,
    ) -> QWidget:
        found = [company for company in companies if self._is_wanted(company.field)]
        card, layout = self._card(title, len(found), explanation)
        for company in found[: self._shown[section]]:
            layout.addWidget(make_line(self._theme))
            layout.addLayout(self._private_row(company, link))
        self._add_more_button(layout, section, len(found), title)
        return card

    def _private_row(self, company: PrivateCompanyItem, link: str) -> QHBoxLayout:
        theme, name = self._theme, one_line(company.name)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_paragraph(name, theme.slate_900, size=14, bold=True))
        details = [tr(FIELD_LABELS[company.field])]
        if company.country:
            details.insert(0, country_name(company.country))
        if company.founded is not None:
            details.append(tr("créée en {year}").format(year=company.founded))
        texts.addWidget(make_paragraph(" · ".join(details), theme.slate_600, size=12))
        row = QHBoxLayout()
        row.setSpacing(_COLUMN_GAP_PX)
        row.addLayout(texts, 1)
        right = QVBoxLayout()
        right.setSpacing(2)
        amount = make_label(
            big_money(company.amount, company.currency), color=theme.slate_900, size=14, bold=True
        )
        origin = f"{self._link(link, company.page)} · {escape(long_date(company.day))}"
        for label in (amount, self._one_line_link(origin)):
            right.addWidget(label, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(right)
        return row

    def _one_line_link(self, html: str) -> QLabel:
        label = make_rich_text(html, self._theme.slate_500, size=11)
        label.setWordWrap(False)
        return label

    def _link(self, text: str, address: str) -> str:
        return f'<a href="{escape(address)}" style="color: {self._theme.teal}">{escape(text)}</a>'

    def _small_print(self) -> QWidget:
        """Ce qui manque, et les mentions des fournisseurs, mot pour mot."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "Il manque les entrées en bourse en Europe et en Asie, et les levées de fonds "
            "déclarées ailleurs qu'aux États-Unis : aucune source gratuite trouvée ne permet de "
            "les montrer à tout le monde. Les sociétés sans cours en Europe n'apparaissent pas "
            "non plus."
        )
        layout.addWidget(make_paragraph(limits, theme.slate_600, size=12))
        notices = "\n".join(self._portfolio.young_notices)
        layout.addWidget(make_paragraph(notices, theme.slate_500, size=10))
        return block


def _figures(arrival: ArrivalItem) -> tuple[tuple[str, str, str], ...]:
    """Ventes, résultat et cours : leur nom, leur valeur, et de quoi les juger."""
    growth = tr("{change} en un an")
    sales = (
        tr("Ventes"),
        _amount(arrival.sales, arrival.currency),
        ""
        if arrival.growth is None
        else growth.format(change=percent(arrival.growth, signed=True)),
    )
    profit = (tr("Résultat"), _amount(arrival.profit, arrival.currency), "")
    change = ""
    if arrival.change is not None and arrival.change_since is not None:
        change = tr("{change} depuis {month}").format(
            change=percent(arrival.change, signed=True), month=month_and_year(arrival.change_since)
        )
    return sales, profit, (tr("Dernier cours"), money(arrival.price, _EURO), change)


def _amount(amount: float | None, currency: str) -> str:
    if amount is None:
        return tr("inconnu")
    return big_money(amount, currency) if abs(amount) >= _SMALLEST_SHOWN else "0"
