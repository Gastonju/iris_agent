"""Onglet « Comptes » du Finance Tracker : leurs soldes, leurs noms, et de quoi tout effacer."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card
from shared.launcher.finance_controls import AccountItem, FinanceControls
from shared.launcher.finance_draft import NO_NAME
from shared.launcher.finance_page import (
    LONGEST_NAME,
    FinanceForm,
    FinancePage,
    breakable,
    build_no_operation_card,
    make_entry,
    make_titled,
    quiet_button,
)
from shared.launcher.finance_words import amount_text, currency_text
from shared.launcher.widgets import make_button, make_line, make_text_field
from shared.ui_theme.theme import Theme


class AccountsPage(FinancePage):
    """Un compte par ligne, le total s'il est certain, et « Tout effacer »."""

    def __init__(self, theme: Theme, finance: FinanceControls) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            finance: Le module.
        """
        super().__init__(theme, finance)
        self.refresh()

    def _content(self) -> list[QWidget]:
        if not self._finance.accounts:
            return [build_no_operation_card(self._theme, self._finance), self._erase()]
        return [self._balance(), self._accounts(), self._erase()]

    def _balance(self) -> QWidget:
        """Le solde total, seulement si aucun solde ne manque."""
        finance = self._finance
        accounts = [
            account for account in finance.accounts if account.currency == finance.chosen_currency
        ]
        if finance.balance is None:
            names = ", ".join(account.name for account in accounts if account.balance is None)
            text, note = "–", tr("Solde inconnu : {names}").format(names=names)
        else:
            text = amount_text(finance.balance, finance.chosen_currency)
            note = _day_note({account.balance_day for account in accounts})
        info = tr("La somme des soldes que tes relevés donnent. Iris n'a pas accès à ta banque.")
        figure = Figure(tr("Solde total"), text, note=note, info=info)
        return make_figure_card(self._theme, figure, is_strong=finance.balance is not None)

    def _accounts(self) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, tr("Tes comptes"))
        for account in self._finance.accounts:
            rename = quiet_button(theme, tr("Renommer"))
            rename.clicked.connect(lambda _=False, account=account: self._rename(account))
            remove = quiet_button(theme, tr("Effacer"))
            remove.clicked.connect(lambda _=False, account=account: self._remove(account))
            for button in (rename, remove):
                button.setAccessibleName(f"{button.text()} : {account.name}")
            layout.addWidget(make_line(theme))
            layout.addWidget(
                make_entry(
                    theme, account.name, _detail(account), _balance_text(account), [rename, remove]
                )
            )
        return card

    def _rename(self, account: AccountItem) -> None:
        self._open_form(_NameForm(self._theme, self._finance, account))

    def _remove(self, account: AccountItem) -> None:
        question = tr(
            "Iris effacera « {name} » et toutes ses opérations. Rien ne change dans ta banque."
        )
        is_agreed = confirm(
            self,
            tr("Effacer ce compte ?"),
            question.format(name=breakable(account.name)),
            tr("Effacer"),
            is_final=True,
        )
        if is_agreed:
            self._change(lambda: self._finance.remove_account(account.key))

    def _erase(self) -> QWidget:
        theme = self._theme
        erase = make_button(tr("Tout effacer"), bg=theme.bg_card, fg=theme.red, border=theme.red)
        erase.clicked.connect(self._erase_all)
        note = tr("Tes comptes sont chiffrés sur ce PC, et ne le quittent jamais.")
        card, layout = make_chart_card(theme, tr("Tes données"), note=note)
        layout.addWidget(erase, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _erase_all(self) -> None:
        is_agreed = confirm(
            self,
            tr("Tout effacer ?"),
            tr(
                "Iris effacera pour de bon tes comptes, tes opérations, ton budget et tes "
                "échéances. Tu ne pourras pas revenir en arrière. Rien ne change dans ta banque."
            ),
            tr("Tout effacer"),
            is_final=True,
        )
        if is_agreed:
            self._change(self._finance.erase_all)


class _NameForm(FinanceForm):
    """Changer le nom d'un compte."""

    def __init__(self, theme: Theme, finance: FinanceControls, account: AccountItem) -> None:
        super().__init__(theme, tr("Renommer un compte"))
        self._finance, self._account = finance, account
        self._name = make_text_field(theme, LONGEST_NAME)
        self._name.setText(account.name)
        self._name.setAccessibleName(tr("Nom du compte"))
        self._fields.addWidget(make_titled(theme, tr("Nom du compte"), self._name))

    def _save(self) -> None:
        name = self._name.text().strip()
        if name:
            self._finish(self._finance.rename_account(self._account.key, name))
        else:
            self._say(tr(NO_NAME))


def _day_note(days: set[date | None]) -> str:
    """Jour du solde total, ou une mise en garde si les soldes n'ont pas tous le même."""
    day = next(iter(days), None)
    if len(days) == 1 and day is not None:
        return tr("au {day}").format(day=long_date(day))
    return tr("Ces soldes ne sont pas tous du même jour.")


def _balance_text(account: AccountItem) -> str:
    if account.balance is None:
        return tr("solde inconnu")
    return amount_text(account.balance, account.currency)


def _detail(account: AccountItem) -> str:
    """Devise du compte, et jour de son solde."""
    parts = [currency_text(account.currency)]
    if account.balance is not None and account.balance_day is not None:
        parts.append(tr("solde du {day}").format(day=long_date(account.balance_day)))
    return " · ".join(parts)
