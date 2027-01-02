"""Onglet « Vue d'ensemble » du Finance Tracker : un mois, tous les autres, où part l'argent."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from shared.bookkeeping import UnsortedMerchant
from shared.i18n import month_and_year, tr, translator
from shared.launcher.charts import Column, Columns, Level, Part
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import (
    Figure,
    make_chart_card,
    make_figure_card,
    make_legend,
    make_more_button,
    make_row,
    make_shares,
)
from shared.launcher.finance_connection import build_bank_notice
from shared.launcher.finance_controls import (
    CategoryTotalItem,
    FinanceControls,
    MonthReportItem,
    MonthTotalItem,
)
from shared.launcher.finance_dues import is_late, make_due_notes
from shared.launcher.finance_page import (
    FinancePage,
    MonthBar,
    MonthChoice,
    build_no_operation_card,
    knows_month,
    label_text,
    make_category_button,
    make_entry,
    month_to_show,
    quiet_button,
)
from shared.launcher.finance_words import (
    ACCOUNTS,
    BUDGET,
    DUES,
    OPERATIONS,
    TO_SORT,
    amount_text,
    category_name,
    counted,
    currency_unit,
    due_amount,
    missing_text,
    month_title,
    over_text,
    when_text,
)
from shared.launcher.ideas_page import number, short_money
from shared.launcher.widgets import (
    make_button,
    make_choice_button,
    make_label,
    make_line,
    make_paragraph,
)
from shared.ui_theme.theme import Theme

_DUES_SHOWN = 3
_MERCHANTS_SHOWN = 5
# Marchands ajoutés à chaque « Voir plus ».
_MORE_MERCHANTS = 20
_MILLION = 1_000_000
# En dessous, seuls les centimes distinguent deux montants.
_POCKET_MONEY = 10
# Ce que montre « Mois par mois » tant qu'aucune catégorie n'est choisie.
_EVERYTHING = ""
# Les trois cartes d'un mois : titre, explication, et chiffre.
_FIGURES: tuple[tuple[str, str, Callable[[MonthTotalItem], Decimal]], ...] = (
    (
        "Dépensé",
        "Les remboursements sont déduits. L'argent que tu déplaces entre tes propres comptes ne "
        "compte pas. S'il change de devise, vérifie-le : Iris n'en est pas toujours sûr. Pareil "
        "quand tu paies une carte de crédit qu'Iris suit aussi : ses achats sont déjà comptés.",
        lambda month: month.spent,
    ),
    (
        "Reçu",
        "L'argent que tu déplaces entre tes propres comptes ne compte pas. S'il change de devise, "
        "vérifie-le : Iris n'en est pas toujours sûr.",
        lambda month: month.income,
    ),
    (
        "Reste du mois",
        "Ce que tu as reçu, moins ce que tu as dépensé.",
        lambda month: month.income - month.spent,
    ),
)


class OverviewPage(FinancePage):
    """Le mois en trois chiffres, ses dépenses par catégorie, et ce qui demande un geste."""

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
            choice: Le mois et la catégorie regardés, partagés avec les autres onglets.
            on_open: Appelé avec le titre d'un onglet à ouvrir, et la seule catégorie à y montrer
                (vide : toutes).
        """
        super().__init__(theme, finance)
        self._on_open = on_open
        self._choice = choice
        # Par carte, combien de marchands y sont montrés.
        self._merchants_shown: defaultdict[str, int] = defaultdict(lambda: _MERCHANTS_SHOWN)
        self._has_just_accepted = False
        self.refresh()

    def _content(self) -> list[QWidget]:
        finance = self._finance
        widgets = [self._saved()] if finance.last_saved else []
        if finance.connection is not None:
            notice = build_bank_notice(
                self._theme, finance.connection, finance.today, lambda: self._on_open(ACCOUNTS, "")
            )
            widgets += [notice] if notice else []
        if not finance.months:
            return [*widgets, build_no_operation_card(self._theme, finance), self._dues()]
        last = finance.months[-1]
        report = finance.report(month_to_show(finance, self._choice.month))
        bar = MonthBar(self._theme, self._open_month)
        bar.show_month(finance.months, report)
        widgets.append(bar)
        if report.missing:
            widgets.append(make_paragraph(missing_text(report.missing), self._theme.amber_dark))
        if is_late(finance):
            text = tr(
                "Tes chiffres s'arrêtent en {month}. Importe le relevé suivant pour être à jour."
            ).format(month=month_and_year(last))
            widgets.append(make_paragraph(text, self._theme.amber_dark))
        widgets += self._figures(report)
        if len(finance.months) > 1:
            widgets.append(self._month_by_month(report.month))
        if over := [total for total in report.totals if total.excess]:
            widgets.append(self._over_budget(over, report.currency))
        widgets.append(make_row(self._spending(report), self._dues(), stretches=(3, 2)))
        if finance.guessed:
            widgets.append(self._guessed())
        if finance.proposed:
            widgets.append(self._proposed())
        if finance.unsorted:
            widgets.append(self._to_sort())
        return widgets

    # ─── Le mois ──────────────────────────────────────────────────────────────

    def _open_month(self, month: date) -> None:
        self._choice.open(month, self._finance.months)
        self.refresh()

    def _figures(self, report: MonthReportItem) -> list[QWidget]:
        history = self._finance.history(report.month)
        before, is_known = self._month_before(report), self._knows(report)
        # Une courbe a deux points au moins, et aucun mois compté pour zéro faute de relevé.
        has_trail = len(history) > 1 and all(self._knows(month) for month in history)
        partial = [rank for rank, month in enumerate(history) if not month.is_complete]
        cards: list[QWidget] = []
        for title, info, value in _FIGURES:
            figure = Figure(
                tr(title),
                amount_text(value(report), report.currency) if is_known else "–",
                note=_change_text(value(report) - value(before), before) if before else "",
                trail=[float(value(month)) for month in history] if has_trail else (),
                trail_text=tr("{what}, mois après mois").format(what=tr(title)),
                is_from_zero=True,
                partial=partial,
                info=tr(info),
            )
            cards.append(make_figure_card(self._theme, figure, is_strong=not cards))
        return [make_row(*cards), *self._legend(has_partial=has_trail and bool(partial))]

    def _legend(
        self, *, has_partial: bool, has_unknown: bool = False, has_over: bool = False
    ) -> list[QWidget]:
        """Ce que veulent dire les pointillés, les tirets et le rouge d'un dessin, s'il en a."""
        texts = [
            *([tr("En pointillés : mois incomplet.")] if has_partial else ()),
            *([tr("Un tiret : il manque un relevé.")] if has_unknown else ()),
            *([tr("En rouge : budget dépassé.")] if has_over else ()),
        ]
        return [make_paragraph(" ".join(texts), self._theme.slate_600, size=12)] if texts else []

    def _knows(self, month: MonthTotalItem) -> bool:
        return knows_month(self._finance, month)

    def _month_before(self, report: MonthReportItem) -> MonthReportItem | None:
        """Le mois d'avant, `None` si la comparaison tromperait : l'un des deux est incomplet."""
        rank = self._finance.months.index(report.month)
        if not rank or not report.is_complete:
            return None
        before = self._finance.report(self._finance.months[rank - 1])
        return before if before.is_complete else None

    # ─── Mois par mois ────────────────────────────────────────────────────────

    def _month_by_month(self, shown: date) -> QWidget:
        """Reçu et dépensé, ou une seule catégorie. Un clic sur un mois l'ouvre."""
        theme, finance = self._theme, self._finance
        history = self._twelve_around(shown)
        sums: defaultdict[str, Decimal] = defaultdict(Decimal)
        for total in (total for month in history for total in month.totals if total.spent):
            sums[total.category] += total.spent
        spent = sorted(sums, key=lambda code: -sums[code])
        names = {_EVERYTHING: tr("Reçu et dépensé"), **{c: category_name(c) for c in spent}}
        if followed := self._choice.followed:
            # Suivie, elle le reste sur douze mois où elle n'a rien coûté.
            names[followed] = category_name(followed)
        choice = make_choice_button(theme, names, followed, self._follow)
        choice.setAccessibleName(tr("À suivre mois par mois"))
        title = tr("Mois par mois, en {currency}").format(
            currency=currency_unit(finance.chosen_currency)
        )
        open_it = tr("Clique sur un mois pour l'ouvrir.")
        level, columns = None, [self._column(month, followed) for month in history]
        if followed:
            card, layout = make_chart_card(theme, title, note=open_it, action=choice)
            # Le budget est le même pour tous les mois.
            latest = _total_of(history[-1], followed)
            if latest and latest.budget:
                level = Level(float(latest.budget), f"{tr(BUDGET)} {_bar_text(latest.budget)}")
        else:
            left = tr("Au-dessus de chaque mois, ce qu'il en reste.")
            card, layout = make_chart_card(theme, title, note=f"{left} {open_it}", action=choice)
            colors = ((tr("Reçu"), theme.chart[1]), (tr("Dépensé"), theme.chart[0]))
            layout.addWidget(make_legend(theme, colors))
        layout.addWidget(
            Columns(
                theme,
                columns,
                level=level,
                chosen=[month.month for month in history].index(shown),
                on_choose=lambda rank: self._open_month(history[rank].month),
            )
        )
        has_partial = any(column.is_partial for column in columns)
        has_unknown = any(column.value is None for column in columns)
        has_over = any(column.color == theme.red for column in columns)
        for legend in self._legend(
            has_partial=has_partial, has_unknown=has_unknown, has_over=has_over
        ):
            layout.addWidget(legend)
        return card

    def _twelve_around(self, shown: date) -> Sequence[MonthTotalItem]:
        """Les douze derniers mois, ou les douze d'avant, et ainsi de suite jusqu'à celui montré.

        Un clic sur un mois dessiné laisse ainsi les autres à leur place.
        """
        months = self._finance.months
        last, size = len(months) - 1, len(self._finance.history(months[-1]))
        until = last - (last - months.index(shown)) // size * size
        return self._finance.history(months[max(until, size - 1)])

    def _follow(self, category: str) -> None:
        self._choice.followed = category
        self.refresh()

    def _column(self, month: MonthTotalItem, followed: str) -> Column:
        """Un mois. Sans relevé, ses montants sont inconnus : ce n'est pas zéro."""
        theme, finance = self._theme, self._finance
        currency = finance.chosen_currency
        locale, title = QLocale(translator.language), month_title(month.month)
        unknown = Column(
            name=locale.standaloneMonthName(month.month.month, QLocale.FormatType.ShortFormat),
            value=None,
            text="–",
            color=theme.chart[0],
            note=str(month.month.year),
            detail=f"{title} : –",
        )
        if not self._knows(month):
            return unknown
        known = replace(unknown, is_partial=not month.is_complete)
        if known.is_partial:
            title = f"{title} ({tr('mois incomplet')})"
        if followed:
            total = _total_of(month, followed)
            spent = total.spent if total else Decimal(0)
            if not spent and finance.report(month.month).missing:
                # Cette dépense est peut-être dans le relevé qui manque.
                return unknown
            told = amount_text(spent, currency)
            if total and total.budget is not None:
                budget = amount_text(total.budget, currency)
                told = tr("{spent} sur {budget}").format(spent=told, budget=budget)
            return replace(
                known,
                value=float(spent),
                text=_bar_text(spent),
                color=theme.red if total and total.excess else theme.chart[0],
                detail=f"{title} : {told}",
            )
        left = month.income - month.spent
        parts = ((name, value(month)) for name, _info, value in _FIGURES)
        told = " · ".join(f"{tr(name)} {amount_text(amount, currency)}" for name, amount in parts)
        return replace(
            known,
            value=float(month.income),
            text=f"{'+' if left > 0 else ''}{_bar_text(left)}",
            color=theme.chart[1],
            beside=(float(month.spent), theme.chart[0]),
            detail=f"{title} : {told}",
        )

    # ─── Les dépenses ─────────────────────────────────────────────────────────

    def _spending(self, report: MonthReportItem) -> QWidget:
        """Anneau des catégories. Une catégorie négative ne se dessine pas : elle est écrite."""
        theme, currency = self._theme, report.currency
        card, layout = make_chart_card(theme, tr("Où part ton argent"))
        if parts := _parts(theme, report):
            centre = short_money(float(report.spent), currency)
            layout.addWidget(make_shares(theme, parts, centre, tr("Dépensé")))
        else:
            text = tr("Aucune dépense connue pour ce mois.")
            layout.addWidget(make_paragraph(text, theme.slate_600))
        if refunded := [total for total in report.totals if total.spent < 0]:
            names = ", ".join(
                f"{category_name(total.category)} ({amount_text(-total.spent, currency)})"
                for total in refunded
            )
            text = tr("Plus remboursé que payé, donc absent du dessin : {names}.")
            layout.addWidget(make_paragraph(text.format(names=names), theme.slate_600, size=12))
        layout.addStretch(1)
        return card

    def _over_budget(self, over: Sequence[CategoryTotalItem], currency: str) -> QWidget:
        theme = self._theme
        see = make_more_button(theme, tr(BUDGET), tr("Voir le budget"))
        see.clicked.connect(lambda: self._on_open(BUDGET, ""))
        title = counted(len(over), "{n} budget dépassé", "{n} budgets dépassés")
        card, layout = make_chart_card(theme, title, action=see)
        for total in over:
            layout.addWidget(make_line(theme))
            text = tr("{spent} sur {budget}").format(
                spent=amount_text(total.spent, currency),
                budget=amount_text(total.budget or Decimal(0), currency),
            )
            excess = make_label(
                over_text(total.excess, currency), color=theme.red, size=13, bold=True
            )
            name = category_name(total.category)
            layout.addWidget(make_entry(theme, name, text, actions=[excess]))
        return card

    # ─── À payer, à classer ───────────────────────────────────────────────────

    def _dues(self) -> QWidget:
        theme, finance = self._theme, self._finance
        see = make_more_button(theme, tr(DUES))
        see.clicked.connect(lambda: self._on_open(DUES, ""))
        card, layout = make_chart_card(theme, tr("À payer bientôt"), action=see)
        for note in make_due_notes(theme, finance):
            layout.addWidget(note)
        for due in finance.upcoming[:_DUES_SHOWN]:
            layout.addWidget(make_line(theme))
            amount = due_amount(due.amount, due.currency, is_guessed=due.is_guessed)
            detail = f"{when_text(due.day, finance.today)} · {amount}"
            layout.addWidget(make_entry(theme, due.name, detail))
        layout.addStretch(1)
        return card

    def _to_sort(self) -> QWidget:
        """Les marchands qui pèsent le plus. Un choix vaut pour toutes leurs opérations."""
        theme, merchants = self._theme, self._finance.unsorted
        see = make_more_button(theme, tr(OPERATIONS))
        see.clicked.connect(lambda: self._on_open(OPERATIONS, TO_SORT))
        note = tr(
            "Tous mois confondus. Ton choix vaut pour toutes les opérations du marchand, et pour "
            "les suivantes. « Revenus » ne vaut que pour l'argent reçu."
        )
        card, layout = make_chart_card(theme, category_name(TO_SORT), note=note, action=see)
        self._add_merchants(layout, "unsorted", merchants)
        return card

    def _guessed(self) -> QWidget:
        """Ce qu'Iris a deviné, déjà compté : à accepter d'un coup, ou à corriger."""
        merchants = self._finance.guessed
        title = counted(
            len(merchants), "{n} commerce classé par Iris", "{n} commerces classés par Iris"
        )
        note = tr(
            "Tous mois confondus, et déjà comptés. Iris se trompe environ une fois sur dix : "
            "corrige ce qui est faux, puis accepte le reste d'un clic."
        )
        return self._to_accept("guessed", title, note, merchants, self._finance.accept_guesses)

    def _proposed(self) -> QWidget:
        """Ce dont Iris n'est pas sûr, pas encore compté : à corriger, puis à accepter d'un coup."""
        merchants = self._finance.proposed
        title = counted(len(merchants), "{n} proposition d'Iris", "{n} propositions d'Iris")
        note = tr(
            "Tous mois confondus. À vérifier : Iris se trompe sur un commerce sur trois, et ne "
            "sait pas si un virement va vers un autre compte à toi. Corrige ce qui est faux, puis "
            "accepte le reste d'un clic. En attendant, ces montants restent dans « À classer »."
        )
        return self._to_accept("proposed", title, note, merchants, self._finance.accept_proposals)

    def _to_accept(
        self,
        name: str,
        title: str,
        note: str,
        merchants: Sequence[UnsortedMerchant],
        accept: Callable[[], bool],
    ) -> QWidget:
        """Des marchands et leur catégorie, avec un seul bouton pour dire oui à tous."""
        theme = self._theme
        button = make_button(tr("Tout accepter"), bg=theme.teal, fg=theme.white)
        button.setAccessibleName(f"{button.text()} : {title}")
        button.clicked.connect(lambda: self._accept(accept))
        if self._has_just_accepted:
            # La carte d'au-dessus vient de partir, et ce bouton arrive sous la souris : un
            # double-clic dirait oui aux deux.
            button.setEnabled(False)
            wait = QApplication.doubleClickInterval()
            QTimer.singleShot(wait, button, lambda: button.setEnabled(True))
        card, layout = make_chart_card(theme, title, note=note, action=button)
        self._add_merchants(layout, name, merchants)
        return card

    def _accept(self, accept: Callable[[], bool]) -> None:
        self._has_just_accepted = True
        self._change(accept)
        self._has_just_accepted = False

    def _add_merchants(
        self, layout: QVBoxLayout, name: str, merchants: Sequence[UnsortedMerchant]
    ) -> None:
        """Les premiers marchands d'une carte, et de quoi voir les suivants."""
        shown = self._merchants_shown[name]
        for merchant in merchants[:shown]:
            layout.addWidget(make_line(self._theme))
            layout.addWidget(self._merchant(merchant))
        if (rest := len(merchants) - shown) > 0:
            more = quiet_button(self._theme, tr("Voir plus ({n})").format(n=number(rest, 0)))
            more.clicked.connect(lambda: self._show_more(name))
            layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

    def _show_more(self, name: str) -> None:
        self._merchants_shown[name] += _MORE_MERCHANTS
        self.refresh()

    def _merchant(self, merchant: UnsortedMerchant) -> QWidget:
        """Un marchand, et le bouton de sa catégorie : elle vaut pour toutes ses opérations."""
        label = label_text(merchant.label)
        choice = make_category_button(
            self._theme,
            merchant.guess or TO_SORT,
            label,
            partial(self._classify, merchant.key),
        )
        count = counted(merchant.count, "{n} opération", "{n} opérations")
        amount = amount_text(merchant.amount, merchant.currency, signed=True)
        return make_entry(self._theme, label, count, amount, [choice])

    def _classify(self, key: str, category: str) -> None:
        self._change(lambda: self._finance.choose_category(key, category, for_all=True))

    # ─── Le dernier relevé ────────────────────────────────────────────────────

    def _saved(self) -> QWidget:
        count = self._finance.last_saved
        title = counted(count, "{n} opération ajoutée", "{n} opérations ajoutées")
        undo = quiet_button(self._theme, tr("Retirer"))
        undo.setAccessibleName(f"{undo.text()} : {title}")
        undo.clicked.connect(self._undo)
        note = counted(
            count,
            "Tu peux encore la retirer.",
            "Tu peux encore les retirer.",
        )
        card, _layout = make_chart_card(self._theme, title, note=note, action=undo)
        return card

    def _undo(self) -> None:
        is_agreed = confirm(
            self,
            tr("Retirer ces opérations ?"),
            tr(
                "Iris retirera tout ce que ton dernier relevé a ajouté. Ce que tu avais avant ne "
                "change pas."
            ),
            tr("Retirer"),
        )
        if is_agreed:
            self._change(self._finance.undo_statement)


