"""Onglet « Ton portefeuille » du Portfolio : ce qu'il vaut, son risque, et de quoi il dépend.

Rien ici n'est un conseil, et rien ne sort du PC. Une mesure est toujours montrée avec son seuil et
ce qu'elle ne dit pas ; ce qu'Iris ne sait pas est écrit, jamais compté pour zéro.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.charts import Sparkline
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import (
    make_change,
    make_chart_card,
    make_dot,
    make_row,
    make_section,
)
from shared.launcher.fund_cards import build_ownership_card, currency_name
from shared.launcher.holdings_cards import (
    build_currencies_card,
    build_figures,
    build_notes,
    build_path_card,
    build_places_card,
    build_titles_card,
    title_colors,
)
from shared.launcher.holdings_controls import (
    HoldingsControls,
    LineItem,
    PurchaseItem,
    ReviewItem,
    RiskItem,
    ValuationItem,
)
from shared.launcher.holdings_form import REFUSED, PurchaseForm, plain_number
from shared.launcher.holdings_import import PROBLEM_TEXTS, StatementReview
from shared.launcher.ideas_page import money, percent, short_money
from shared.launcher.module_screen import build_paused_card
from shared.launcher.note_card import NoteForm, build_notes_card
from shared.launcher.risk_cards import (
    build_gauges,
    build_losses,
    build_origin_card,
    build_reward_card,
    build_shocks_card,
)
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import DAILY_BET
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    scroll_to,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_LOCKED, _EMPTY, _READY = "locked", "empty", "ready"
_FUND = "fund"
# Le fichier des courtiers, et rien d'autre.
_FILES = "(*.csv *.txt *.tsv *.xls *.xlsx *.pdf)"
# Colonnes de la liste des titres.
_TRAIL_PX, _FIGURE_PX = 84, 78
# En dessous, le nom d'un ETF tiendrait sur cinq lignes : les chiffres passent sous lui.
_NAME_PX = 240
# Au-delà, la liste repousserait tous les dessins hors de l'écran.
_TITLES_SHOWN = 10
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
        self._shows_all_reasons = self._shows_all_titles = False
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

    def _show_all_titles(self) -> None:
        self._shows_all_titles = True
        self._show()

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
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        is_reading, is_read = self._holdings.is_reading_file, self._holdings.statement is not None
        text = tr("Lecture du relevé…") if is_reading else tr("Importer un relevé")
        choose = make_button(text, bg=theme.teal, fg=theme.white)
        choose.setEnabled(not is_reading and not is_read and not self._is_working)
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
        theme, valuation, risk = self._theme, review.valuation, review.risk
        buttons = QWidget()
        buttons.setLayout(self._add_buttons())
        widgets = [buttons, build_figures(theme, review)]
        if notes := summary_notes(self._holdings, valuation):
            widgets.append(build_notes(theme, notes))
        if review.path is not None:
            widgets.append(build_path_card(theme, valuation, review.path))
        widgets.append(self._lines(review))
        if valuation.value:
            widgets += self._shares(review)
            widgets.append(make_section(theme, "shield", tr("Ton risque")))
            widgets += self._risk(review) if risk is not None else [self._too_young()]
        widgets += [
            build_notes_card(
                theme,
                self._holdings,
                valuation.lines,
                None if self._is_working else self._write_note,
                None if self._shows_all_reasons else self._show_all_reasons,
            ),
            self._small_print(valuation, risk),
        ]
        return widgets

    def _risk(self, review: ReviewItem) -> list[QWidget]:
        theme, valuation, risk = self._theme, review.valuation, review.risk
        if risk is None:
            return []
        cards: list[QWidget] = [build_reward_card(theme, risk)]
        if review.shocks:
            cards.insert(0, build_shocks_card(theme, valuation.currency, review.shocks))
        return [
            build_gauges(theme, valuation, risk),
            build_losses(theme, valuation, risk),
            make_row(*cards),
            build_origin_card(theme, valuation, risk),
        ]

    def _shares(self, review: ReviewItem) -> list[QWidget]:
        """Comment l'argent se partage : titres, monnaies, endroits, sociétés des fonds."""
        theme, valuation = self._theme, review.valuation
        places, owned = build_places_card(theme, valuation), review.ownership
        return [
            make_section(theme, "chart", tr("Répartition")),
            make_row(build_titles_card(theme, valuation), build_currencies_card(theme, valuation)),
            places
            if owned is None
            else make_row(places, build_ownership_card(theme, owned), stretches=(2, 3)),
        ]

    # ─── Les lignes ───────────────────────────────────────────────────────────

    def _lines(self, review: ReviewItem) -> QWidget:
        valuation = review.valuation
        card, layout = make_chart_card(
            self._theme,
            tr("Tes titres"),
            info=tr("La petite courbe montre son cours, semaine après semaine, sur un an au plus."),
        )
        colors = title_colors(self._theme, valuation.lines)
        lines = valuation.lines if self._shows_all_titles else valuation.lines[:_TITLES_SHOWN]
        for line in lines:
            layout.addWidget(make_line(self._theme))
            trail = review.trails.get(line.isin, ())
            self._add_line(layout, line, valuation.currency, trail, colors[line.isin])
        if len(lines) < len(valuation.lines):
            more = make_button(
                tr("Voir les {n} titres").format(n=len(valuation.lines)),
                bg=self._theme.bg_card,
                fg=self._theme.slate_700,
                border=self._theme.slate_200,
            )
            more.clicked.connect(self._show_all_titles)
            layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _add_line(
        self,
        layout: QVBoxLayout,
        line: LineItem,
        currency: str,
        trail: Sequence[float],
        color: str,
    ) -> None:
        theme = self._theme
        title, figures = QWidget(), QWidget()
        title.setMinimumWidth(_NAME_PX)
        row, numbers = QHBoxLayout(title), QHBoxLayout(figures)
        for part in (row, numbers):
            part.setContentsMargins(0, 0, 0, 0)
            part.setSpacing(12)
        middle = Qt.AlignmentFlag.AlignVCenter
        row.addWidget(make_dot(color), 0, middle)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_paragraph(line.name, theme.slate_900, size=13, bold=True))
        texts.addWidget(make_paragraph(_place_text(line), theme.slate_600, size=12))
        row.addLayout(texts, 1)
        room = (
            Sparkline(theme, trail, tr("Son cours, un an au plus"), color, height=30)
            if trail
            else QWidget()
        )
        room.setFixedWidth(_TRAIL_PX)
        row.addWidget(room, 0, middle)
        numbers.addStretch(1)
        self._add_figures(numbers, line, currency)
        for button in self._line_buttons(line):
            numbers.addWidget(button, 0, middle)
        layout.addWidget(make_row(title, figures, stretches=(1, 0)))
        if self._portfolio.securities.is_daily_bet(line.name, line.kind):
            layout.addWidget(make_paragraph(tr(DAILY_BET), theme.amber_dark, size=12))
        for warning in _line_warnings(line):
            layout.addWidget(make_paragraph(warning, theme.amber_dark, size=12))
        if line.isin in self._opened:
            if exchange := _exchange_text(line):
                layout.addWidget(make_paragraph(exchange, theme.slate_600, size=12))
            for purchase in line.purchases:
                layout.addLayout(self._purchase_row(purchase))

    def _line_buttons(self, line: LineItem) -> list[QPushButton]:
        """« Fiche », s'il a un cours, et ce qui ouvre ses achats."""
        theme, buttons = self._theme, []
        if line.value is not None:
            sheet = make_button(
                tr("Fiche"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=line.name))
            sheet.clicked.connect(lambda: self._on_title(line))
            buttons.append(sheet)
        more = make_button(
            tr("Fermer") if line.isin in self._opened else tr("Achats"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setAccessibleName(f"{more.text()} : {line.name}")
        more.clicked.connect(lambda: self._toggle(line.isin))
        return [*buttons, more]

    def _add_figures(self, row: QHBoxLayout, line: LineItem, currency: str) -> None:
        """Valeur et part, puis gain, puis semaine : chacun dans sa colonne."""
        theme = self._theme
        if line.value is None:
            row.addWidget(make_label(tr("Pas de cours"), color=theme.slate_600, size=12))
            return
        dash = make_label("–", color=theme.slate_600, size=12)
        value = short_money(line.value, currency)
        weight = "" if line.weight is None else percent(line.weight)
        columns = [(make_label(value, color=theme.slate_900, size=13, bold=True), weight)]
        if (gain := line.gain) is None:
            columns.append((dash, ""))
        else:
            share = percent(gain.share, signed=True, decimals=1)
            amount = short_money(gain.amount, gain.currency, signed=True)
            columns.append((make_change(theme, share, gain.amount), amount))
        if (week := line.week_change) is not None:
            text = percent(week, signed=True, decimals=1)
            columns.append((make_change(theme, text, week), tr("semaine")))
        for label, note in columns:
            column = QVBoxLayout()
            column.setSpacing(1)
            for shown in (label, make_label(note, color=theme.slate_500, size=11)):
                shown.setAlignment(Qt.AlignmentFlag.AlignRight)
                shown.setMinimumWidth(_FIGURE_PX)
                column.addWidget(shown)
            row.addLayout(column)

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
        form = PurchaseForm(self._theme, self._portfolio, purchase)
        self._work_on(form)
        QTimer.singleShot(0, form, lambda: scroll_to(form))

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

    def _small_print(self, valuation: ValuationItem, risk: RiskItem | None) -> QWidget:
        texts = [
            tr(
                "Cours de clôture jusqu'au {day}, convertis par Iris au taux officiel du jour."
            ).format(day=long_date(valuation.until))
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


def summary_notes(holdings: HoldingsControls, valuation: ValuationItem) -> list[str]:
    """Ce qui manque dans les totaux, à montrer partout où ils sont écrits.

    Args:
        holdings: Le portefeuille.
        valuation: Ce qu'il vaut.
    """
    notes = []
    if holdings.has_old_prices:
        old = tr("Iris n'a reçu aucun cours depuis le {day} : ces chiffres ne sont plus à jour.")
        notes.append(old.format(day=long_date(valuation.until)))
    unpriced = [line.name for line in valuation.lines if line.value is None]
    if unpriced:
        notes.append(
            tr("Sans cours récent, donc hors du total : {names}").format(names=", ".join(unpriced))
        )
    undated = [
        line.name
        for line in valuation.lines
        if line.value is not None
        and any(purchase.price for purchase in line.purchases)
        and (line.gain is None or line.gain.currency != valuation.currency)
    ]
    if undated:
        notes.append(
            tr(
                "Gain non compté ici, faute de date d'achat pour convertir le prix payé : {names}"
            ).format(names=", ".join(undated))
        )
    return notes


def _place_text(line: LineItem) -> str:
    parts = [tr("Quantité : {n}").format(n=plain_number(line.quantity))]
    if line.exposure.is_hedged:
        parts.append(tr("protégé contre les mouvements des monnaies"))
    return " · ".join(parts)


def _exchange_text(line: LineItem) -> str:
    """Ce qui, dans le gain, vient du titre et de sa monnaie. Vide si la seconde n'a rien changé."""
    gain = line.gain
    if gain is None or not gain.share or gain.from_price is None or gain.from_exchange is None:
        return ""
    if abs(gain.from_exchange) < _CLEAR_EXCHANGE * abs(gain.amount / gain.share):
        return ""
    own = line.exposure.currency or ""
    return tr("Dont {price} venus du titre, et {exchange} de sa monnaie ({name}).").format(
        price=short_money(gain.from_price, gain.currency, signed=True),
        exchange=short_money(gain.from_exchange, gain.currency, signed=True),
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
