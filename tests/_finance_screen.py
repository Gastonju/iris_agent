"""Faux module Finance Tracker, pour essayer son écran sans fichier ni coffre.

Ses comptes sont inventés. Il retient chaque demande de l'écran dans `asked`, et refuse tout ce qui
s'enregistre quand `refuses` est vrai, comme un PC dont le disque ne répond pas.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TypeVar

import pytest
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFontDatabase, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget

from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    Column,
    ColumnRole,
    FoundOperation,
    Layout,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Due, Repeat
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.entities.report import (
    CategoryTotal,
    MonthReport,
    MonthTotal,
    SilentAccount,
    UpcomingDue,
)
from shared.bookkeeping import BankLine, ConnectedBank, PartChoice, UnsortedMerchant
from shared.launcher.finance_controls import FinanceControls
from shared.launcher.finance_screen import FinanceScreen
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import theme_manager
from tests._finance import MAIN, SAVINGS, TODAY
from tests._portfolio import shown_button

Found = TypeVar("Found", bound=QWidget)

DECEMBER, NOVEMBER, OCTOBER = date(2026, 12, 1), date(2026, 11, 1), date(2026, 10, 1)
DOLLARS = Account("dollars", "Compte en dollars", "USD", Decimal("80.00"), date(2026, 12, 20))


@dataclass(frozen=True)
class Line:
    """Une opération gardée. `merchant` est vide quand le libellé ne nomme personne."""

    key: str
    day: date
    label: str
    amount: Decimal
    category: str = "to_sort"
    merchant: str = ""
    account: str = "main"
    is_chosen: bool = False
    is_guessed: bool = False
    idea: str = ""


def line(
    day: date,
    label: str,
    amount: str,
    category: str = "to_sort",
    *,
    merchant: str | None = None,
    account: str = "main",
    is_guessed: bool = False,
    idea: str = "",
) -> Line:
    """Une opération. Son numéro et son marchand se déduisent du libellé, sauf s'ils sont donnés."""
    named, key = label if merchant is None else merchant, f"{day}-{label}-{amount}"
    exact = Decimal(amount)
    return Line(key, day, label, exact, category, named, account, is_guessed=is_guessed, idea=idea)