def _change_text(change: Decimal, before: MonthReportItem) -> str:
    """Évolution depuis le mois d'avant, en mots : dépenser plus n'est ni vert ni rouge."""
    month = month_and_year(before.month)
    if not change:
        return tr("comme en {month}").format(month=month)
    text = tr("{amount} de plus qu'en {month}" if change > 0 else "{amount} de moins qu'en {month}")
    return text.format(amount=short_money(abs(float(change)), before.currency), month=month)


def _parts(theme: Theme, report: MonthReportItem) -> list[Part]:
    """Parts de l'anneau : les plus grosses en couleur, les autres en gris.

    « À classer » est d'un gris plus marqué : c'est la seule qui demande un geste.
    """
    spent = {total.category: total.spent for total in report.totals if total.spent > 0}
    whole = sum(spent.values())
    unsorted = spent.pop(TO_SORT, Decimal(0))
    largest = list(spent.items())[: len(theme.chart)]
    rest = sum(spent.values()) - sum(amount for _category, amount in largest)
    drawn = [
        *zip((category_name(category) for category, _amount in largest), theme.chart, strict=False),
        (tr("Les autres"), theme.slate_400),
        (category_name(TO_SORT), theme.slate_600),
    ]
    amounts = [*(amount for _category, amount in largest), rest, unsorted]
    return [
        Part(name, float(amount / whole), amount_text(Decimal(amount), report.currency), color)
        for (name, color), amount in zip(drawn, amounts, strict=True)
        if amount
    ]


def _total_of(month: MonthTotalItem, category: str) -> CategoryTotalItem | None:
    """Ce qu'une catégorie a coûté ce mois-là, `None` si elle n'a ni opération ni budget."""
    return next((total for total in month.totals if total.category == category), None)


def _bar_text(spent: Decimal) -> str:
    """Montant court, sans devise : plus large que sa barre, il serait coupé et se lirait faux."""
    if abs(spent) >= _MILLION:
        return tr("{n} M").format(n=number(float(spent) / _MILLION, 1))
    return number(float(spent), 2 if 0 < abs(spent) < _POCKET_MONEY else 0)
