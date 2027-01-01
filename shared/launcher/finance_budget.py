"""Onglet « Budget » du Finance Tracker : une limite par catégorie, et ce qui est déjà dépensé."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.charts import Bar
from shared.launcher.dashboard import (
    Figure,
    make_chart_card,
    make_figure_card,
    make_more_button,
    make_row,
)
from shared.launcher.finance_controls import CategoryTotalItem, FinanceControls, MonthReportItem
from shared.launcher.finance_page import (
    FinancePage,
    MonthBar,
    MonthChoice,
    build_no_operation_card,
    knows_month,
    make_amount_field,
    month_to_show,
    typed_amount,
)
from shared.launcher.finance_words import (
    OPERATIONS,
    OVERVIEW,
    SPENDING,
    TO_SORT,
    amount_text,
    category_name,
    counted,
    currency_unit,
    missing_text,
    over_text,
    refused_amount_text,
)
from shared.launcher.holdings_form import plain_number
from shared.launcher.widgets import make_label, make_line, make_paragraph, swap_widget
from shared.ui_theme.theme import Theme

_NOTHING = Decimal(0)
_SPENT_PX = 90


class BudgetPage(FinancePage):
    """Ce qui reste à dépenser, puis une ligne par catégorie."""

    def __init__(
        self,
        theme: Theme,
        finance: FinanceControls,
        choice: MonthChoice,
        on_open: Callable[[str, str], None],
    ) -> None:
        """Construit la page, sur le mois choisi.

        Args:
            theme: Thème actif.
            finance: Le module.
            choice: Le mois regardé, partagé avec les autres onglets.
            on_open: Appelé avec le titre d'un onglet à ouvrir, et la seule catégorie à y montrer.
        """
        super().__init__(theme, finance)
        self._choice = choice
        # Rien de ce qui se clique n'est refait : cliquer fait d'abord quitter le champ, dont le
        # budget s'enregistre, et la page change avant la fin du clic.
        self._months = MonthBar(theme, self._open_month)
        self._layout.insertWidget(0, self._months)
        see = make_more_button(theme, category_name(TO_SORT), tr("Les classer"))
        see.clicked.connect(lambda: self._sort(on_open))
        self._unsorted, layout = make_chart_card(theme, category_name(TO_SORT), action=see)
        self._unsorted_text = make_paragraph("", theme.slate_600, size=12)
        layout.addWidget(self._unsorted_text)
        self._card, layout = make_chart_card(
            theme,
            tr("Budget de chaque mois"),
            note=tr("Écris ce que tu veux dépenser au plus. Vide une case pour ne plus en avoir."),
        )
        # Un relevé qui arrive n'efface pas non plus ce qui se tape dans un champ.
        self._lines = self._build_lines(layout)
        for card in (self._unsorted, self._card):
            self._layout.addWidget(card)
        self.refresh()

    def _open_month(self, month: date) -> None:
        self._choice.open(month, self._finance.months)
        self.refresh()

    def _report(self) -> MonthReportItem | None:
        finance = self._finance
        if not finance.months:
            return None
        return finance.report(month_to_show(finance, self._choice.month))

    def _sort(self, on_open: Callable[[str, str], None]) -> None:
        """Là où un clic suffit pour plusieurs opérations, tant qu'Iris en propose."""
        if self._finance.proposed:
            on_open(OVERVIEW, "")
        else:
            on_open(OPERATIONS, TO_SORT)

    def _build_lines(self, layout: QVBoxLayout) -> dict[str, _BudgetLine]:
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 5)
        grid.setColumnStretch(1, 4)
        for column, title in ((2, tr("Dépensé")), (3, tr("Budget"))):
            head = make_label(title, color=self._theme.slate_500, size=11, bold=True)
            grid.addWidget(head, 0, column, Qt.AlignmentFlag.AlignRight)
        lines = {}
        for rank, category in enumerate(SPENDING):
            grid.addWidget(make_line(self._theme), 1 + 2 * rank, 0, 1, 5)
            lines[category] = _BudgetLine(
                self._theme,
                grid,
                2 + 2 * rank,
                category,
                partial(self._save, category),
            )
        layout.addLayout(grid)
        return lines

    def _save(self, category: str, amount: Decimal | None) -> None:
        self._change(lambda: self._finance.set_budget(category, amount))

    def refresh(self) -> None:
        """Met à jour les lignes sur place, sans toucher à un champ en cours de saisie."""
        super().refresh()
        report = self._report()
        self._months.setVisible(report is not None)
        self._card.setVisible(report is not None)
        self._unsorted.setVisible(report is not None and report.unsorted > 0)
        if report is None:
            return
        self._months.show_month(self._finance.months, report)
        self._unsorted_text.setText(
            counted(
                report.unsorted,
                "{n} opération de ce mois ne compte dans aucun budget, tant que tu ne l'as pas "
                "classée.",
                "{n} opérations de ce mois ne comptent dans aucun budget, tant que tu ne les as "
                "pas classées.",
            )
        )
        totals = {total.category: total for total in report.totals}
        is_known = knows_month(self._finance, report)
        for category, line in self._lines.items():
            line.show_total(totals.get(category), report.currency, is_known=is_known)

    def _content(self) -> list[QWidget]:
        report = self._report()
        if report is None:
            return [build_no_operation_card(self._theme, self._finance)]
        figures = self._figures(report)
        if not report.missing:
            return [figures]
        return [make_paragraph(missing_text(report.missing), self._theme.amber_dark), figures]

    def _figures(self, report: MonthReportItem) -> QWidget:
        """Ce qui reste, ou de combien c'est dépassé. Sans aucun budget, la dépense du mois."""
        theme, currency = self._theme, report.currency
        is_known = knows_month(self._finance, report)
        # Seules les catégories qui ont un budget se comparent à lui.
        planned = [total for total in report.totals if total.budget is not None]
        whole = sum((total.budget or _NOTHING for total in planned), _NOTHING)
        spent = sum((total.spent for total in planned), _NOTHING)
        is_over = spent > whole
        # Sans relevé, la dépense est inconnue : seul le total des budgets peut se dire.
        figures = [
            (
                tr("Dépassement") if is_over else tr("Reste du budget"),
                abs(whole - spent) if is_known else None,
                "",
            ),
            (
                tr("Dépensé sur ces budgets"),
                spent if is_known else None,
                tr("Dans les catégories qui en ont un."),
            ),
            (tr("Total des budgets"), whole, ""),
        ]
        if not planned:
            spent_in_all = report.spent if is_known else None
            figures = [(tr("Dépensé"), spent_in_all, tr("Toutes catégories confondues."))]
        # Une carte forte est de la couleur d'Iris : celle d'un dépassement est rouge.
        strong = replace(theme, teal=theme.red) if is_over else theme
        cards: list[QWidget] = []
        for title, amount, note in figures:
            text = "–" if amount is None else amount_text(amount, currency)
            figure = Figure(title, text, note=note)
            cards.append(make_figure_card(theme if cards else strong, figure, is_strong=not cards))
        return make_row(*cards)