class FakeFinance(QObject):
    """Tout ce que l'écran peut lire et demander."""

    changed = Signal()

    def __init__(
        self,
        lines: Sequence[Line] = (),
        *,
        accounts: Sequence[Account] = (MAIN, SAVINGS),
        budgets: Mapping[str, str] | None = None,
        dues: Sequence[Due] = (),
        upcoming: Sequence[UpcomingDue] = (),
        state: str = "ready",
        status: ModuleStatus = ModuleStatus.RUNNING,
    ) -> None:
        """Range ce que la personne est censée avoir déjà donné."""
        super().__init__()
        self.lines, self.accounts = list(lines), list(accounts)
        self.budgets = {name: Decimal(amount) for name, amount in (budgets or {}).items()}
        self.dues, self.upcoming = list(dues), list(upcoming)
        self.silent_accounts: list[SilentAccount] = []
        self.hidden_dues: list[str] = []
        self.state, self.status, self.today = state, status, TODAY
        self.chosen_currency = accounts[0].currency if accounts else ""
        # Mois incomplets : premier et dernier jour connus, et comptes dont le relevé manque.
        self.since: dict[date, date] = {}
        self.until: dict[date, date] = {}
        self.missing: dict[date, tuple[str, ...]] = {}
        self.statement: BankStatement | None = None
        self.is_reading_file = False
        self.file_problem: str | None = None
        self.usual: dict[int, str] = {}
        self.known: dict[tuple[int, str], Sequence[str]] = {}
        self.last_saved = 0
        self.connection: FakeConnection | None = None
        self.agreement: FakeConnection | None = None
        self.refuses = False
        self.asked: list[tuple[object, ...]] = []

    # ─── Ce qu'il sait ────────────────────────────────────────────────────────

    @property
    def currencies(self) -> Sequence[str]:
        return tuple(dict.fromkeys(account.currency for account in self.accounts))

    @property
    def balance(self) -> Decimal | None:
        balances = [a.balance for a in self.accounts if a.currency == self.chosen_currency]
        known = [balance for balance in balances if balance is not None]
        return sum(known, Decimal(0)) if known else None

    @property
    def months(self) -> Sequence[date]:
        days = sorted(shown.day for shown in self._shown())
        months = [days[0].replace(day=1)] if days else []
        while months and months[-1] < days[-1].replace(day=1):
            months.append((months[-1] + timedelta(days=32)).replace(day=1))
        return tuple(months)

    def report(self, month: date, currency: str = "") -> MonthReport:
        is_known = month in (*self.months, self.today.replace(day=1))
        assert is_known, "l'écran demande un mois qu'Iris ne connaît pas"
        income, unsorted = Decimal(0), 0
        spent: dict[str, Decimal] = defaultdict(Decimal)
        for shown in self._shown(currency):
            if shown.day.replace(day=1) != month or shown.category == "internal":
                continue
            unsorted += shown.category == "to_sort"
            if shown.category == "income" or (shown.category == "to_sort" and shown.amount > 0):
                income += shown.amount
            else:
                spent[shown.category] -= shown.amount
        # Les mêmes budgets dans toutes les devises.
        totals = [
            CategoryTotal(Category(name), spent[name], self.budgets.get(name))
            for name in {**self.budgets, **spent}
        ]
        return MonthReport(
            month=month,
            currency=currency or self.chosen_currency,
            income=income,
            spent=sum(spent.values(), Decimal(0)),
            totals=tuple(sorted(totals, key=lambda total: -total.spent)),
            unsorted=unsorted,
            since=self.since.get(month),
            until=self.until.get(month),
            missing=self.missing.get(month, ()),
        )

    def history(self, until: date) -> Sequence[MonthTotal]:
        reports = [self.report(month) for month in self.months if month <= until][-12:]
        return [
            MonthTotal(report.month, report.income, report.spent, report.is_complete, report.totals)
            for report in reports
        ]

    def operations(
        self, *, month: date | None = None, category: str = "", account: str = "", text: str = ""
    ) -> Sequence[BankLine]:
        return [
            self._written(shown)
            for shown in sorted(self._shown(), key=lambda shown: shown.day, reverse=True)
            if (month is None or shown.day.replace(day=1) == month)
            and category in ("", shown.category)
            and account in ("", shown.account)
            and _plain(text) in _plain(shown.label)
        ]

    @property
    def unsorted_count(self) -> int:
        return sum(shown.category == "to_sort" for shown in self.lines)

    @property
    def unsorted(self) -> Sequence[UnsortedMerchant]:
        return self._merchants(
            [line for line in self._shown() if line.category == "to_sort" and not line.idea]
        )

    @property
    def guessed(self) -> Sequence[UnsortedMerchant]:
        return self._merchants([shown for shown in self._shown() if shown.is_guessed])

    @property
    def proposed(self) -> Sequence[UnsortedMerchant]:
        return self._merchants([shown for shown in self._shown() if shown.idea])

    def _merchants(self, asked: Sequence[Line]) -> Sequence[UnsortedMerchant]:
        merchants: dict[str, list[Line]] = defaultdict(list)
        for shown in asked:
            merchants[shown.merchant or shown.key].append(shown)
        found = [
            UnsortedMerchant(
                lines[-1].key,
                lines[-1].label,
                len(lines),
                sum((shown.amount for shown in lines), Decimal(0)),
                self.chosen_currency,
                lines[-1].category if lines[-1].is_guessed else lines[-1].idea,
            )
            for lines in merchants.values()
        ]
        return sorted(found, key=lambda merchant: -abs(merchant.amount))

    def _shown(self, currency: str = "") -> list[Line]:
        asked = currency or self.chosen_currency
        keys = {account.key for account in self.accounts if account.currency == asked}
        return [shown for shown in self.lines if shown.account in keys]

    def _written(self, shown: Line) -> BankLine:
        account = next(item for item in self.accounts if item.key == shown.account)
        return BankLine(
            key=shown.key,
            day=shown.day,
            label=shown.label,
            amount=shown.amount,
            currency=account.currency,
            account=account.name,
            category=shown.category,
            is_chosen=shown.is_chosen,
            is_guessed=shown.is_guessed,
            idea=shown.idea,
        )

    def count_alike(self, key: str, category: str) -> int:
        return len(self._alike(key, category))

    def _alike(self, key: str, category: str) -> list[str]:
        """Un revenu ne s'apprend que de l'argent reçu, et ne vaut que pour lui."""
        chosen = next(shown for shown in self.lines if shown.key == key)
        is_income = category == "income"
        if not chosen.merchant or (is_income and chosen.amount <= 0):
            return []
        return [
            shown.key
            for shown in self.lines
            if shown.merchant == chosen.merchant and (shown.amount > 0 or not is_income)
        ]

    # ─── Ce qu'on lui demande ─────────────────────────────────────────────────

    def set_enabled(self, enabled: bool) -> None:
        self.asked.append(("set_enabled", enabled))
        self.status = ModuleStatus.RUNNING if enabled else ModuleStatus.PAUSED
        self.changed.emit()

    def choose_currency(self, currency: str) -> None:
        self.asked.append(("choose_currency", currency))
        self.chosen_currency = currency
        self.changed.emit()

    def choose_category(self, key: str, category: str, *, for_all: bool) -> bool:
        def classify() -> None:
            alike = [key, *(self._alike(key, category) if for_all else ())]
            self.lines = [
                replace(shown, category=category, is_chosen=True, is_guessed=False, idea="")
                if shown.key in alike
                else shown
                for shown in self.lines
            ]

        return self._do(classify, "choose_category", key, category, for_all)

    def accept_guesses(self) -> bool:
        def accept() -> None:
            self.lines = [
                replace(shown, is_chosen=True, is_guessed=False) if shown.is_guessed else shown
                for shown in self.lines
            ]

        return self._do(accept, "accept_guesses")

    def accept_proposals(self) -> bool:
        def accept() -> None:
            self.lines = [
                replace(shown, category=shown.idea, is_chosen=True, idea="")
                if shown.idea
                else shown
                for shown in self.lines
            ]

        return self._do(accept, "accept_proposals")

    def remove_operation(self, key: str) -> bool:
        def remove() -> None:
            self.lines = [shown for shown in self.lines if shown.key != key]

        return self._do(remove, "remove_operation", key)

    def set_budget(self, category: str, amount: Decimal | None) -> bool:
        def keep() -> None:
            self.budgets.pop(category, None)
            if amount is not None:
                self.budgets[category] = amount

        return self._do(keep, "set_budget", category, amount)

    def rename_account(self, key: str, name: str) -> bool:
        def rename() -> None:
            self.accounts = [
                replace(account, name=name) if account.key == key else account
                for account in self.accounts
            ]

        return self._do(rename, "rename_account", key, name)

    def remove_account(self, key: str) -> bool:
        def remove() -> None:
            self.accounts = [account for account in self.accounts if account.key != key]
            self.lines = [shown for shown in self.lines if shown.account != key]
            if not self.accounts and not self.dues:
                self.state, self.chosen_currency = "empty", ""

        return self._do(remove, "remove_account", key)

    def start_over(self) -> bool:
        return self._do(self._forget_all, "start_over")

    def erase_all(self) -> bool:
        return self._do(self._forget_all, "erase_all")

    def save_due(
        self,
        name: str,
        day: date,
        repeat: str,
        amount: Decimal | None,
        currency: str,
        replacing: str = "",
    ) -> bool:
        def keep() -> None:
            due = Due(replacing or name, name, day, Repeat(repeat), currency, amount)
            self.dues = [*(known for known in self.dues if known.key != replacing), due]

        return self._do(keep, "save_due", name, day, repeat, amount, currency, replacing)

    def remove_due(self, key: str) -> bool:
        def remove() -> None:
            self.dues = [due for due in self.dues if due.key != key]

        return self._do(remove, "remove_due", key)

    def hide_due(self, key: str) -> bool:
        def hide() -> None:
            self.upcoming = [due for due in self.upcoming if due.key != key]

        return self._do(hide, "hide_due", key)

    def show_due(self, key: str) -> bool:
        return self._do(lambda: self.hidden_dues.remove(key), "show_due", key)

    def _do(self, action: Callable[[], None], name: str, *arguments: object) -> bool:
        """Note la demande, puis la fait et prévient l'écran, sauf si ce PC refuse tout."""
        self.asked.append((name, *arguments))
        if self.refuses:
            return False
        action()
        self.changed.emit()
        return True

    def _forget_all(self) -> None:
        self.lines, self.accounts, self.dues, self.upcoming = [], [], [], []
        self.state, self.chosen_currency = "empty", ""
        self.budgets.clear()

    # ─── Le relevé ────────────────────────────────────────────────────────────

    def read_file(self, path: Path) -> None:
        self.asked.append(("read_file", path))
        self.is_reading_file, self.file_problem = True, None
        self.changed.emit()

    def show_statement(self, statement: BankStatement) -> None:
        """Termine la lecture, comme le ferait le fil du module."""
        self.statement, self.is_reading_file = statement, False
        self.changed.emit()

    def show_problem(self, problem: str) -> None:
        """Termine la lecture d'un fichier qui ne donne rien."""
        self.file_problem, self.is_reading_file = problem, False
        self.changed.emit()

    def choose_columns(self, roles: Sequence[str]) -> None:
        self.asked.append(("choose_columns", tuple(roles)))

    def choose_day_order(self, month_first: bool) -> None:
        self.asked.append(("choose_day_order", month_first))

    def choose_if_card(self, is_card: bool) -> None:
        self.asked.append(("choose_if_card", is_card))

    def usual_account(self, part: int) -> str:
        return self.usual.get(part, "")

    def compare(self, part: int, account: str) -> Sequence[str]:
        assert self.statement is not None
        everything_new = ["new"] * len(self.statement.parts[part].operations)
        return self.known.get((part, account), everything_new)

    def save_statement(self, choices: Sequence[PartChoice]) -> bool:
        def keep() -> None:
            self.last_saved = sum(len(choice.kept) for choice in choices)
            self.statement, self.state = None, "ready"

        return self._do(keep, "save_statement", tuple(choices))

    def forget_file(self) -> None:
        self.asked.append(("forget_file",))
        self.statement, self.file_problem, self.is_reading_file = None, None, False
        self.changed.emit()

    def undo_statement(self) -> bool:
        def undo() -> None:
            self.last_saved = 0

        return self._do(undo, "undo_statement")


