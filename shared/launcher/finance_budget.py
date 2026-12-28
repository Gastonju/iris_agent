"""Onglet « Budget » du Finance Tracker : une limite par catégorie, et ce qui est déjà dépensé."""

from __future__ import annotations

from collections.abc import Callable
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
    build_no_operation_card,
    make_amount_field,
    typed_amount,
)
from shared.launcher.finance_words import (
    OPERATIONS,
    SPENDING,
    TO_SORT,
    amount_text,
    category_name,
    counted,
    missing_text,
    month_title,
    over_text,
    until_text,
)
from shared.launcher.holdings_form import plain_number
from shared.launcher.widgets import make_label, make_line, make_paragraph, swap_widget
from shared.ui_theme.theme import Theme

_NOTHING = Decimal(0)
_SPENT_PX = 90
IMPOSSIBLE = "Écris un montant au-dessus de zéro, comme 250 ou 49,90. L'ancien n'a pas changé."


class BudgetPage(FinancePage):
    """Le total des budgets, puis une ligne par catégorie."""

    def __init__(
        self, theme: Theme, finance: FinanceControls, on_open: Callable[[str, str], None]
    ) -> None:
        """Construit la page, sur le dernier mois connu.

        Args:
            theme: Thème actif.
            finance: Le module.
            on_open: Appelé avec le titre d'un onglet à ouvrir, et la seule catégorie à y montrer.
        """
        super().__init__(theme, finance)
        self._on_open = on_open
        self._card, layout = make_chart_card(
            theme,
            tr("Budget de chaque mois"),
            note=tr("Écris ce que tu veux dépenser au plus. Vide une case pour ne plus en avoir."),
        )
        # Les champs ne sont jamais refaits : un relevé qui arrive n'efface pas ce qui s'y tape.
        self._lines = self._build_lines(layout)
        self._layout.addWidget(self._card)
        self.refresh()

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
            grid.addWidget(make_line(self._theme), 1 + 2 * rank, 0, 1, 4)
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
        months = self._finance.months
        self._card.setVisible(bool(months))
        if months:
            report = self._finance.report(months[-1])
            totals = {total.category: total for total in report.totals}
            for category, line in self._lines.items():
                line.show_total(totals.get(category), report.currency)

    def _content(self) -> list[QWidget]:
        theme, finance = self._theme, self._finance
        if not finance.months:
            return [build_no_operation_card(theme, finance)]
        report = finance.report(finance.months[-1])
        title = " · ".join(filter(None, (month_title(report.month), until_text(report.until))))
        widgets: list[QWidget] = [make_paragraph(title, theme.slate_900, size=16, bold=True)]
        if report.missing:
            widgets.append(make_paragraph(missing_text(report.missing), theme.amber_dark))
        planned = [total for total in report.totals if total.budget is not None]
        if planned:
            widgets.append(self._figures(planned, report.currency))
        if report.unsorted:
            widgets.append(self._unsorted(report))
        return widgets

    def _figures(self, planned: list[CategoryTotalItem], currency: str) -> QWidget:
        """Compare ce qui se compare : seulement les catégories qui ont un budget."""
        whole = sum((total.budget or _NOTHING for total in planned), _NOTHING)
        spent = sum((total.spent for total in planned), _NOTHING)
        cards: list[QWidget] = []
        is_over = spent > whole
        for title, amount, info in (
            (tr("Total des budgets"), whole, ""),
            (
                tr("Dépensé sur ces budgets"),
                spent,
                tr("Seulement dans les catégories qui ont un budget."),
            ),
            (tr("Dépassement") if is_over else tr("Reste"), abs(whole - spent), ""),
        ):
            figure = Figure(title, amount_text(amount, currency), info=info)
            cards.append(make_figure_card(self._theme, figure, is_strong=not cards))
        return make_row(*cards)

    def _unsorted(self, report: MonthReportItem) -> QWidget:
        theme = self._theme
        see = make_more_button(theme, category_name(TO_SORT), tr("Les classer"))
        see.clicked.connect(lambda: self._on_open(OPERATIONS, TO_SORT))
        title = counted(report.unsorted, "{n} opération à classer", "{n} opérations à classer")
        note = tr("Tant que tu ne les as pas classées, elles ne comptent dans aucun budget.")
        card, _layout = make_chart_card(theme, title, note=note, action=see)
        return card


class _BudgetLine:
    """Une catégorie : son nom, sa barre, ce qui est dépensé, et le champ de son budget."""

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
        self._error = make_paragraph(tr(IMPOSSIBLE), theme.red, size=12)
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

    def show_total(self, total: CategoryTotalItem | None, currency: str) -> None:
        """Montre où en est la catégorie.

        Args:
            total: Ce qu'elle a coûté ce mois-ci, `None` si elle n'a ni opération ni budget.
            currency: Devise montrée.
        """
        spent = total.spent if total else _NOTHING
        budget, excess = (total.budget, total.excess) if total else (None, _NOTHING)
        self._spent.setText(amount_text(spent, currency))
        self._over.setText(over_text(excess, currency))
        self._over.setVisible(bool(excess))
        rest = amount_text(_NOTHING if budget is None else budget - spent, currency)
        self._note.setText(tr("reste {amount}").format(amount=rest))
        self._note.setVisible(budget is not None and not excess)
        bar = QWidget()
        if budget is not None:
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
            self._error.show()
            return
        # Avant d'enregistrer : le module prévient aussitôt la page, qui réécrit alors le champ.
        self._field.setModified(False)
        self._save(amount)
