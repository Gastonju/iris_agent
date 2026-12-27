"""Entrer un achat dans « Ton portefeuille » : le titre, la quantité, le prix payé et la date."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Any

from PySide6.QtCore import QLocale, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from shared.i18n import tr, translator
from shared.launcher.holdings_controls import PurchaseItem, ReviewItem
from shared.launcher.ideas_page import number, percent
from shared.launcher.securities_controls import PortfolioControls, SecurityItem
from shared.launcher.securities_page import DAILY_BET, INCOME_LABELS, KIND_LABELS, LONGEST_TEXT
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import (
    Card,
    ToggleSwitch,
    fill_card,
    make_button,
    make_choice_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_RESULTS_SHOWN = 5
_DELAY_MS = 150
_LONGEST_NUMBER = 20
_NUMBER_WIDTH_PX = 120
_TYPED_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_SPACES = re.compile(r"[\s\u00a0\u202f]")
IMPOSSIBLE = "Vérifie les nombres : une quantité au-dessus de zéro, un prix, et une date passée."
REFUSED = (
    "Ton PC a refusé d'enregistrer : son coffre à mots de passe ou son disque ne répond pas. Rien "
    "n'a changé."
)


def typed_number(text: str) -> float | None:
    """Nombre tapé avec une virgule ou un point, `None` s'il se lit mal.

    Args:
        text: Ce que la personne a tapé.
    """
    digits = _SPACES.sub("", text)
    return float(digits.replace(",", ".")) if _TYPED_NUMBER.fullmatch(digits) else None


def plain_number(value: float | None) -> str:
    """Nombre à remettre dans un champ, sans zéros inutiles. Vide s'il est inconnu."""
    if value is None:
        return ""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text.replace(".", QLocale(translator.language).decimalPoint())