class FakeConnection:
    """La connexion directe à une banque. Ses demandes s'ajoutent à celles du faux module."""

    def __init__(
        self, finance: FakeFinance, *links: ConnectedBank, is_allowed: bool = True
    ) -> None:
        """Se branche sur le faux module, comme si ce PC avait une clé."""
        finance.connection = finance.agreement = self
        self._finance = finance
        self.links: Sequence[ConnectedBank] = links
        self.is_allowed = is_allowed
        self.step, self.country = "idle", ""
        self.problem: str | None = None
        self.may_be_open = False
        self.banks: Sequence[str] = ()

    def answer(self, **changes: object) -> None:
        """Change ce que l'écran voit, comme une réponse du service."""
        for name, value in changes.items():
            setattr(self, name, value)
        self._finance.changed.emit()

    def set_allowed(self, allowed: bool) -> None:
        self._note("set_allowed", allowed)
        self.answer(is_allowed=allowed)

    def look_up(self, country: str) -> None:
        self._note("look_up", country)
        self.answer(country=country, step="asking")

    def connect_to(self, name: str) -> None:
        self._note("connect_to", name)

    def finish(self, address: str) -> None:
        self._note("finish", address)

    def cancel(self) -> None:
        self._note("cancel")
        self.answer(step="idle")

    def renew(self, key: str) -> None:
        self._note("renew", key)

    def refresh(self, key: str) -> None:
        self._note("refresh", key)

    def check(self, key: str) -> None:
        self._note("check", key)

    def disconnect_from(self, key: str) -> None:
        self._note("disconnect_from", key)

    def _note(self, *asked: object) -> None:
        self._finance.asked.append(asked)


