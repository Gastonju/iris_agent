"""Onglet « Comptes » du Finance Tracker : leurs soldes, leurs noms, et de quoi tout effacer."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from shared.clean_text import one_line
from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card
from shared.launcher.finance_connection import build_bank_card
from shared.launcher.finance_controls import AccountItem, FinanceControls
from shared.launcher.finance_draft import NO_NAME
from shared.launcher.finance_page import (
    KEPT_HERE,
    LONGEST_NAME,
    FinanceForm,
    FinancePage,
    breakable,
    build_no_operation_card,
    make_entry,
    make_titled,
    quiet_button,
)
from shared.launcher.finance_words import BANK_PROBLEM_TEXTS, amount_text, currency_text
from shared.launcher.widgets import make_button, make_line, make_text_field
from shared.ui_theme.theme import Theme


class AccountsPage(FinancePage):
    """Un compte par ligne, le total de ceux dont le solde est connu, et « Tout effacer »."""

    def __init__(
        self, theme: Theme, finance: FinanceControls, on_erased: Callable[[], None]
    ) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            finance: Le module.
            on_erased: Appelé une fois tout effacé.
        """
        super().__init__(theme, finance)
        self._on_erased = on_erased
        self.refresh()

    def refresh(self) -> None:
        """Montre ce que le module sait maintenant. Un compte effacé ne se renomme plus."""
        super().refresh()
        keys = {account.key for account in self._finance.accounts}
        if isinstance(self._form, _NameForm) and self._form.key not in keys:
            self._close_form()

    def _content(self) -> list[QWidget]:
        finance, theme = self._finance, self._theme
        cards = (
            [self._balance(), self._accounts()]
            if finance.accounts
            else [build_no_operation_card(theme, finance)]
        )
        if finance.connection is not None:
            cards.append(build_bank_card(theme, finance.connection, finance.today))
        return [*cards, self._erase()]

    def _balance(self) -> QWidget:
        """La somme des soldes connus. Ceux qui manquent sont nommés, jamais comptés pour zéro."""
        finance, currency = self._finance, self._finance.chosen_currency
        accounts = [account for account in finance.accounts if account.currency == currency]
        unknown = [account.name for account in accounts if account.balance is None]
        if finance.balance is None:
            text, note = "–", tr("Solde inconnu : {names}").format(names=", ".join(unknown))
        else:
            text = amount_text(finance.balance, currency)
            days = {account.balance_day for account in accounts if account.balance is not None}
            note = _without_note(unknown) or _day_note(days)
        info = (
            tr("La somme du dernier solde connu de chaque compte.")
            if len(accounts) == len(finance.accounts)
            else tr("La somme du dernier solde connu de tes comptes dans cette devise.")
        )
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
        erased = tr("Iris effacera « {name} » et toutes ses opérations.")
        effects = [erased.format(name=breakable(account.name))]
        if len(self._finance.accounts) > 1:
            effects.append(
                tr(
                    "Si tu as viré de l'argent entre ce compte et un autre, l'autre moitié du "
                    "virement pourra compter comme une dépense ou une rentrée d'argent."
                )
            )
        if account.bank_id and self._has_banks():
            effects.append(
                tr(
                    "Il ne le lira plus dans ta banque, sauf si tu connectes à nouveau cette "
                    "banque."
                )
            )
        effects.append(tr("Rien ne change dans ta banque."))
        title, question = tr("Effacer ce compte ?"), " ".join(effects)
        if confirm(self, title, question, tr("Effacer"), is_final=True):
            self._change(lambda: self._finance.remove_account(account.key))

    def _has_banks(self) -> bool:
        connection = self._finance.agreement
        return connection is not None and bool(connection.links)

    def _erase(self) -> QWidget:
        theme = self._theme
        erase = make_button(tr("Tout effacer"), bg=theme.bg_card, fg=theme.red, border=theme.red)
        erase.clicked.connect(self._erase_all)
        card, layout = make_chart_card(theme, tr("Tes données"), note=tr(KEPT_HERE))
        layout.addWidget(erase, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _erase_all(self) -> None:
        question = tr(
            "Iris effacera pour de bon tes comptes, tes opérations, ton budget et tes échéances. "
            "Tu ne pourras pas revenir en arrière. Rien ne change dans ta banque."
        )
        if self._has_banks():
            # Sans la clé, Iris ne peut pas les déconnecter, et rien d'autre ici ne le dirait.
            has_key = self._finance.connection is not None
            end = (
                "Tes banques seront aussi déconnectées."
                if has_key
                else BANK_PROBLEM_TEXTS["no_key"]
            )
            question = f"{question} {tr(end)}"
        is_agreed = confirm(self, tr("Tout effacer ?"), question, tr("Tout effacer"), is_final=True)
        if is_agreed and self._change(self._finance.erase_all):
            self._on_erased()


class _NameForm(FinanceForm):
    """Changer le nom d'un compte."""

    def __init__(self, theme: Theme, finance: FinanceControls, account: AccountItem) -> None:
        super().__init__(theme, tr("Renommer un compte"))
        self._finance, self.key = finance, account.key
        self._name = make_text_field(theme, LONGEST_NAME)
        self._name.setText(account.name)
        self._name.setAccessibleName(tr("Nom du compte"))
        self._fields.addWidget(make_titled(theme, tr("Nom du compte"), self._name))

    def _save(self) -> None:
        name = one_line(self._name.text(), LONGEST_NAME)
        if name:
            self._finish(self._finance.rename_account(self.key, name))
        else:
            self._say(tr(NO_NAME))


def _day_note(days: set[date | None]) -> str:
    """Jour du solde total, ou une mise en garde si les soldes n'ont pas tous le même."""
    day = next(iter(days), None)
    if len(days) == 1 and day is not None:
        return tr("au {day}").format(day=long_date(day))
    return tr("Ces soldes ne sont pas tous du même jour.")


def _without_note(names: list[str]) -> str:
    """Les comptes que le total laisse de côté. Vide s'il les compte tous."""
    if not names:
        return ""
    if len(names) == 1:
        return tr("Sans {names} : son solde est inconnu.").format(names=names[0])
    return tr("Sans {names} : leurs soldes sont inconnus.").format(names=", ".join(names))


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
