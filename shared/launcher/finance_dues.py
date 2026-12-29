"""Onglet « Échéances » du Finance Tracker : ce qui est à payer bientôt, et ce que l'on y ajoute."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QWidget

from shared.clean_text import one_line
from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card, make_row
from shared.launcher.finance_controls import DueItem, FinanceControls, UpcomingDueItem
from shared.launcher.finance_page import (
    LONGEST_NAME,
    UNANSWERED,
    FinanceForm,
    FinancePage,
    breakable,
    line_up,
    make_amount_field,
    make_entry,
    make_question_button,
    make_titled,
    quiet_button,
    typed_amount,
)
from shared.launcher.finance_words import (
    CURRENCIES,
    ONCE,
    REPEAT_LABELS,
    YEARLY,
    amount_text,
    counted,
    currency_text,
    due_amount,
    refused_amount_text,
    when_text,
)
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import (
    make_button,
    make_choice_button,
    make_line,
    make_paragraph,
    make_text_field,
)
from shared.ui_theme.theme import Theme

_NAME_PX = 220
# Un prélèvement mensuel n'est repéré qu'au troisième.
_MONTHS_NEEDED = 3
NO_NAME = "Donne-lui un nom, comme « Impôt sur le revenu »."
NO_CURRENCY = "Choisis la devise."
PAST_DAY = "Cette date est déjà passée : choisis-en une à venir."


class DuesPage(FinancePage):
    """Les prochains paiements, puis les échéances entrées à la main."""

    def __init__(self, theme: Theme, finance: FinanceControls) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            finance: Le module.
        """
        super().__init__(theme, finance)
        self.refresh()

    def _open_form(self, form: FinanceForm) -> None:
        super()._open_form(form)
        self.refresh()

    def _close_form(self) -> None:
        super()._close_form()
        self.refresh()

    @property
    def _is_filling(self) -> bool:
        """Un formulaire est ouvert : ce qui en ouvrirait un autre l'effacerait sans prévenir."""
        return isinstance(self._form, FinanceForm)

    def _content(self) -> list[QWidget]:
        theme, finance = self._theme, self._finance
        widgets = []
        if not self._is_filling:
            add = make_button(tr("Ajouter une échéance"), bg=theme.teal, fg=theme.white)
            add.clicked.connect(lambda: self._open_form(DueForm(theme, finance)))
            widgets.append(line_up(add))
        if soon := [due for due in finance.upcoming if due.day <= _month_end(finance.today)]:
            widgets.append(self._figures(soon))
        widgets.append(self._upcoming())
        if finance.dues:
            widgets.append(self._dues())
        if finance.hidden_dues:
            widgets.append(self._hidden())
        return widgets

    def _figures(self, soon: Sequence[UpcomingDueItem]) -> QWidget:
        """Un total par devise : Iris ne convertit rien.

        Sur un mois seulement : chaque paiement n'est annoncé qu'à sa prochaine date, et un loyer
        tombe deux fois en 60 jours.
        """
        cards: list[QWidget] = []
        for currency in dict.fromkeys(due.currency for due in soon):
            amounts = [due.amount for due in soon if due.currency == currency]
            known = [amount for amount in amounts if amount is not None]
            unknown = len(amounts) - len(known)
            text = amount_text(sum(known, Decimal(0)), currency) if known else "–"
            note = counted(len(known), "{n} paiement", "{n} paiements")
            if not known:
                note = counted(
                    unknown,
                    "{n} paiement dont le montant n'est pas connu",
                    "{n} paiements dont le montant n'est pas connu",
                )
            elif unknown:
                more = tr("plus {n} dont le montant n'est pas connu").format(n=unknown)
                note = f"{note}, {more}"
            figure = Figure(tr("À payer d'ici un mois"), text, note=note)
            cards.append(make_figure_card(self._theme, figure, is_strong=not cards))
        return make_row(*cards)

    def _upcoming(self) -> QWidget:
        theme, finance = self._theme, self._finance
        card, layout = make_chart_card(
            theme,
            tr("Les prochains paiements"),
            info=tr(
                "Iris repère les prélèvements qui reviennent dans tes opérations, et ajoute les "
                "échéances que tu entres toi-même. Il montre la prochaine date de chaque paiement, "
                "60 jours à l'avance au plus, et ne paie rien à ta place."
            ),
        )
        for note in make_due_notes(theme, finance):
            layout.addWidget(note)
        for due in finance.upcoming:
            layout.addWidget(make_line(theme))
            details = [long_date(due.day), when_text(due.day, finance.today)]
            actions = []
            if due.is_guessed:
                details.append(tr("payé {n} fois de suite").format(n=due.seen))
                hide = quiet_button(theme, tr("Ne plus me prévenir"))
                hide.setAccessibleName(f"{hide.text()} : {due.name}")
                hide.clicked.connect(lambda _=False, due=due: self._hide(due))
                actions.append(hide)
            amount = due_amount(due.amount, due.currency, is_guessed=due.is_guessed)
            layout.addWidget(make_entry(theme, due.name, " · ".join(details), amount, actions))
        return card

    def _dues(self) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, tr("Tes échéances"))
        for due in self._finance.dues:
            actions = []
            if not self._is_filling:
                change = quiet_button(theme, tr("Modifier"))
                change.clicked.connect(lambda _=False, due=due: self._correct(due))
                remove = quiet_button(theme, tr("Retirer"))
                remove.clicked.connect(lambda _=False, due=due: self._remove(due))
                actions = [change, remove]
            for button in actions:
                button.setAccessibleName(f"{button.text()} : {due.name}")
            detail = f"{long_date(due.day)} · {tr(REPEAT_LABELS[due.repeat])}"
            amount = due_amount(due.amount, due.currency)
            layout.addWidget(make_line(theme))
            layout.addWidget(make_entry(theme, due.name, detail, amount, actions))
        return card

    def _hidden(self) -> QWidget:
        """Les prélèvements que la personne a cachés : elle peut changer d'avis."""
        theme = self._theme
        card, layout = make_chart_card(theme, tr("Prélèvements dont Iris ne te prévient plus"))
        for key in self._finance.hidden_dues:
            # « marchand|jour|compte », ou un marchand seul.
            merchant, _, rest = key.partition("|")
            day = rest.partition("|")[0]
            when = counted(int(day), "vers le 1er du mois", "vers le {n} du mois") if day else ""
            again = quiet_button(theme, tr("Me prévenir à nouveau"))
            again.setAccessibleName(f"{again.text()} : {merchant} {when}".rstrip())
            again.clicked.connect(
                lambda _=False, key=key: self._change(lambda: self._finance.show_due(key))
            )
            layout.addWidget(make_line(theme))
            layout.addWidget(make_entry(theme, merchant.upper(), when, "", [again]))
        return card

    def _correct(self, due: DueItem) -> None:
        self._open_form(DueForm(self._theme, self._finance, due))

    def _remove(self, due: DueItem) -> None:
        question = tr("« {name} » disparaîtra de tes échéances. Rien ne change dans ta banque.")
        is_agreed = confirm(
            self,
            tr("Retirer cette échéance ?"),
            question.format(name=breakable(due.name)),
            tr("Retirer"),
            is_final=True,
        )
        if is_agreed:
            self._change(lambda: self._finance.remove_due(due.key))

    def _hide(self, due: UpcomingDueItem) -> None:
        question = tr(
            "« {name} » : Iris ne te préviendra plus de ce prélèvement. Il continue quand même : "
            "pour l'arrêter, demande-le à ta banque ou au marchand."
        )
        is_agreed = confirm(
            self,
            tr("Ne plus te prévenir ?"),
            question.format(name=breakable(due.name)),
            tr("Ne plus me prévenir"),
        )
        if is_agreed:
            self._change(lambda: self._finance.hide_due(due.key))