def connected(**changes: object) -> ConnectedBank:
    """Une banque lue la veille, dont l'accord dure encore six mois."""
    known = ConnectedBank(
        key="link",
        name="Banque des Dunes",
        country="FR",
        until=date(2027, 6, 26),
        read_at=datetime(2026, 12, 28, 21, 5),
        next_read=None,
        new_accounts=0,
        to_check=0,
        problem="",
    )
    return replace(known, **changes)  # type: ignore[arg-type]


# ─── L'écran, et ce qu'une personne y fait ───────────────────────────────────


def open_screen(finance: FinanceControls, tab: str = "") -> FinanceScreen:
    """L'écran, ouvert sur cet onglet, ou sur ce qu'il montre d'abord."""
    screen = FinanceScreen(theme_manager.current, finance, lambda: None)
    if tab:
        shown_button(screen, tab).click()
    return screen


def named(widget: QWidget, kind: type[Found], name: str) -> Found:
    """Premier élément affiché de cette sorte qui porte ce nom accessible."""
    return next(
        found
        for found in widget.findChildren(kind)
        if found.accessibleName() == name and found.isVisibleTo(widget)
    )


def button_texts(widget: QWidget) -> list[str]:
    """Texte de chaque bouton affiché, sans la flèche d'une liste."""
    return [
        button.text().removesuffix("  ▾")
        for button in widget.findChildren(QPushButton)
        if button.isVisibleTo(widget)
    ]