class PurchaseFields(QWidget):
    """Quantité, prix payé, devise et date d'un achat."""

    def __init__(
        self,
        theme: Theme,
        portfolio: PortfolioControls,
        *,
        quantity: float | None = None,
        price: float | None = None,
        currency: str | None = None,
        day: date | None = None,
    ) -> None:
        """Construit les champs, remplis avec ce qui est déjà connu.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            quantity: Nombre de titres.
            price: Prix payé pour un titre.
            currency: Devise payée (celle du module par défaut).
            day: Jour de l'achat.
        """
        super().__init__()
        currencies = portfolio.holdings.currencies
        self._currency = (
            currency
            if currency is not None and currency in currencies
            else str(portfolio.chosen_currency)
        )
        self._quantity = _number_field(theme, quantity, tr("Quantité"))
        self._price = _number_field(theme, price, tr("Prix payé par titre"))
        self._day = DateButton(theme)
        self._day.date = day or date.today()
        self._knows_day = ToggleSwitch(
            day is not None,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        self._knows_day.setAccessibleName(tr("Je connais la date d'achat"))
        unknown = make_label(tr("Inconnue"), color=theme.slate_500, size=13)
        for widget, is_shown in ((self._day, day is not None), (unknown, day is None)):
            widget.setVisible(is_shown)
        self._knows_day.toggled.connect(self._day.setVisible)
        self._knows_day.toggled.connect(unknown.setHidden)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        choice = make_choice_button(
            theme, {code: code for code in currencies}, self._currency, self._choose_currency
        )
        choice.setAccessibleName(tr("Devise payée"))
        day_row = QHBoxLayout()
        day_row.setSpacing(8)
        day_row.addWidget(self._knows_day)
        day_row.addWidget(self._day)
        day_row.addWidget(unknown)
        for title, field in (
            (tr("Quantité"), self._quantity),
            (tr("Prix payé par titre"), self._price),
            (tr("Devise payée"), choice),
            (tr("Date d'achat, si tu la connais"), day_row),
        ):
            column = QVBoxLayout()
            column.setSpacing(4)
            column.addWidget(make_label(title, color=theme.slate_600, size=11, bold=True))
            if isinstance(field, QWidget):
                column.addWidget(field)
            else:
                column.addLayout(field)
            column.addStretch(1)
            row.addLayout(column)
        row.addStretch(1)

    def _choose_currency(self, currency: str) -> None:
        self._currency = currency

    def purchase(self, portfolio: PortfolioControls, isin: str, name: str, kind: str) -> Any:
        """Prépare l'achat décrit par les champs.

        Args:
            portfolio: Le module.
            isin: Code du titre.
            name: Son nom.
            kind: Sa nature.

        Raises:
            ValueError: Un champ est vide ou impossible.
        """
        quantity, price = typed_number(self._quantity.text()), typed_number(self._price.text())
        if quantity is None or price is None:
            raise ValueError("nombre illisible")
        day = self._day.date if self._knows_day.isChecked() else None
        return portfolio.holdings.new_purchase(
            isin, name, kind, quantity, price, self._currency, day
        )


def _number_field(theme: Theme, value: float | None, name: str) -> QLineEdit:
    field = make_text_field(theme, _LONGEST_NUMBER)
    field.setFixedWidth(_NUMBER_WIDTH_PX)
    field.setText(plain_number(value))
    field.setAccessibleName(name)
    return field


class PurchaseForm(QWidget):
    """Carte où entrer un achat, ou en corriger un."""

    closed = Signal()

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, corrected: PurchaseItem | None = None
    ) -> None:
        """Construit la carte. La recherche d'abord, sauf pour une correction.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            corrected: Achat à corriger.
        """
        super().__init__()
        self._theme, self._portfolio, self._corrected = theme, portfolio, corrected
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout.addWidget(card)
        self._layout = fill_card(card, spacing=12)
        title = tr("Corriger un achat") if corrected else tr("Ajouter un achat")
        self._layout.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._search = make_text_field(theme, LONGEST_TEXT)
        self._search.setPlaceholderText(tr("Nom de l'action ou de l'ETF, ou son code ISIN"))
        self._found: _Slot | None = None
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(_DELAY_MS)
        self._delay.timeout.connect(self._show_results)
        self._search.textChanged.connect(lambda: self._delay.start())
        self._search.returnPressed.connect(self._show_results)
        portfolio.securities.changed.connect(self._show_results)
        if corrected is None:
            portfolio.securities.open()
            self._show_search()
        else:
            self._show_fields(corrected)

    def _replace_body(self, body: QWidget) -> QVBoxLayout:
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self._body = swap_widget(self._layout, self._body, body)
        return column

    # ─── Choisir le titre ─────────────────────────────────────────────────────

    def _show_search(self) -> None:
        column = self._replace_body(QWidget())
        column.addWidget(self._search)
        self._found = _Slot(column)
        column.addLayout(self._buttons(None))
        self._search.setFocus()

    def _show_results(self) -> None:
        self._delay.stop()
        if self._found is not None:
            self._found.show(self._results(self._search.text()))

    def _results(self, text: str) -> QWidget:
        theme, results = self._theme, QWidget()
        column = QVBoxLayout(results)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        result = self._portfolio.securities.find(text)
        for security in result.securities[:_RESULTS_SHOWN]:
            column.addWidget(make_line(theme))
            row = QHBoxLayout()
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(make_paragraph(security.name, theme.slate_900, bold=True))
            nature = tr(KIND_LABELS[security.kind])
            if security.income is not None:
                nature = f"{nature} · {tr(INCOME_LABELS[security.income])}"
            described = f"{nature} · {security.isin}"
            texts.addWidget(make_paragraph(described, theme.slate_600, size=12))
            row.addLayout(texts, 1)
            choose = make_button(
                tr("Choisir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            choose.setAccessibleName(f"{choose.text()} : {security.name}")
            choose.clicked.connect(lambda _=False, security=security: self._show_fields(security))
            row.addWidget(choose)
            column.addLayout(row)
        if len(text.strip()) > 1 and not result.securities:
            note = tr("Rien trouvé. Le plus sûr est le code ISIN, écrit sur le relevé du courtier.")
            column.addWidget(make_paragraph(note, theme.slate_600))
        elif result.total > _RESULTS_SHOWN:
            note = tr("D'autres titres correspondent : ajoute un mot, ou tape le code ISIN.")
            column.addWidget(make_paragraph(note, theme.slate_500, size=12))
        return results

    # ─── Remplir l'achat ──────────────────────────────────────────────────────

    def _show_fields(self, security: SecurityItem | PurchaseItem) -> None:
        theme, corrected, self._found = self._theme, self._corrected, None
        column = self._replace_body(QWidget())
        column.addWidget(
            make_paragraph(f"{security.name} · {security.isin}", theme.slate_900, bold=True)
        )
        if self._portfolio.securities.is_daily_bet(security.name, security.kind):
            column.addWidget(make_paragraph(tr(DAILY_BET), theme.amber_dark, bold=True))
        fields = PurchaseFields(
            theme,
            self._portfolio,
            quantity=corrected.quantity if corrected else None,
            price=corrected.price if corrected else None,
            currency=corrected.currency if corrected else None,
            day=corrected.day if corrected else None,
        )
        column.addWidget(fields)
        note = tr(
            "Le prix se compte sans les frais. Sans date, Iris ne peut pas comparer ton achat à un "
            "fonds Monde, ni séparer l'effet du titre de celui de sa monnaie."
        )
        column.addWidget(make_paragraph(note, theme.slate_500, size=12))
        answer = _Slot(column)

        def prepare() -> Any | None:
            try:
                return fields.purchase(
                    self._portfolio, security.isin, security.name, str(security.kind)
                )
            except ValueError:
                answer.show(make_paragraph(tr(IMPOSSIBLE), theme.red))
                return None

        def save() -> None:
            purchase = prepare()
            if purchase is None:
                return
            replaced = corrected.key if corrected else ""
            if self._portfolio.holdings.add([purchase], replacing=replaced):
                self.closed.emit()
            else:
                answer.show(make_paragraph(tr(REFUSED), theme.red))

        def try_out() -> None:
            purchase = prepare()
            if purchase is not None:
                answer.show(self._effect(self._portfolio.holdings.simulate(purchase)))

        buttons = self._buttons(save)
        if corrected is None and self._portfolio.holdings.review is not None:
            see = make_button(
                tr("Voir l'effet sur le risque"),
                bg=theme.bg_card,
                fg=theme.slate_700,
                border=theme.slate_200,
            )
            see.clicked.connect(try_out)
            buttons.insertWidget(1, see)
        column.addLayout(buttons)

    def _buttons(self, on_save: Callable[[], None] | None) -> QHBoxLayout:
        theme, row = self._theme, QHBoxLayout()
        row.setSpacing(8)
        if on_save:
            save = make_button(tr("Enregistrer"), bg=theme.teal, fg=theme.white)
            save.clicked.connect(lambda: on_save())
            row.addWidget(save)
        cancel = make_button(
            tr("Annuler"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        cancel.clicked.connect(lambda: self.closed.emit())
        row.addWidget(cancel)
        row.addStretch(1)
        return row

    def _effect(self, after: ReviewItem | None) -> QWidget:
        """Compare le risque avant et après. Aucun avis : seulement les chiffres."""
        theme, box = self._theme, QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        before = self._portfolio.holdings.review
        if before is None or before.risk is None or after is None or after.risk is None:
            text = tr("Trop peu de cours connus pour mesurer cet effet.")
            column.addWidget(make_paragraph(text, theme.slate_600))
            return box
        old, new = before.risk, after.risk
        title = tr("Avec cet achat, sans rien enregistrer :")
        column.addWidget(make_paragraph(title, theme.slate_900, bold=True))
        for text, first, second in (
            (
                tr("Paris vraiment différents"),
                number(old.bets, 1),
                number(new.bets, 1),
            ),
            (
                tr("Ampleur habituelle des mouvements sur un an"),
                percent(old.volatility, decimals=1),
                percent(new.volatility, decimals=1),
            ),
            (
                tr("Mouvement quand un fonds Monde bouge de 10 %"),
                percent(old.beta / 10, decimals=1),
                percent(new.beta / 10, decimals=1),
            ),
            (
                tr("Part du risque de la ligne la plus lourde"),
                percent(old.lines[0].share),
                percent(new.lines[0].share),
            ),
        ):
            sentence = tr("{what} : {before} aujourd'hui, {after} après.")
            column.addWidget(
                make_paragraph(
                    sentence.format(what=text, before=first, after=second), theme.slate_700
                )
            )
        return box


class _Slot:
    """Place dont le contenu change, à la fin de ce qui est déjà dans une colonne."""

    def __init__(self, column: QVBoxLayout) -> None:
        self._column, self._shown = column, QWidget()
        column.addWidget(self._shown)

    def show(self, widget: QWidget) -> None:
        """Remplace ce qui y est montré."""
        self._shown = swap_widget(self._column, self._shown, widget)
