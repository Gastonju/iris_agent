"""Onglet « Opérations » du Finance Tracker : chercher, classer, effacer."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton, QWidget

from shared.bookkeeping import BankLine
from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.finance_controls import FinanceControls
from shared.launcher.finance_page import (
    FinancePage,
    PagedList,
    breakable,
    build_no_operation_card,
    button_name,
    label_text,
    line_up,
    make_category_button,
    make_column,
    make_entry,
    quiet_button,
)
from shared.launcher.finance_words import (
    CHOICES,
    INCOME,
    TO_SORT,
    amount_text,
    category_name,
    counted,
    month_title,
)
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_choice_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
)
from shared.ui_theme.theme import Theme

_LONGEST_TEXT = 80
_DELAY_MS = 150
# Une ligne coûte une dizaine de millisecondes : à 50, chaque filtre figeait l'écran.
_ROWS_SHOWN = 20


@dataclass(frozen=True)
class _Filters:
    """Ce qui est montré. Vide : tout.

    Attributes:
        month: Premier jour du mois, écrit « 2026-12-01 ».
        category: Code de la catégorie.
        account: Numéro du compte.
    """

    month: str = ""
    category: str = ""
    account: str = ""


@dataclass(frozen=True)
class _Row:
    """Une ligne de la liste, telle qu'elle est montrée.

    Attributes:
        line: L'opération.
        has_day: Vrai pour la première de son jour : sa date s'écrit au-dessus.
        has_account: Vrai s'il faut dire de quel compte elle vient.
        asked: Catégorie que la personne vient de choisir, tant qu'elle n'a pas dit si elle vaut
            pour tout le marchand. Vide sinon.
    """

    line: BankLine
    has_day: bool
    has_account: bool
    asked: str


class OperationsPage(FinancePage):
    """Toutes les opérations, de la plus récente à la plus ancienne, et de quoi les trier."""

    def __init__(self, theme: Theme, finance: FinanceControls, category: str = "") -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            finance: Le module.
            category: Seule catégorie à montrer d'abord, toutes par défaut.
        """
        super().__init__(theme, finance)
        self._filters = _Filters(category=category)
        # Opération dont on vient de choisir la catégorie, et cette catégorie.
        self._asked = ("", "")
        self._search = make_text_field(theme, _LONGEST_TEXT)
        self._search.setPlaceholderText(tr("Chercher une opération"))
        self._search.setAccessibleName(tr("Chercher une opération"))
        self._layout.insertWidget(self._layout.indexOf(self._body), self._search)
        delay = QTimer(self)
        delay.setSingleShot(True)
        delay.setInterval(_DELAY_MS)
        delay.timeout.connect(lambda: self._show_only(self._filters))
        self._search.textChanged.connect(lambda: delay.start())
        # Gardée d'une mise à jour à l'autre : seules les lignes qui changent sont refaites.
        self._card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(self._card)
        self._total = make_paragraph("", theme.slate_900, size=14, bold=True)
        self._list = PagedList(theme, (), self._build_row, _ROWS_SHOWN)
        layout.addWidget(self._total)
        layout.addWidget(self._list)
        self._layout.addWidget(self._card)
        self.refresh()

    def refresh(self) -> None:
        """Met à jour les filtres, le total et les lignes."""
        super().refresh()
        finance = self._finance
        for widget in (self._search, self._card):
            widget.setVisible(bool(finance.months))
        if not finance.months:
            return
        chosen = self._filters
        lines = finance.operations(
            month=date.fromisoformat(chosen.month) if chosen.month else None,
            category=chosen.category,
            account=chosen.account,
            text=self._search.text().strip(),
        )
        self._total.setText(self._total_text(lines))
        has_accounts = len(self._accounts()) > 1
        self._list.show_items(
            [
                _Row(
                    line,
                    has_day=not index or lines[index - 1].day != line.day,
                    has_account=has_accounts,
                    asked=self._asked[1] if line.key == self._asked[0] else "",
                )
                for index, line in enumerate(lines)
            ]
        )

    def _content(self) -> list[QWidget]:
        if not self._finance.months:
            return [build_no_operation_card(self._theme, self._finance)]
        return [self._filter_buttons()]

    def _total_text(self, lines: Sequence[BankLine]) -> str:
        if not lines:
            return tr("Aucune opération ne correspond.")
        total = sum((line.amount for line in lines), Decimal(0))
        return tr("{operations} · Argent entré moins argent sorti : {amount}").format(
            operations=counted(len(lines), "{n} opération", "{n} opérations"),
            amount=amount_text(total, self._finance.chosen_currency, signed=True),
        )

    # ─── Choisir quoi montrer ─────────────────────────────────────────────────

    def _accounts(self) -> dict[str, str]:
        """Nom des comptes dans la devise montrée, à écrire sur un bouton."""
        return {
            account.key: button_name(account.name)
            for account in self._finance.accounts
            if account.currency == self._finance.chosen_currency
        }

    def _filter_buttons(self) -> QWidget:
        """Un bouton par filtre. Celui du compte n'apparaît que s'il y en a plusieurs."""
        months = {month.isoformat(): month_title(month) for month in reversed(self._finance.months)}
        categories = {code: category_name(code) for code in (TO_SORT, *CHOICES)}
        accounts, chosen = self._accounts(), self._filters
        # Un mois ou un compte effacé entre-temps ne doit pas cacher tout le reste.
        self._filters = chosen = replace(
            chosen,
            month=chosen.month if chosen.month in months else "",
            account=chosen.account if chosen.account in accounts else "",
        )
        buttons = [
            self._filter_button(
                tr("Mois"),
                {"": tr("Tous les mois"), **months},
                chosen.month,
                lambda choice: replace(self._filters, month=choice),
            ),
            self._filter_button(
                tr("Catégorie"),
                {"": tr("Toutes les catégories"), **categories},
                chosen.category,
                lambda choice: replace(self._filters, category=choice),
            ),
        ]
        if len(accounts) > 1:
            buttons.append(
                self._filter_button(
                    tr("Compte"),
                    {"": tr("Tous les comptes"), **accounts},
                    chosen.account,
                    lambda choice: replace(self._filters, account=choice),
                )
            )
        return line_up(*buttons)

    def _filter_button(
        self, name: str, choices: Mapping[str, str], chosen: str, change: Callable[[str], _Filters]
    ) -> QPushButton:
        button = make_choice_button(
            self._theme, choices, chosen, lambda choice: self._show_only(change(choice))
        )
        button.setAccessibleName(name)
        return button

    def _show_only(self, filters: _Filters) -> None:
        """Change ce qui est montré, et revient aux premières lignes."""
        self._filters = filters
        self._list.restart()
        self.refresh()

    # ─── Les opérations ───────────────────────────────────────────────────────

    def _build_row(self, shown: _Row) -> QWidget:
        theme, line = self._theme, shown.line
        row = QWidget()
        column = make_column(row, 8)
        column.addWidget(make_line(theme))
        if shown.has_day:
            day = make_label(long_date(line.day), color=theme.slate_500, size=12, bold=True)
            column.addWidget(day)
        category = make_category_button(
            theme, line.category, label_text(line.label), lambda choice: self._choose(line, choice)
        )
        remove = quiet_button(theme, "×")
        remove.setAccessibleName(tr("Effacer {name}").format(name=label_text(line.label)))
        remove.setToolTip(tr("Effacer"))
        remove.clicked.connect(lambda: self._remove(line))
        amount = amount_text(line.amount, line.currency, signed=True)
        details = [
            *([line.account] if shown.has_account else ()),
            *([tr("Catégorie devinée par Iris")] if line.is_guessed else ()),
            *(
                [tr("Iris propose : {category}").format(category=category_name(line.idea))]
                if line.idea
                else ()
            ),
        ]
        label = label_text(line.label)
        column.addWidget(make_entry(theme, label, " · ".join(details), amount, [category, remove]))
        if shown.asked:
            column.addWidget(self._question(line, shown.asked))
        return row

    def _choose(self, line: BankLine, category: str) -> None:
        alike = self._finance.count_alike(line.key, category)
        # Seule de son marchand et pas encore classée par la personne : Iris retient ce choix pour
        # les suivantes sans rien demander, comme dans la vue d'ensemble.
        if alike > 1 or (alike and line.category != TO_SORT and not line.is_guessed):
            self._asked = (line.key, category)
            self.refresh()
            return
        self._classify(line, category, for_all=bool(alike))

    def _question(self, line: BankLine, category: str) -> QWidget:
        """Demande si la catégorie choisie vaut pour tout le marchand."""
        theme = self._theme
        box = QWidget()
        column = make_column(box, 6)
        text = tr("Ranger dans « {category} » :").format(category=category_name(category))
        column.addWidget(make_label(text, color=theme.slate_700, size=12, bold=True))
        all_alike = counted(
            self._finance.count_alike(line.key, category),
            "Celle-ci et les suivantes",
            "Les {n} entrées d'argent de ce marchand, et les suivantes"
            if category == INCOME
            else "Les {n} opérations de ce marchand, et les suivantes",
        )
        every = make_button(all_alike, bg=theme.teal, fg=theme.white)
        every.clicked.connect(lambda: self._classify(line, category, for_all=True))
        alone = quiet_button(theme, tr("Seulement celle-ci"))
        alone.clicked.connect(lambda: self._classify(line, category, for_all=False))
        cancel = quiet_button(theme, tr("Annuler"))
        cancel.clicked.connect(self._stop_asking)
        column.addWidget(line_up(every, alone, cancel))
        return box

    def _stop_asking(self) -> None:
        self._asked = ("", "")
        self.refresh()

    def _classify(self, line: BankLine, category: str, *, for_all: bool) -> None:
        self._asked = ("", "")
        if not self._change(
            lambda: self._finance.choose_category(line.key, category, for_all=for_all)
        ):
            # Son bouton montre déjà la catégorie refusée.
            self._list.rebuild()

    def _remove(self, line: BankLine) -> None:
        question = tr(
            "{label}, {amount}. Iris ne la montrera plus, et ne la reprendra pas d'un prochain "
            "relevé. Pour la reconnaître, il la garde sur ce PC, dans un fichier que lui seul peut "
            "lire. Rien ne change dans ta banque."
        )
        is_agreed = confirm(
            self,
            tr("Effacer cette opération ?"),
            question.format(
                label=breakable(label_text(line.label)),
                amount=amount_text(line.amount, line.currency),
            ),
            tr("Effacer"),
            is_final=True,
        )
        if is_agreed:
            self._change(lambda: self._finance.remove_operation(line.key))