def type_in(field: QLineEdit, text: str, *, is_done: bool = True) -> None:
    """Remplace le texte d'un champ au clavier, puis appuie sur Entrée si c'est fini."""
    field.selectAll()
    QTest.keyClick(field, Qt.Key.Key_Backspace)
    for letter in text:
        # `QTest.keyClicks` arrête tout Python sur une lettre accentuée.
        key = QKeyEvent(QEvent.Type.KeyPress, 0, Qt.KeyboardModifier.NoModifier, letter)
        QApplication.sendEvent(field, key)
    if is_done:
        QTest.keyClick(field, Qt.Key.Key_Return)


def skip_without_letters() -> None:
    """Saute un essai de tailles quand Qt n'a aucune police : ses carrés sont bien plus larges.

    C'est le cas sous Windows, hors écran, sans `QT_QPA_FONTDIR` : ainsi sur GitHub.
    """
    if not QFontDatabase.families():
        pytest.skip("tailles vérifiables seulement avec de vraies lettres")


def settle() -> None:
    """Ce que fait l'application aux tours de boucle suivants."""
    for _turn in range(3):
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def click(button: QWidget) -> None:
    """Un vrai clic dans la fenêtre affichée : Iris travaille entre l'appui et le relâchement.

    Un bouton refait entre-temps n'en reçoit que la moitié, comme sous le doigt d'une personne.
    """
    window = button.window()
    place = button.mapTo(window, button.rect().center())
    for act in (QTest.mousePress, QTest.mouseRelease):
        act(window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier(0), place)
        settle()


def _follows_the_contract() -> FinanceControls:
    """Jamais appelée : `mypy` y vérifie que le faux module a tout ce que l'écran attend."""
    return FakeFinance()


def _plain(text: str) -> str:
    spread = unicodedata.normalize("NFD", text.casefold())
    return "".join(letter for letter in spread if not unicodedata.combining(letter))


# ─── Des comptes déjà remplis ─────────────────────────────────────────────────


def two_months(**changes: object) -> FakeFinance:
    """Novembre et décembre, dont chaque total se vérifie de tête.

    Décembre : 2 000 reçus, 1 018 dépensés (650 + 218 + 150). Novembre : 2 000 et 850.
    """
    lines = [
        line(date(2026, 11, 2), "SALAIRE NOVEMBRE", "2000.00", "income", merchant="SALAIRE"),
        line(date(2026, 11, 3), "LOYER", "-650.00", "housing"),
        line(date(2026, 11, 9), "SUPERMARCHE DU COIN", "-200.00", "groceries"),
        line(date(2026, 12, 1), "SALAIRE DECEMBRE", "2000.00", "income", merchant="SALAIRE"),
        line(date(2026, 12, 3), "LOYER", "-650.00", "housing"),
        line(date(2026, 12, 8), "SUPERMARCHE DU COIN", "-118.00", "groceries"),
        line(date(2026, 12, 15), "SUPERMARCHE DU COIN", "-100.00", "groceries"),
        line(date(2026, 12, 15), "QUINCAILLERIE BONVIS", "-90.00"),
        line(date(2026, 12, 20), "QUINCAILLERIE BONVIS", "-60.00"),
    ]
    return FakeFinance(lines, **{"budgets": {"groceries": "200"}, **changes})  # type: ignore[arg-type]


