"""Onglet « Ton portefeuille » du Portfolio : ce qu'il vaut, son risque, et de quoi il dépend.

Rien ici n'est un conseil, et rien ne sort du PC. Une mesure est toujours montrée avec son seuil et
ce qu'elle ne dit pas ; ce qu'Iris ne sait pas est écrit, jamais compté pour zéro.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.fund_cards import build_ownership_card, currency_name
from shared.launcher.holdings_controls import (
    LineItem,
    PurchaseItem,
    ReviewItem,
    RiskItem,
    ShockItem,
    ValuationItem,
)
from shared.launcher.holdings_form import REFUSED, PurchaseForm, plain_number
from shared.launcher.holdings_import import PROBLEM_TEXTS, StatementReview
from shared.launcher.ideas_page import money, number, percent
from shared.launcher.module_screen import build_paused_card
from shared.launcher.note_card import NoteForm, build_notes_card
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import DAILY_BET
from shared.launcher.widgets import (
    Card,
    LabeledProgress,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_pill,
    scroll_to,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_LOCKED, _EMPTY, _READY = "locked", "empty", "ready"
_FUND = "fund"
_GREEN, _AMBER, _RED = "green", "amber", "red"
# Le fichier des courtiers, et rien d'autre.
_FILES = "(*.csv *.txt *.tsv *.xlsx *.pdf)"
# Au-delà, une carte de barres devient une longue liste.
_SHOWN_CURRENCIES = 6
# Un effet de change plus petit que cela n'apprend rien.
_CLEAR_EXCHANGE = 0.005

# Textes sources en français, à traduire avec `tr()`.
DISCLAIMER = (
    "Iris n'est pas un conseiller financier. Cette page décrit ce que tu as entré, sans rien te "
    "recommander. La décision t'appartient."
)
STATE_TEXTS = {
    "reading": ("Iris ouvre ton portefeuille…", ""),
    "waiting_for_prices": (
        "Iris va chercher les cours…",
        "Tes achats sont enregistrés. La première fois, Iris télécharge les cours de tous les "
        "titres qu'il suit, jamais seulement des tiens : personne ne peut deviner ce que tu as.",
    ),
    "no_prices": (
        "Les cours ne sont pas arrivés",
        "Tes achats sont bien enregistrés. Iris réessaiera tout seul dans quelques heures, si ton "
        "ordinateur est connecté à Internet.",
    ),
}
LIGHT_TEXTS = {_GREEN: "Bien", _AMBER: "À surveiller", _RED: "Attention"}
PLACE_LABELS = {
    "united_states": "États-Unis",
    "euro_area": "Zone euro",
    "europe": "Europe, hors zone euro ou mélangée",
    "asia": "Asie et Pacifique",
    "emerging": "Pays émergents",
    "world": "Monde entier",
    "elsewhere": "Reste du monde",
    "raw_materials": "Matières premières",
    "unknown": "Inconnu",
}
SEVERAL_CURRENCIES = "Plusieurs monnaies, ou inconnue"
SHOCK_TEXTS = {
    "world": "Bourses du monde : {fall}",
    "currency": "{about} : {fall}",
    "line": "{about} : {fall}",
}


def why_no_holdings(portfolio: PortfolioControls) -> tuple[str, str] | None:
    """Pourquoi le portefeuille n'a pas de valeur : un titre et une phrase, `None` s'il en a une.

    Args:
        portfolio: Le module, allumé.
    """
    holdings = portfolio.holdings
    state = str(holdings.state)
    if state == _LOCKED:
        return tr("Iris n'arrive pas à ouvrir ton portefeuille"), ""
    if state == _EMPTY:
        return tr("Suis ce que tu as, et vois d'où vient ton risque"), tr(
            "Entre tes actions et tes ETF, ou importe le relevé de ton courtier. Tout reste sur "
            "ton PC."
        )
    if state != _READY or holdings.review is None:
        title, _ = STATE_TEXTS[state]
        return tr(title), ""
    return None


def make_light_pill(theme: Theme, light: str, name: str = "") -> QWidget:
    """Pastille d'un voyant. Son texte dit la même chose que sa couleur.

    Args:
        theme: Thème actif.
        light: Voyant, parmi `LIGHT_TEXTS`.
        name: Ce qu'il mesure, déjà traduit.
    """
    text = tr(LIGHT_TEXTS[light])
    return make_pill(
        tr("{name} : {state}").format(name=name, state=text.lower()) if name else text,
        fg=theme.slate_700,
        bg=theme.slate_100,
        dot_color={_GREEN: theme.green, _AMBER: theme.amber, _RED: theme.red}[light],
        size=11,
    )


class HoldingsPage(QWidget):
    """Le portefeuille, ou de quoi en commencer un."""

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, on_title: Callable[[LineItem], None]
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            on_title: Appelé avec une ligne dont voir la fiche.
        """
        super().__init__()
        self._theme, self._portfolio, self._holdings = theme, portfolio, portfolio.holdings
        self._on_title = on_title
        # Titres dont les achats sont dépliés.
        self._opened: set[str] = set()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(14)
        self._shows_all_reasons = False
        # Ce que la personne est en train de remplir : jamais effacé par l'arrivée de cours.
        self._work: QWidget = QWidget()
        self._is_working = False
        self._body = QWidget()
        self._layout.addWidget(self._work)
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        self._work.hide()
        portfolio.changed.connect(self._show)
        self._holdings.changed.connect(self._show)
        portfolio.securities.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        """Remplace tout, sauf ce qui est en train d'être rempli."""
        self._show_statement()
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        theme, holdings = self._theme, self._holdings
        if self._portfolio.status is ModuleStatus.PAUSED:
            text = tr("Active-le pour voir ton portefeuille. Tes achats sont toujours là.")
            return [build_paused_card(theme, self._portfolio, text)]
        problem = self._file_problem()
        above = [problem] if problem else []
        state, review = str(holdings.state), holdings.review
        if state == _LOCKED:
            return [self._locked()]
        if state == _EMPTY:
            return [*above, self._welcome()]
        if state != _READY or review is None:
            title, text = STATE_TEXTS[state]
            waiting = build_message_card(theme, tr(title), tr(text) if text else "")
            return [*above, waiting, self._privacy()]
        return [*above, *self._reviewed(review)]

    # ─── Ajouter ──────────────────────────────────────────────────────────────

    def _write_note(self, line: LineItem) -> None:
        form = NoteForm(self._theme, self._holdings, line.isin, line.name)
        self._work_on(form)
        form.setFocus()
        # Le bouton est loin sous la carte : sans cela, rien ne semblerait se passer.
        QTimer.singleShot(0, form, lambda: scroll_to(form))

    def _show_all_reasons(self) -> None:
        self._shows_all_reasons = True
        self._show()

    def _work_on(self, widget: PurchaseForm | StatementReview | NoteForm) -> None:
        widget.closed.connect(self._stop_working)
        self._work = swap_widget(self._layout, self._work, widget)
        self._is_working = True
        self._show()

    def _stop_working(self) -> None:
        self._holdings.forget_file()
        self._work = swap_widget(self._layout, self._work, QWidget())
        self._work.hide()
        self._is_working = False
        self._show()

    def _show_statement(self) -> None:
        """Ouvre le relevé lu, une fois la liste des titres prête : elle donne leur vrai nom."""
        statement, securities = self._holdings.statement, self._portfolio.securities
        if statement is None or self._is_working or securities.status is ModuleStatus.STARTING:
            return
        self._is_working = True
        review = StatementReview(self._theme, self._portfolio, statement)
        review.closed.connect(self._stop_working)
        self._work = swap_widget(self._layout, self._work, review)

    def _add_buttons(self) -> QHBoxLayout:
        theme, row = self._theme, QHBoxLayout()
        row.setSpacing(8)
        is_reading = self._holdings.is_reading_file or self._holdings.statement is not None
        text = tr("Lecture du relevé…") if is_reading else tr("Importer un relevé")
        choose = make_button(text, bg=theme.teal, fg=theme.white)
        choose.setEnabled(not is_reading and not self._is_working)
        choose.clicked.connect(self._choose_file)
        add = make_button(
            tr("Ajouter un achat"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        add.setEnabled(not self._is_working)
        add.clicked.connect(lambda: self._work_on(PurchaseForm(theme, self._portfolio)))
        for button in (choose, add):
            row.addWidget(button)
        row.addStretch(1)
        return row

    def _choose_file(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        name, _filter = QFileDialog.getOpenFileName(
            self.window(), tr("Importer un relevé"), folder, f"{tr('Relevé')} {_FILES}"
        )
        if name:
            self._portfolio.securities.open()
            self._holdings.read_file(Path(name))

    def _file_problem(self) -> QWidget | None:
        problem = self._holdings.file_problem
        if problem is None:
            return None
        title = tr("Ce relevé ne se lit pas")
        return build_message_card(self._theme, title, tr(PROBLEM_TEXTS[problem]))

    # ─── Sans portefeuille ────────────────────────────────────────────────────

    def _welcome(self) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=12)
        title = tr("Suis ce que tu as, et vois d'où vient ton risque")
        layout.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
        for text in (
            tr(
                "Entre tes actions et tes ETF, ou importe le relevé de ton courtier, quel qu'il "
                "soit : un fichier CSV, Excel ou PDF avec les codes ISIN."
            ),
            tr(
                "Iris montre alors ce qu'ils valent, ce qu'ils ont gagné, s'ils sont vraiment "
                "différents les uns des autres, et ce que te coûterait une mauvaise période."
            ),
        ):
            layout.addWidget(make_paragraph(text, theme.slate_600))
        layout.addLayout(self._add_buttons())
        layout.addWidget(self._privacy())
        return card

    def _privacy(self) -> QWidget:
        text = tr(
            "Tes achats sont chiffrés et ne quittent jamais ce PC. Iris ne demande pas l'accès à "
            "ton compte, ne passe aucun ordre, et ne montre ton portefeuille à aucune IA."
        )
        return make_paragraph(text, self._theme.slate_500, size=12)

    def _locked(self) -> QWidget:
        theme = self._theme
        button = make_button(
            tr("Recommencer un portefeuille vide"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        button.clicked.connect(self._start_over)
        again = make_button(tr("Réessayer"), bg=theme.teal, fg=theme.white)
        again.clicked.connect(self._holdings.open)
        choices = QWidget()
        row = QHBoxLayout(choices)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(again)
        row.addWidget(button)
        return build_message_card(
            theme,
            tr("Iris n'arrive pas à ouvrir ton portefeuille"),
            tr(
                "Il est chiffré, et sa clé est rangée dans le coffre à mots de passe de ce PC. Ce "
                "coffre ne répond pas, la clé n'y est plus, ou un autre programme tient le "
                "fichier. Réessaie, puis redémarre ton ordinateur : rien n'a été effacé."
            ),
            choices,
        )

    def _start_over(self) -> None:
        is_agreed = confirm(
            self,
            tr("Recommencer un portefeuille vide ?"),
            tr(
                "L'ancien fichier sera mis de côté, pas effacé. Mais sans sa clé, il restera sans "
                "doute illisible : il faudra entrer tes achats à nouveau."
            ),
            tr("Recommencer"),
            is_final=True,
        )
        if is_agreed:
            self._holdings.start_over()

    # ─── Le portefeuille ──────────────────────────────────────────────────────

    def _reviewed(self, review: ReviewItem) -> list[QWidget]:
        valuation, risk = review.valuation, review.risk
        widgets = [self._summary(valuation)]
        if risk is not None:
            widgets.append(self._lights(valuation, risk))
        widgets.append(self._lines(valuation, risk))
        widgets.append(
            build_notes_card(
                self._theme,
                self._holdings,
                valuation.lines,
                None if self._is_working else self._write_note,
                None if self._shows_all_reasons else self._show_all_reasons,
            )
        )
        columns = QWidget()
        row = QHBoxLayout(columns)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(self._currencies(valuation), 1)
        row.addWidget(self._places(valuation), 1)
        widgets.append(columns)
        if review.ownership is not None:
            widgets.append(build_ownership_card(self._theme, review.ownership))
        if risk is None:
            widgets.append(self._too_young())
        else:
            widgets.append(self._bad_times(valuation, risk, review.shocks))
            widgets.append(self._reward(risk))
        widgets.append(self._small_print(valuation, risk))
        return widgets

    def _card(self, title: str, note: str = "") -> tuple[Card, QVBoxLayout]:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
        if note:
            layout.addWidget(make_paragraph(note, theme.slate_500, size=12))
        return card, layout

    def _summary(self, valuation: ValuationItem) -> QWidget:
        theme, currency = self._theme, valuation.currency
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        value = money(valuation.value, currency, 0)
        layout.addWidget(make_label(value, color=theme.slate_900, size=28, bold=True))
        if valuation.cost:
            text = tr("{gain} depuis tes achats, soit {share}, sans les dividendes ni les frais.")
            gain = money(valuation.gain, currency, 0, signed=True)
            share = percent(valuation.gain / valuation.cost, signed=True, decimals=1)
            layout.addWidget(
                make_paragraph(text.format(gain=gain, share=share), theme.slate_700, bold=True)
            )
        world = valuation.world
        if world is not None:
            text = tr(
                "Pour comparer : {cost} placés les mêmes jours dans un fonds Monde vaudraient "
                "{world}. Placés dans tes titres, ils valent {value}, sans les dividendes que tu "
                "as reçus. Le fonds, lui, garde les siens."
            )
            layout.addWidget(
                make_paragraph(
                    text.format(
                        cost=money(world.cost, currency, 0),
                        world=money(world.world_value, currency, 0),
                        value=money(world.value, currency, 0),
                    ),
                    theme.slate_600,
                )
            )
        for note in summary_notes(valuation):
            layout.addWidget(make_paragraph(note, theme.amber_dark, size=12))
        layout.addLayout(self._add_buttons())
        return card

    # ─── Les trois voyants ────────────────────────────────────────────────────

    def _lights(self, valuation: ValuationItem, risk: RiskItem) -> QWidget:
        lights = QWidget()
        row = QHBoxLayout(lights)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        for light, title, text, rule in (
            (
                risk.concentration,
                tr("Une société pèse-t-elle trop ?"),
                _concentration_text(valuation, risk),
                tr(
                    "Vert jusqu'à 25 % du risque, orange jusqu'à 40 %. Un fonds ne compte pas : il "
                    "contient déjà beaucoup de sociétés."
                ),
            ),
            (
                risk.diversification,
                tr("Tes lignes sont-elles vraiment différentes ?"),
                tr("{n} lignes mesurées, qui bougent comme {bets} paris indépendants.").format(
                    n=len(risk.lines), bets=number(risk.bets, 1)
                ),
                tr(
                    "Vert à partir de 3, orange à partir de 2. Des fonds qui suivent de près la "
                    "bourse mondiale sont verts aussi : ils sont aussi variés qu'elle."
                ),
            ),
            (
                risk.movement,
                tr("Bouge-t-il plus que la bourse ?"),
                tr("Quand un fonds Monde bouge de 10 %, il bouge d'environ {move}.").format(
                    move=percent(risk.beta / 10, decimals=1)
                ),
                tr("Vert jusqu'à 11 %, orange jusqu'à 15 %."),
            ),
        ):
            row.addWidget(self._light(str(light), title, text, rule), 1)
        return lights

    def _light(self, light: str, title: str, text: str, rule: str) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=8)
        layout.addWidget(make_light_pill(theme, light), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(make_paragraph(title, theme.slate_900, bold=True))
        layout.addWidget(make_paragraph(text, theme.slate_700))
        layout.addWidget(make_paragraph(rule, theme.slate_500, size=11))
        layout.addStretch(1)
        return card

    # ─── Les lignes ───────────────────────────────────────────────────────────

    def _lines(self, valuation: ValuationItem, risk: RiskItem | None) -> QWidget:
        card, layout = self._card(tr("Tes titres"))
        shares = {line.isin: line.share for line in risk.lines} if risk else {}
        for line in valuation.lines:
            layout.addWidget(make_line(self._theme))
            self._add_line(layout, line, valuation.currency, shares)
        return card

    def _add_line(
        self, layout: QVBoxLayout, line: LineItem, currency: str, shares: Mapping[str, float]
    ) -> None:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_paragraph(line.name, theme.slate_900, size=14, bold=True))
        texts.addWidget(make_paragraph(_place_text(line, shares), theme.slate_600, size=12))
        row.addLayout(texts, 1)
        for text, note in _figures(line, currency):
            row.addLayout(self._figure(text, note))
        is_open = line.isin in self._opened
        more = make_button(
            tr("Fermer") if is_open else tr("Achats"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setAccessibleName(f"{more.text()} : {line.name}")
        more.clicked.connect(lambda: self._toggle(line.isin))
        if line.value is not None:
            sheet = make_button(
                tr("Fiche"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=line.name))
            sheet.clicked.connect(lambda: self._on_title(line))
            row.addWidget(sheet, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(more, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        if exchange := _exchange_text(line):
            layout.addWidget(make_paragraph(exchange, theme.slate_600, size=12))
        if self._portfolio.securities.is_daily_bet(line.name, line.kind):
            layout.addWidget(make_paragraph(tr(DAILY_BET), theme.amber_dark, size=12))
        for warning in _line_warnings(line):
            layout.addWidget(make_paragraph(warning, theme.amber_dark, size=12))
        if is_open:
            for purchase in line.purchases:
                layout.addLayout(self._purchase_row(purchase))

    def _figure(self, text: str, note: str) -> QVBoxLayout:
        theme, column = self._theme, QVBoxLayout()
        column.setSpacing(2)
        for shown, color, size in ((text, theme.slate_900, 14), (note, theme.slate_600, 12)):
            label = make_label(shown, color=color, size=size, bold=size > 12)
            label.setAlignment(Qt.AlignmentFlag.AlignRight)
            label.setMinimumWidth(110)
            column.addWidget(label)
        return column

    def _toggle(self, isin: str) -> None:
        self._opened ^= {isin}
        self._show()

    def _purchase_row(self, purchase: PurchaseItem) -> QHBoxLayout:
        theme, row = self._theme, QHBoxLayout()
        row.setContentsMargins(18, 0, 0, 0)
        row.setSpacing(8)
        when = (
            tr("le {day}").format(day=long_date(purchase.day))
            if purchase.day
            else tr("à une date inconnue")
        )
        text = tr("{n} à {price}, {when}").format(
            n=plain_number(purchase.quantity),
            price=money(purchase.price, purchase.currency),
            when=when,
        )
        row.addWidget(make_paragraph(text, theme.slate_700), 1)
        for title, action in (
            (tr("Corriger"), self._correct),
            (tr("Retirer"), self._remove),
        ):
            row.addWidget(self._small_button(title, purchase, action))
        return row

    def _small_button(
        self, title: str, purchase: PurchaseItem, action: Callable[[PurchaseItem], None]
    ) -> QPushButton:
        theme = self._theme
        button = make_button(title, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
        button.setEnabled(not self._is_working)
        button.clicked.connect(lambda: action(purchase))
        return button

    def _correct(self, purchase: PurchaseItem) -> None:
        self._work_on(PurchaseForm(self._theme, self._portfolio, purchase))

    def _remove(self, purchase: PurchaseItem) -> None:
        question = tr("Iris oubliera cet achat de {name}. Rien ne change chez ton courtier.")
        question = question.format(name=purchase.name)
        others = [item for item in self._holdings.purchases if item.isin == purchase.isin]
        if len(others) == 1 and self._holdings.notes.find(purchase.isin) is not None:
            question += " " + tr(
                "Ce que tu avais écrit sur ce titre sera effacé aussi. Pour changer un nombre ou "
                "une date, choisis plutôt « Corriger »."
            )
        is_agreed = confirm(
            self,
            tr("Retirer cet achat ?"),
            question,
            tr("Retirer"),
            is_final=True,
        )
        if is_agreed and not self._holdings.remove(purchase.key):
            card = build_message_card(self._theme, tr("Rien n'a changé"), tr(REFUSED))
            self._body = swap_widget(self._layout, self._body, card)

    # ─── De quoi il dépend ────────────────────────────────────────────────────

    def _currencies(self, valuation: ValuationItem) -> QWidget:
        card, layout = self._card(
            tr("De quelles monnaies il dépend"),
            tr(
                "C'est ce que contiennent tes titres qui compte, pas la devise dans laquelle tu "
                "les as achetés : un ETF américain acheté en euros dépend du dollar."
            ),
        )
        shown = valuation.currencies[:_SHOWN_CURRENCIES]
        for part in shown:
            name = currency_name(part.code) if part.code else tr(SEVERAL_CURRENCIES)
            layout.addWidget(self._bar(name, part.share))
        if rest := sum(part.share for part in valuation.currencies[len(shown) :]):
            layout.addWidget(self._bar(tr("Autres monnaies"), rest))
        layout.addStretch(1)
        return card

    def _places(self, valuation: ValuationItem) -> QWidget:
        card, layout = self._card(
            tr("Où est ton argent"),
            tr(
                "D'après le pays de chaque société. Pour un fonds, d'après son contenu si Iris "
                "connaît son indice, sinon d'après son nom."
            ),
        )
        for part in valuation.places:
            layout.addWidget(self._bar(tr(PLACE_LABELS[part.code]), part.share))
        layout.addStretch(1)
        return card

    def _bar(self, name: str, share: float) -> QWidget:
        theme = self._theme
        return LabeledProgress(
            name,
            percent(share),
            share,
            bar_color=theme.teal,
            label_color=theme.slate_700,
            value_color=theme.slate_600,
            track_color=theme.track_bg,
        )

    # ─── Le risque ────────────────────────────────────────────────────────────

    def _too_young(self) -> QWidget:
        return build_message_card(
            self._theme,
            tr("Pas assez de recul pour mesurer le risque"),
            tr(
                "Il faut un an de cours pour au moins la moitié de ton argent. Un chiffre calculé "
                "sur moins de temps serait surtout du hasard."
            ),
        )

    def _bad_times(
        self, valuation: ValuationItem, risk: RiskItem, shocks: Sequence[ShockItem]
    ) -> QWidget:
        theme, currency = self._theme, valuation.currency
        card, layout = self._card(
            tr("Ce qu'une mauvaise période te coûterait"),
            tr(
                "Avec ton portefeuille d'aujourd'hui, sur les {n} dernières semaines. C'est une "
                "seule période : une autre, plus agitée, donnerait des pertes plus fortes."
            ).format(n=risk.weeks),
        )
        measured = valuation.value * risk.covered
        for text in _bad_week_texts(risk, measured, currency):
            layout.addWidget(make_paragraph(text, theme.slate_700))
        rough = tr(
            "Ces pertes reposent sur les {n} pires semaines seulement : ce sont des ordres de "
            "grandeur, pas des limites."
        )
        layout.addWidget(make_paragraph(rough.format(n=risk.bad_weeks), theme.slate_500, size=12))
        if shocks:
            layout.addWidget(make_line(theme))
            title = tr("Et si, demain…")
            layout.addWidget(make_paragraph(title, theme.slate_900, bold=True))
        for shock in shocks:
            row = QHBoxLayout()
            row.setSpacing(12)
            about = currency_name(shock.about) if shock.kind == "currency" else shock.about
            text = tr(SHOCK_TEXTS[shock.kind]).format(fall=percent(-shock.fall), about=about)
            row.addWidget(make_paragraph(text, theme.slate_700), 1)
            loss = money(-shock.loss, currency, 0)
            # Des fonds mélangent plusieurs monnaies : leur part de celle-ci n'est pas connue.
            shown = tr("au moins {loss}") if shock.kind == "currency" else tr("environ {loss}")
            row.addWidget(
                make_label(shown.format(loss=loss), color=theme.slate_900, size=13, bold=True)
            )
            layout.addLayout(row)
        return card

    def _reward(self, risk: RiskItem) -> QWidget:
        theme, reward = self._theme, risk.reward
        card, layout = self._card(
            tr("Le rendement valait-il le risque ?"),
            tr(
                "Le ratio de Sharpe compare ce qui a été gagné, au-delà d'un placement sans "
                "risque, à l'ampleur des mouvements. Plus il est haut, mieux c'est."
            ),
        )
        if reward is None:
            text = tr(
                "Iris connaît ce que rapporte un placement sans risque en euros et en dollars "
                "seulement. Choisis l'une de ces deux devises en haut de l'écran pour ce calcul."
            )
            layout.addWidget(make_paragraph(text, theme.slate_600))
            return card
        text = tr(
            "Le tien : {own}. Celui d'un fonds Monde, sur les mêmes semaines : {world}."
        ).format(own=number(reward.value, 2), world=number(reward.world, 2))
        layout.addWidget(make_paragraph(text, theme.slate_900, bold=True))
        proof = (
            tr("L'écart avec le fonds Monde peut donc n'être que du hasard.")
            if not reward.is_clear
            else tr("L'écart avec le fonds Monde est donc net sur cette période.")
        )
        margin = tr(
            "Avec {n} semaines, sa vraie valeur se trouve entre {low} et {high}, 95 fois sur 100."
        ).format(n=risk.weeks, low=number(reward.low, 2), high=number(reward.high, 2))
        layout.addWidget(make_paragraph(f"{margin} {proof}", theme.slate_700))
        limit = tr(
            "Ce calcul suppose des semaines qui ne dépendent pas l'une de l'autre. Avec une crise "
            "au milieu, la vraie fourchette est plus large."
        )
        layout.addWidget(make_paragraph(limit, theme.slate_500, size=12))
        return card

    def _small_print(self, valuation: ValuationItem, risk: RiskItem | None) -> QWidget:
        texts = [
            tr("Cours de clôture jusqu'au {day}, convertis au taux officiel du jour.").format(
                day=long_date(valuation.until)
            )
        ]
        if risk is not None:
            texts.append(
                tr(
                    "Risque mesuré du {start} au {end}, en supposant que tu avais déjà ce "
                    "portefeuille. Le passé ne dit pas ce qui va arriver."
                ).format(start=long_date(risk.since), end=long_date(risk.until))
            )
            if risk.left_out:
                left_out = tr(
                    "Titres trop récents, trop peu échangés ou au cours douteux, laissés hors de "
                    "la mesure du risque : {names}. Elle porte sur {share} de ton argent."
                )
                names = ", ".join(risk.left_out)
                texts.append(left_out.format(names=names, share=percent(risk.covered)))
        texts.append(
            tr("Tes achats sont chiffrés et ne quittent jamais ce PC. Ceci n'est pas un conseil.")
        )
        texts.extend(self._holdings.notices)
        return make_paragraph("\n".join(texts), self._theme.slate_500, size=10)


def summary_notes(valuation: ValuationItem) -> list[str]:
    """Ce qui manque dans les totaux, à montrer partout où ils sont écrits.

    Args:
        valuation: Ce que vaut le portefeuille.
    """
    notes = []
    unpriced = [line.name for line in valuation.lines if line.value is None]
    if unpriced:
        notes.append(
            tr("Sans cours récent, donc hors du total : {names}").format(names=", ".join(unpriced))
        )
    undated = [
        line.name
        for line in valuation.lines
        if line.value is not None
        and (line.gain is None or line.gain.currency != valuation.currency)
    ]
    if undated:
        notes.append(
            tr(
                "Gain non compté ici, faute de date d'achat pour convertir le prix payé : {names}"
            ).format(names=", ".join(undated))
        )
    return notes


def _concentration_text(valuation: ValuationItem, risk: RiskItem) -> str:
    kinds = {line.isin: line for line in valuation.lines}
    company = next((line for line in risk.lines if kinds[line.isin].kind != _FUND), None)
    if company is None:
        return tr("Tu n'as que des fonds : aucune société ne pèse trop à elle seule.")
    return tr("{name} porte {risk} du risque, pour {weight} de l'argent.").format(
        name=company.name,
        risk=percent(max(0.0, company.share)),
        weight=percent(kinds[company.isin].weight or 0.0),
    )


def _place_text(line: LineItem, shares: Mapping[str, float]) -> str:
    """Quantité, puis ce que la ligne pèse dans l'argent et dans le risque."""
    parts = [tr("Quantité : {n}").format(n=plain_number(line.quantity))]
    if line.weight is not None:
        parts.append(tr("{share} de l'argent").format(share=percent(line.weight)))
    if line.isin in shares:
        parts.append(tr("{share} du risque").format(share=percent(shares[line.isin])))
    if line.exposure.is_hedged:
        parts.append(tr("protégé contre les mouvements des monnaies"))
    return " · ".join(parts)


def _figures(line: LineItem, currency: str) -> list[tuple[str, str]]:
    """Valeur et semaine, puis gain et part, chacun sur deux lignes."""
    if line.value is None:
        return [(tr("Pas de cours"), "")]
    week = (
        tr("{change} cette semaine").format(
            change=percent(line.week_change, signed=True, decimals=1)
        )
        if line.week_change is not None
        else ""
    )
    figures = [(money(line.value, currency, 0), week)]
    if line.gain is not None:
        gain = money(line.gain.amount, line.gain.currency, 0, signed=True)
        figures.append((gain, percent(line.gain.share, signed=True, decimals=1)))
    return figures


def _exchange_text(line: LineItem) -> str:
    """Ce qui, dans le gain, vient du titre et de sa monnaie. Vide si la seconde n'a rien changé."""
    gain = line.gain
    if gain is None or not gain.share or gain.from_price is None or gain.from_exchange is None:
        return ""
    if abs(gain.from_exchange) < _CLEAR_EXCHANGE * abs(gain.amount / gain.share):
        return ""
    own = line.exposure.currency or ""
    return tr("Dont {price} venus du titre, et {exchange} de sa monnaie ({name}).").format(
        price=money(gain.from_price, gain.currency, 0, signed=True),
        exchange=money(gain.from_exchange, gain.currency, 0, signed=True),
        name=currency_name(own),
    )


def _line_warnings(line: LineItem) -> list[str]:
    texts = []
    if line.split_ratio != 1:
        texts.append(
            tr(
                "Cette action a été divisée : une ancienne vaut {n} nouvelles. La quantité entrée "
                "n'en tient sans doute pas compte : vérifie-la sur ton relevé."
            ).format(n=plain_number(line.split_ratio))
        )
    if line.broken_on is not None:
        texts.append(
            tr(
                "Son cours a fait un saut que rien n'explique le {day}. Vérifie sa valeur chez ton "
                "courtier."
            ).format(day=long_date(line.broken_on))
        )
    return texts


def _bad_week_texts(risk: RiskItem, measured: float, currency: str) -> list[str]:
    texts = [
        tr("Une semaine sur vingt, il aurait perdu plus de {loss}, soit {share}.").format(
            loss=money(measured * risk.bad_week, currency, 0),
            share=percent(risk.bad_week, decimals=1),
        ),
        tr("Ces semaines-là, il aurait perdu {loss} en moyenne.").format(
            loss=money(measured * risk.awful_week, currency, 0)
        ),
    ]
    fall = risk.fall
    if fall is not None:
        after = (
            tr("Elle a été rattrapée la semaine du {day}.").format(day=long_date(fall.recovered_on))
            if fall.recovered_on
            else tr("Elle n'est pas encore rattrapée.")
        )
        lowest = tr("Sa pire baisse aurait été de {share}, entre le {start} et le {end}.").format(
            share=percent(fall.share, decimals=1),
            start=long_date(fall.start),
            end=long_date(fall.end),
        )
        texts.append(f"{lowest} {after}")
    return texts