class _BudgetLine:
    """Une catégorie : son nom, sa barre, ce qui est dépensé, le champ de son budget, sa devise."""

    def __init__(
        self,
        theme: Theme,
        grid: QGridLayout,
        row: int,
        category: str,
        save: Callable[[Decimal | None], None],
    ) -> None:
        """Range la ligne dans la grille.

        Args:
            theme: Thème actif.
            grid: La grille de la page.
            row: Rang de la ligne dans la grille.
            category: Code de la catégorie.
            save: Enregistre un nouveau budget, `None` pour ne plus en avoir.
        """
        self._theme, self._grid, self._save = theme, grid, save
        name = category_name(category)
        self._note = make_paragraph("", theme.slate_600, size=12)
        self._over = make_paragraph("", theme.red, size=12, bold=True)
        self._error = make_paragraph("", theme.red, size=12)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(make_paragraph(name, theme.slate_900, bold=True))
        for label in (self._note, self._over, self._error):
            texts.addWidget(label)
            label.hide()
        middle = Qt.AlignmentFlag.AlignVCenter
        grid.addLayout(texts, row, 0)
        self._bar = QWidget()
        grid.addWidget(self._bar, row, 1, middle)
        self._spent = make_label("", color=theme.slate_900, size=12, bold=True)
        self._spent.setMinimumWidth(_SPENT_PX)
        self._spent.setAlignment(Qt.AlignmentFlag.AlignRight | middle)
        grid.addWidget(self._spent, row, 2, middle)
        self._field = make_amount_field(theme, None, tr("Budget : {name}").format(name=name))
        self._field.textEdited.connect(lambda: self._error.hide())
        self._field.editingFinished.connect(lambda: self._finish())
        grid.addWidget(self._field, row, 3, middle)
        self._unit = make_label("", color=theme.slate_600, size=12)
        grid.addWidget(self._unit, row, 4, middle)

    def show_total(self, total: CategoryTotalItem | None, currency: str, *, is_known: bool) -> None:
        """Montre où en est la catégorie.

        Args:
            total: Ce qu'elle a coûté ce mois-ci, `None` si elle n'a ni opération ni budget.
            currency: Devise montrée.
            is_known: Faux pour un mois sans relevé : sa dépense est inconnue, ce n'est pas zéro.
        """
        spent = total.spent if total else _NOTHING
        budget, excess = (total.budget, total.excess) if total else (None, _NOTHING)
        self._spent.setText(amount_text(spent, currency) if is_known else "–")
        self._unit.setText(currency_unit(currency))
        self._over.setText(over_text(excess, currency))
        self._over.setVisible(bool(excess))
        rest = amount_text(_NOTHING if budget is None else budget - spent, currency)
        self._note.setText(tr("reste {amount}").format(amount=rest))
        self._note.setVisible(is_known and budget is not None and not excess)
        bar = QWidget()
        if is_known and budget is not None:
            color = self._theme.red if excess else self._theme.chart[0]
            # Une catégorie plus remboursée que payée n'a rien pris sur son budget.
            bar = Bar(self._theme, float(max(spent, _NOTHING)), float(budget), color)
        self._bar = swap_widget(self._grid, self._bar, bar)
        if not self._field.isModified():
            self._field.setText(plain_number(None if budget is None else float(budget)))

    def _finish(self) -> None:
        """Garde le budget tapé. Illisible, il reste dans le champ, et l'ancien n'a pas changé."""
        if not self._field.isModified():
            return
        text = self._field.text().strip()
        amount = typed_amount(text)
        if text and amount is None:
            unchanged = tr("Ton budget n'a pas changé.")
            self._error.setText(f"{refused_amount_text(text)} {unchanged}")
            self._error.show()
            return
        # Avant d'enregistrer : le module prévient aussitôt la page, qui réécrit alors le champ.
        self._field.setModified(False)
        self._save(amount)