def full_year(**changes: object) -> FakeFinance:
    """Quatorze mois de deux comptes, pour regarder l'écran comme quelqu'un qui s'en sert."""
    lines = []
    for rank in range(14):
        month = (date(2025, 11, 1) + timedelta(days=31 * rank)).replace(day=1)
        lines += [
            line(month + timedelta(days=days), label, f"{base + rank * step:.2f}", *kind)
            for days, label, base, step, *kind in _HABITS
            if month + timedelta(days=days) <= TODAY
        ]
    lines += [
        line(date(2026, 12, 12), "VIR INST LEA MARTELOT REMBOURSEMENT CONCERT", "38.50"),
        line(date(2026, 12, 14), "REMBOURSEMENT MUTUELLE", "61.20", "health"),
        line(date(2026, 12, 18), "PRLVSEPA0034ZZZ5512408871236601245QXP", "-24.99"),
        line(date(2026, 12, 21), "VIREMENT LIVRET", "-150.00", "internal"),
    ]
    finance = FakeFinance(
        lines,
        **{  # type: ignore[arg-type]
            "budgets": {"groceries": "380", "outings": "120", "transport": "90"},
            "dues": [
                Due(
                    "tax",
                    "Taxe d'habitation, résidence secondaire",
                    date(2027, 1, 15),
                    Repeat.YEARLY,
                    "EUR",
                ),
                Due(
                    "school",
                    "Cantine",
                    date(2027, 2, 1),
                    Repeat.QUARTERLY,
                    "EUR",
                    Decimal("212.40"),
                ),
            ],
            "upcoming": [
                UpcomingDue(
                    "rent",
                    "LOYER AGENCE DES TILLEULS",
                    date(2027, 1, 1),
                    Decimal("690.00"),
                    "EUR",
                    True,
                    14,
                ),
                UpcomingDue(
                    "music",
                    "MELODIO ABONNEMENT",
                    date(2027, 1, 4),
                    Decimal("10.99"),
                    "EUR",
                    True,
                    5,
                ),
                UpcomingDue(
                    "tax",
                    "Taxe d'habitation, résidence secondaire",
                    date(2027, 1, 15),
                    None,
                    "EUR",
                    False,
                ),
                UpcomingDue("school", "Cantine", date(2027, 2, 1), Decimal("212.40"), "EUR", False),
            ],
            **changes,
        },
    )
    finance.until[DECEMBER] = date(2026, 12, 28)
    return finance


# Jour du mois, libellé, montant du premier mois, ce qui s'y ajoute chaque mois, catégorie.
_HABITS: tuple[tuple[int, str, float, float, str], ...] = (
    (0, "SALAIRE ATELIER BRUME", 2140, 0, "income"),
    (0, "LOYER AGENCE DES TILLEULS", -690, 0, "housing"),
    (3, "MELODIO ABONNEMENT", -10.99, 0, "subscriptions"),
    (5, "CARTE 05/12 MARCHE DES HALLES", -182.35, -2.1, "groceries"),
    (9, "CARTE 09/12 GARE DE LYON", -64.8, 1.5, "transport"),
    (11, "CARTE 11/12 LE PETIT COMPTOIR", -78.4, -3.2, "outings"),
    (13, "PHARMACIE DU PONT", -21.7, 0.6, "health"),
    (16, "CARTE 16/12 MARCHE DES HALLES", -171.9, -2.4, "groceries"),
    (17, "ASSURANCE HABITATION", -18.3, 0, "insurance"),
    (19, "CARTE 19/12 CINEMA ETOILE", -24.0, -1.0, "outings"),
    (22, "CARTE 22/12 VELOS ET CIE", -45.0, -4.5, "shopping"),
    (23, "QUINCAILLERIE BONVIS", -31.6, -1.1, "to_sort"),
    (24, "FRAIS TENUE DE COMPTE", -2.5, 0, "bank_fees"),
    (25, "RETRAIT DAB PLACE NEUVE", -40, 0, "cash"),
)

LAYOUT = Layout("signature", (ColumnRole.DAY, ColumnRole.LABEL, ColumnRole.AMOUNT))
COLUMNS = (
    Column("Date", ("03/12/2026", "04/12/2026"), ColumnRole.DAY),
    Column("Libellé", ("BOULANGERIE", "CINEMA"), ColumnRole.LABEL),
    Column("Montant", ("-3,20", "-9,00"), ColumnRole.AMOUNT),
)


def found(day: date | None, label: str, amount: str | None, *doubts: LineDoubt) -> FoundOperation:
    """Une ligne lue dans un relevé."""
    return FoundOperation(day, label, None if amount is None else Decimal(amount), doubts)


def statement(*parts: StatementPart, **changes: object) -> BankStatement:
    """Un relevé lu, avec trois colonnes comprises."""
    return BankStatement(LAYOUT, **{"columns": COLUMNS, "parts": parts, **changes})  # type: ignore[arg-type]


def part(*operations: FoundOperation, **changes: object) -> StatementPart:
    """Un compte du relevé, en euros."""
    return StatementPart(**{"name": "", "currency": "EUR", "operations": operations, **changes})  # type: ignore[arg-type]