def make_due_notes(theme: Theme, finance: FinanceControls) -> list[QWidget]:
    """Dit ce qui manque aux prochains paiements, ou pourquoi il n'y en a aucun.

    Args:
        theme: Thème actif.
        finance: Le module.
    """
    if finance.silent_accounts:
        text = tr(
            "Il manque les prélèvements de {account} : Iris ne connaît ce compte que jusqu'au "
            "{day}."
        )
        return [
            make_paragraph(
                text.format(account=breakable(account.name), day=long_date(account.last)),
                theme.amber_dark,
            )
            for account in finance.silent_accounts
        ]
    if finance.upcoming:
        return []
    return [make_paragraph(_nothing_due_text(finance), theme.slate_600)]


def _nothing_due_text(finance: FinanceControls) -> str:
    """Dit qu'aucun paiement n'est attendu, ou ce qui manque à Iris pour l'affirmer."""
    reports = [finance.report(month) for month in finance.months[-_MONTHS_NEEDED:]]
    if len(reports) < _MONTHS_NEEDED or reports[0].since:
        return tr("Iris a besoin de trois mois de relevés pour repérer tes prélèvements.")
    if is_late(finance) or any(report.missing for report in reports):
        return tr("Il manque à Iris un relevé récent pour repérer tes prélèvements.")
    return tr("Aucun paiement attendu dans les 60 jours.")


def is_late(finance: FinanceControls) -> bool:
    """Vrai si Iris ne sait rien du mois dernier, ni de celui-ci : il lui manque un relevé.

    Args:
        finance: Le module.
    """
    last_month = (finance.today.replace(day=1) - timedelta(days=1)).replace(day=1)
    balances = [
        account.balance_day or date.min
        for account in finance.accounts
        if account.currency == finance.chosen_currency
    ]
    return max((*finance.months[-1:], *balances), default=date.min) < last_month


def _month_end(today: date) -> date:
    """Dernier jour « d'ici un mois » : jusque-là, ce qui est mensuel ne tombe qu'une fois."""
    after = QDate(today.year, today.month, today.day).addMonths(1)
    # Du 31 janvier, le mois va jusqu'au 28 février compris.
    if after.day() == today.day:
        after = after.addDays(-1)
    return date(after.year(), after.month(), after.day())


class DueForm(FinanceForm):
    """Ajouter une échéance, ou en modifier une."""

    def __init__(
        self, theme: Theme, finance: FinanceControls, corrected: DueItem | None = None
    ) -> None:
        """Construit les champs, remplis avec ce qui est déjà connu.

        Args:
            theme: Thème actif.
            finance: Le module.
            corrected: Échéance à modifier, `None` pour en ajouter une.
        """
        title = tr("Modifier une échéance") if corrected else tr("Ajouter une échéance")
        super().__init__(theme, title)
        self._finance, self._corrected = finance, corrected
        self._name = make_text_field(theme, LONGEST_NAME)
        self._name.setFixedWidth(_NAME_PX)
        self._name.setPlaceholderText(tr("Impôt sur le revenu"))
        self._name.setAccessibleName(tr("Nom"))
        self._day = DateButton(theme)
        self._day.setAccessibleName(tr("Date"))
        self._repeat = YEARLY
        # Sans aucun compte, rien ne dit la devise : la personne la choisit.
        self._currency = finance.chosen_currency or UNANSWERED
        if corrected is not None:
            self._name.setText(corrected.name)
            self._repeat, self._currency = corrected.repeat, corrected.currency
        self._day.date = corrected.day if corrected else finance.today
        repeats = {code: tr(label) for code, label in REPEAT_LABELS.items()}
        repeat = make_choice_button(theme, repeats, self._repeat, self._choose_repeat)
        repeat.setAccessibleName(tr("Se répète"))
        self._amount = make_amount_field(
            theme, corrected.amount if corrected else None, tr("Montant, si tu le connais")
        )
        for field in (self._name, self._amount):
            field.returnPressed.connect(self._save)
        codes = (self._currency, *finance.currencies, *CURRENCIES)
        currency = make_question_button(
            theme,
            {code: currency_text(code) for code in codes if code != UNANSWERED},
            self._currency,
            tr("Devise"),
            self._choose_currency,
        )
        self._fields.addWidget(
            line_up(
                *(
                    make_titled(theme, name, field)
                    for name, field in (
                        (tr("Nom"), self._name),
                        (tr("Date"), self._day),
                        (tr("Se répète"), repeat),
                        (tr("Montant, si tu le connais"), self._amount),
                        (tr("Devise"), currency),
                    )
                )
            )
        )

    def _choose_repeat(self, repeat: str) -> None:
        self._repeat = repeat

    def _choose_currency(self, currency: str) -> None:
        self._currency = currency

    def _save(self) -> None:
        name, text = one_line(self._name.text(), LONGEST_NAME), self._amount.text().strip()
        amount = typed_amount(text)
        if not name:
            self._say(tr(NO_NAME))
        elif self._repeat == ONCE and self._day.date < self._finance.today:
            self._say(tr(PAST_DAY))
        elif text and amount is None:
            self._say(f"{refused_amount_text(text)} {tr('Ou laisse la case vide.')}")
        elif self._currency == UNANSWERED:
            self._say(tr(NO_CURRENCY))
        else:
            replacing = self._corrected.key if self._corrected else ""
            self._finish(
                self._finance.save_due(
                    name, self._day.date, self._repeat, amount, self._currency, replacing
                )
            )
