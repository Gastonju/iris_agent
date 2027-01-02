"""Module Finance Tracker : où part l'argent de tous les jours.

La personne donne les relevés de sa banque : rien n'en est envoyé. Si elle a sa propre clé, elle
peut aussi laisser sa banque répondre elle-même (voir `bank_connection.py`). Tout est gardé sur son
PC, chiffré, et aucun montant ne s'écrit dans un journal ni dans une erreur.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import TypeVar, cast

from PySide6.QtCore import QObject, QTimer, Signal

from modules.finance_tracker.adapters.bank_key import BankKey
from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.bank_connection import BankAccess, BankConnection
from modules.finance_tracker.entities.bank_statement import BankStatement, ColumnRole, Layout
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Correction, Due, Ledger, Repeat
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.entities.report import (
    MonthReport,
    MonthTotal,
    SilentAccount,
    UpcomingDue,
)
from modules.finance_tracker.use_cases import edit_ledger, save_statement
from modules.finance_tracker.use_cases.classify import classify, list_guessed, list_unsorted
from modules.finance_tracker.use_cases.column_contents import MONEY
from modules.finance_tracker.use_cases.find_dues import find_silent_accounts, find_upcoming
from modules.finance_tracker.use_cases.follow_bank import add_answer
from modules.finance_tracker.use_cases.guess_shops import (
    ShopGuide,
    guess_shops,
    left_to_accept,
    propose,
)
from modules.finance_tracker.use_cases.name_merchant import merchant_of, read_label
from modules.finance_tracker.use_cases.read_statement import read_statement
from modules.finance_tracker.use_cases.report_months import list_months, report_month, total_months
from modules.finance_tracker.use_cases.statement_cells import comparable
from shared.app_settings import SettingsStore
from shared.bookkeeping import BankLine, PartChoice, UnsortedMerchant
from shared.module_status import ModuleStatus
from shared.security.sealed_file import LockedFile
from shared.table_cells import Cell
from shared.table_file import open_table
from shared.table_problem import FileProblem, TableFileError

logger = logging.getLogger(__name__)

_ENABLED_SETTING = "finance_tracker_enabled"
_CURRENCY_SETTING = "finance_tracker_currency"
# Un antivirus ou une copie en ligne tient parfois le fichier quelques secondes.
_RETRY_MS = 60_000

Run = Callable[[Callable[[], None]], None]
_T = TypeVar("_T")


class FinanceState(StrEnum):
    """Où en est le module."""

    READING = "reading"
    # Le fichier existe, mais la clé manque : rien n'est montré, rien n'est effacé.
    LOCKED = "locked"
    EMPTY = "empty"
    READY = "ready"


@dataclass(frozen=True)
class _Reading:
    """Un relevé en cours de vérification, et ce que la personne en a déjà dit."""

    rows: Sequence[Sequence[Cell]] = field(repr=False)
    # Pages d'un PDF qui sont des images.
    unread_pages: tuple[int, ...] = ()
    roles: tuple[ColumnRole, ...] | None = None
    month_first: bool | None = None
    is_card: bool | None = None


class _Book:
    """Un livre, et ce qui s'en calcule une seule fois. Un changement en donne un autre."""

    def __init__(self, ledger: Ledger, guide: ShopGuide | None = None) -> None:
        self.ledger, self._guide = ledger, guide
        self._known: dict[tuple[object, ...], object] = {}

    @cached_property
    def currencies(self) -> tuple[str, ...]:
        of_account = {account.key: account.currency for account in self.ledger.accounts}
        used = Counter(of_account[line.account] for line in self.ledger.operations)
        ordered = (currency for currency, _ in used.most_common())
        # Sans aucun compte, un impôt entré à la main a quand même la sienne.
        others = (due.currency for due in self.ledger.dues) if not of_account else ()
        return tuple(dict.fromkeys((*ordered, *of_account.values(), *others)))

    @cached_property
    def categories(self) -> dict[str, Category]:
        known = {key: idea for key, idea in self._ideas.items() if key not in self.proposed}
        return self.certain | self._guesses | known

    @cached_property
    def guessed(self) -> dict[str, Category]:
        return left_to_accept(self.ledger, self._guesses)

    @cached_property
    def proposed(self) -> dict[str, Category]:
        """Pas comptées : elles attendent un oui."""
        return left_to_accept(self.ledger, self._ideas)

    @cached_property
    def certain(self) -> dict[str, Category]:
        """Sans ce qui est deviné."""
        return classify(self.ledger)

    @cached_property
    def _guesses(self) -> dict[str, Category]:
        return guess_shops(self.ledger, self.certain, self._guide) if self._guide else {}

    @cached_property
    def _ideas(self) -> dict[str, Category]:
        return propose(self.ledger, self.certain | self._guesses, self._guide)

    @cached_property
    def merchants(self) -> dict[str, str]:
        return {line.key: merchant_of(line.label) for line in self.ledger.operations}

    @cached_property
    def words(self) -> dict[str, str]:
        return {line.key: comparable(line.label) for line in self.ledger.operations}

    @cached_property
    def learned(self) -> frozenset[Correction]:
        return frozenset(self.ledger.corrections)

    def once(self, compute: Callable[[], _T], *basis: object) -> _T:
        """Garde un résultat tant que ce livre est montré.

        Args:
            compute: Le calcule.
            basis: Ce dont il dépend, en plus du livre.
        """
        if basis not in self._known:
            self._known[basis] = compute()
        return cast(_T, self._known[basis])


class FinanceTracker(QObject):
    """Tout ce que le module montre et change, pour la fenêtre d'Iris. Sur le fil Qt seulement."""

    changed = Signal()
    # Émis par un autre fil : le livre et la clé de la banque, le guide, puis le relevé lu.
    _opened = Signal(object, object)
    _guide_read = Signal(object)
    _was_read = Signal(object, object)

    def __init__(
        self,
        settings: SettingsStore,
        file: LedgerFile | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
        access: BankAccess | None = None,
        load_guide: Callable[[], ShopGuide | None] = lambda: None,
    ) -> None:
        """Prépare le module, éteint (voir `start`).

        Args:
            settings: Réglages de l'utilisateur.
            file: Où sont gardés les comptes.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
            access: Clé, réseau et accord de la connexion directe.
            load_guide: Lit le guide des commerces. Sans lui, Iris ne devine rien.
        """
        super().__init__()
        self._settings, self._today = settings, today
        self._file, self._run = file or LedgerFile(), run or _in_thread
        self._access = access or BankAccess()
        self._load_guide = load_guide
        self._guide: ShopGuide | None = None
        self._is_guide_asked = False
        self._bank = BankConnection(self._access, self, self._run)
        self._bank.changed.connect(self._on_bank_changed)
        self._is_on = self._is_opening = self._is_locked = False
        self._book: _Book | None = None
        self._reading: _Reading | None = None
        # Change à chaque lecture : une réponse arrivée après « Annuler » est jetée. Levé, il arrête
        # aussi le lecteur de PDF.
        self._ticket = threading.Event()
        self._undo: tuple[Ledger, frozenset[str]] | None = None
        self.statement: BankStatement | None = None
        self.file_problem: FileProblem | None = None
        self.is_reading_file = False
        self._opened.connect(self._on_opened)
        self._guide_read.connect(self._on_guide_read)
        self._was_read.connect(self._on_read)
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._open)

    # ─── Allumer, éteindre ────────────────────────────────────────────────────

    def start(self) -> None:
        """Ouvre les comptes de la personne ; module éteint, le temps de fermer ses banques."""
        if not self._is_on:
            # Resté ouvert si une banque se ferme : il se relit, et la connexion repart en entier.
            self._book = None
        self._is_on = self._settings.get(_ENABLED_SETTING) is not False
        self.open_ledger()

    def stop(self) -> None:
        """Oublie tout ce qui a été lu : rien ne reste en mémoire."""
        self._is_on = self._is_locked = self._is_guide_asked = False
        self._undo = self._guide = None
        self._drop_file()
        read_label.cache_clear()
        self._bank.stop()
        self._forget_book()

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient."""
        self._settings.set(_ENABLED_SETTING, enabled)
        if enabled:
            self.start()
        else:
            self.stop()
        self.changed.emit()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        if not self._is_on:
            return ModuleStatus.PAUSED
        if self._is_locked:
            return ModuleStatus.UNAVAILABLE
        return ModuleStatus.STARTING if self._book is None else ModuleStatus.RUNNING

    def _open(self) -> None:
        # Module éteint, le livre s'ouvre le temps de fermer des banques, s'il a pu y en avoir.
        if not self._is_opening and (self._is_on or self._bank.was_answered):
            self._is_opening = True
            self._run(self._load)

    def _load(self) -> None:
        found: Ledger | None = None
        key: BankKey | None = None
        try:
            key = self._access.load_key()
            found = self._file.load()
        except LockedFile:
            pass
        finally:
            self._opened.emit(found, key)

    def _on_opened(self, found: Ledger | None, key: BankKey | None) -> None:
        self._is_opening = False
        before = (self.status, self.state, self.connection)
        self._bank.key = key or self._bank.key
        if self._book is not None:
            # La personne est repartie de zéro entre-temps : ce livre-là compte, pas l'ancien.
            is_silent = self._bank.key is None and self._bank.is_allowed
        else:
            is_silent = found is None
            self._book = _Book(found, self._guide) if found is not None else None
        if is_silent:
            self._retry.start(_RETRY_MS)
        self._is_locked = self._is_on and self._book is None
        if self._book is None:
            self._bank.note_locked()
        elif self._is_on:
            self._bank.start()
        else:
            self._bank.close_left()
        self._forget_book()
        if (self.status, self.state, self.connection) != before:
            self.changed.emit()
        self._ask_guide()

    def _ask_guide(self) -> None:
        """Lit le guide des commerces, une fois, dès qu'il y a quelque chose à deviner."""
        if self._is_on and not self._is_guide_asked and self.ledger.operations:
            self._is_guide_asked = True
            self._run(self._read_guide)

    def _read_guide(self) -> None:
        guide: ShopGuide | None = None
        try:
            guide = self._load_guide()
        finally:
            self._guide_read.emit(guide)

    def _on_guide_read(self, guide: ShopGuide | None) -> None:
        # Le module s'est peut-être éteint entre-temps.
        if self._is_on and self._book is not None and guide is not None:
            self._guide, self._book = guide, _Book(self._book.ledger, guide)
            self.changed.emit()

    def _forget_book(self) -> None:
        """Module éteint, ne garde le livre que tant qu'une banque se ferme."""
        if not self._is_on and not self._bank.is_closing:
            self._book = None

    def _on_bank_changed(self) -> None:
        self._forget_book()
        self.changed.emit()

    # ─── Ce qu'il sait ────────────────────────────────────────────────────────

    @property
    def state(self) -> FinanceState:
        """Ce que l'écran peut montrer."""
        if self._is_locked:
            return FinanceState.LOCKED
        if self._book is None:
            return FinanceState.READING
        ledger = self._book.ledger
        # Un impôt entré à la main se montre même sans aucun compte.
        return FinanceState.READY if ledger.accounts or ledger.dues else FinanceState.EMPTY

    @property
    def today(self) -> date:
        """Date du jour."""
        return self._today()

    @property
    def currencies(self) -> tuple[str, ...]:
        """Devises des comptes, la plus utilisée en premier."""
        return self._shown.currencies

    @property
    def chosen_currency(self) -> str:
        """Celle qui est montrée, vide sans compte ni échéance."""
        known, chosen = self.currencies, self._settings.get(_CURRENCY_SETTING)
        if isinstance(chosen, str) and chosen in known:
            return chosen
        return known[0] if known else ""

    def choose_currency(self, currency: str) -> None:
        """Montre une autre devise."""
        if currency in self.currencies:
            self._settings.set(_CURRENCY_SETTING, currency)
            self.changed.emit()

    @property
    def accounts(self) -> tuple[Account, ...]:
        """Tous les comptes."""
        return self.ledger.accounts

    @property
    def balance(self) -> Decimal | None:
        """Somme des soldes connus dans la devise montrée, `None` si aucun ne l'est."""
        currency = self.chosen_currency
        balances = [each.balance for each in self.accounts if each.currency == currency]
        known = [balance for balance in balances if balance is not None]
        return sum(known, Decimal(0)) if known else None

    @property
    def months(self) -> tuple[date, ...]:
        """Premier jour de chaque mois, du premier au dernier qui a une opération, sans trou."""
        currency, book, today = self.chosen_currency, self._shown, self._today()
        return book.once(
            lambda: list_months(book.ledger, currency, today), "months", currency, today
        )

    def report(self, month: date, currency: str = "") -> MonthReport:
        """Un mois, dans une devise.

        Args:
            month: Son premier jour.
            currency: Celle qui est montrée par défaut.
        """
        currency, book, today = currency or self.chosen_currency, self._shown, self._today()
        return book.once(
            lambda: report_month(book.ledger, book.categories, month, currency, today),
            *("report", month, currency, today),
        )

    def history(self, until: date) -> tuple[MonthTotal, ...]:
        """Les douze mois jusqu'à celui-ci, sans ceux d'avant la première opération.

        Args:
            until: Premier jour du dernier mois.
        """
        currency, book, today = self.chosen_currency, self._shown, self._today()
        return book.once(
            lambda: total_months(book.ledger, book.categories, currency, until, today),
            *("history", until, currency, today),
        )

    def operations(
        self, *, month: date | None = None, category: str = "", account: str = "", text: str = ""
    ) -> tuple[BankLine, ...]:
        """Opérations dans la devise montrée, de la plus récente à la plus ancienne.

        Args:
            month: Premier jour du mois, tous par défaut.
            category: Une seule catégorie, toutes par défaut.
            account: Numéro d'un seul compte, tous par défaut.
            text: Morceau du libellé, sans tenir compte des accents ni des majuscules.
        """
        book, currency, words = self._shown, self.chosen_currency, comparable(text)
        shown = {
            known.key: known
            for known in book.ledger.accounts
            if known.currency == currency and account in ("", known.key)
        }
        lines = [
            line
            for line in book.ledger.operations
            if line.account in shown
            and (month is None or line.day.replace(day=1) == month)
            and (not category or book.categories[line.key] == category)
            and (not words or words in book.words[line.key])
        ]
        # Dans une même journée, la dernière ajoutée d'abord.
        lines = sorted(reversed(lines), key=lambda line: line.day, reverse=True)
        found = []
        for line in lines:
            kind = book.categories[line.key]
            is_learned = Correction(book.merchants[line.key], kind) in book.learned
            found.append(
                BankLine(
                    key=line.key,
                    day=line.day,
                    label=line.label,
                    amount=line.amount,
                    currency=currency,
                    account=shown[line.account].name,
                    category=kind,
                    is_chosen=line.choice is not None or is_learned,
                    is_guessed=line.key in book.guessed,
                    idea=book.proposed.get(line.key, ""),
                )
            )
        return tuple(found)

    @property
    def unsorted(self) -> tuple[UnsortedMerchant, ...]:
        """Marchands à classer, ceux qui pèsent le plus en premier."""
        currency, book = self.chosen_currency, self._shown
        return book.once(
            lambda: list_unsorted(book.ledger, book.categories | book.proposed, currency),
            "unsorted",
            currency,
        )

    @property
    def guessed(self) -> tuple[UnsortedMerchant, ...]:
        """Marchands dont Iris a deviné la catégorie, ceux qui pèsent le plus en premier."""
        currency, book = self.chosen_currency, self._shown
        return book.once(
            lambda: list_guessed(book.ledger, book.guessed, currency), "guessed", currency
        )

    @property
    def proposed(self) -> tuple[UnsortedMerchant, ...]:
        """Marchands à classer dont Iris propose la catégorie, sans l'avoir comptée."""
        currency, book = self.chosen_currency, self._shown
        return book.once(
            lambda: list_guessed(book.ledger, book.proposed, currency), "proposed", currency
        )

    @property
    def unsorted_count(self) -> int:
        """Nombre d'opérations à classer, dans toutes les devises."""
        return list(self._shown.categories.values()).count(Category.TO_SORT)

    def count_alike(self, key: str, category: str) -> int:
        """Nombre d'opérations qui prendraient cette catégorie si elle valait pour le marchand.

        0 si ce choix n'apprend rien : il ne vaudra que pour elle.

        Args:
            key: Numéro de l'opération choisie.
            category: Catégorie choisie.
        """
        return len(edit_ledger.list_alike(self.ledger, key, Category(category)))

    # ─── Ce qu'on y change : faux si le PC a refusé, et rien n'a changé ───────

    def choose_category(self, key: str, category: str, *, for_all: bool) -> bool:
        """Classe une opération.

        Args:
            key: Son numéro.
            category: Catégorie choisie.
            for_all: Vrai pour toutes celles du même marchand, passées et à venir.
        """
        return self._change(
            lambda ledger: edit_ledger.choose_category(
                ledger, key, Category(category), for_all=for_all
            )
        )

    def accept_guesses(self) -> bool:
        """Retient d'un coup tout ce qu'Iris a deviné dans la devise montrée."""
        return self._accept(self._shown.guessed)

    def accept_proposals(self) -> bool:
        """Retient d'un coup tout ce qu'Iris propose dans la devise montrée."""
        return self._accept(self._shown.proposed)

    def _accept(self, found: Mapping[str, Category]) -> bool:
        currency = self.chosen_currency
        shown = {account.key for account in self.accounts if account.currency == currency}
        guesses = {
            line.key: found[line.key]
            for line in self.ledger.operations
            if line.key in found and line.account in shown
        }
        return self._change(lambda ledger: edit_ledger.accept_guesses(ledger, guesses))

    def remove_operation(self, key: str) -> bool:
        """Efface une opération."""
        return self._change(lambda ledger: edit_ledger.remove_operation(ledger, key))

    def set_budget(self, category: str, amount: Decimal | None) -> bool:
        """Change le budget mensuel d'une catégorie, dans la devise montrée.

        Args:
            category: Laquelle.
            amount: Montant positif, `None` pour ne plus en avoir.
        """
        currency = self.chosen_currency
        return self._change(
            lambda ledger: edit_ledger.set_budget(ledger, Category(category), currency, amount)
        )

    def rename_account(self, key: str, name: str) -> bool:
        """Change le nom d'un compte."""
        return self._change(lambda ledger: edit_ledger.rename_account(ledger, key, name))

    def remove_account(self, key: str) -> bool:
        """Efface un compte et toutes ses opérations."""
        return self._change(lambda ledger: edit_ledger.remove_account(ledger, key))

    def start_over(self) -> bool:
        """Repart de zéro quand le coffre est fermé. L'ancien fichier est mis de côté, gardé."""
        if not self._is_locked:
            return False
        try:
            self._file.set_aside(datetime.now())
        except LockedFile:
            return False
        self._start_empty()
        # La clé de la banque n'a peut-être pas été lue : le coffre ne répondait pas.
        self._open()
        return True

    def erase_all(self) -> bool:
        """Efface pour de bon les comptes, les opérations, le budget et les échéances.

        Les banques connectées se ferment juste après.
        """
        if self._book is None:
            return False
        before = self.ledger
        try:
            self._file.erase()
        except LockedFile:
            return False
        self._settings.set(_CURRENCY_SETTING, None)
        read_label.cache_clear()
        self._start_empty()
        self._bank.close_all(before)
        return True

    # ─── Les échéances ────────────────────────────────────────────────────────

    @property
    def upcoming(self) -> tuple[UpcomingDue, ...]:
        """Paiements attendus dans les 60 jours, du plus proche au plus lointain."""
        book, today = self._shown, self._today()
        return book.once(lambda: find_upcoming(book.ledger, book.certain, today), "upcoming", today)

    @property
    def silent_accounts(self) -> tuple[SilentAccount, ...]:
        """Comptes sans nouvelles, dont Iris n'annonce plus les prélèvements."""
        book, today = self._shown, self._today()
        return book.once(
            lambda: find_silent_accounts(book.ledger, book.certain, today), "silent", today
        )

    @property
    def dues(self) -> tuple[Due, ...]:
        """Échéances entrées par la personne."""
        return self.ledger.dues

    def save_due(
        self,
        name: str,
        day: date,
        repeat: str,
        amount: Decimal | None,
        currency: str,
        replacing: str = "",
    ) -> bool:
        """Ajoute une échéance, ou en remplace une.

        Args:
            name: Son nom.
            day: Première date.
            repeat: Quand elle revient.
            amount: Montant positif, `None` s'il n'est pas connu.
            currency: Sa devise.
            replacing: Numéro de celle à remplacer, vide pour en ajouter une.
        """
        key = replacing or uuid.uuid4().hex
        return self._change(
            lambda ledger: edit_ledger.save_due(
                ledger, Due(key, name, day, Repeat(repeat), currency, amount), replacing
            )
        )

    def remove_due(self, key: str) -> bool:
        """Retire une échéance entrée à la main."""
        return self._change(lambda ledger: edit_ledger.remove_due(ledger, key))

    def hide_due(self, key: str) -> bool:
        """N'annonce plus un prélèvement repéré par Iris."""
        return self._change(lambda ledger: edit_ledger.hide_due(ledger, key))

    @property
    def hidden_dues(self) -> tuple[str, ...]:
        """Prélèvements que la personne a cachés, ou marchands qu'elle a cachés en entier."""
        return self.ledger.hidden_dues

    def show_due(self, key: str) -> bool:
        """Annonce à nouveau un prélèvement (voir `hidden_dues`)."""
        return self._change(lambda ledger: edit_ledger.show_due(ledger, key))

    # ─── Le relevé ────────────────────────────────────────────────────────────

    def read_file(self, path: Path) -> None:
        """Lit un relevé, sans rien enregistrer (voir `statement`).

        Args:
            path: Fichier choisi par la personne.
        """
        if self._book is None:
            return
        self._drop_file()
        today = self._today()
        self._read(lambda cancelled: _open_statement(path, today, cancelled))

    def choose_columns(self, roles: Sequence[str]) -> None:
        """Relit le même relevé avec le rôle de chaque colonne choisi par la personne."""
        if self._reading is None or self.statement is None:
            return
        chosen = tuple(ColumnRole(role) for role in roles)
        asked = replace(self._reading, roles=chosen)
        if _sums_of(chosen) != _sums_of(self.statement.layout.roles):
            # Ce qu'elle a dit des montants positifs parlait d'une autre colonne.
            asked = replace(asked, is_card=None)
        self._read(lambda _: asked)

    def choose_day_order(self, month_first: bool) -> None:
        """Relit le même relevé, une fois l'ordre du jour et du mois connu."""
        if self._reading is None:
            return
        asked = replace(self._reading, month_first=month_first)
        self._read(lambda _: asked)

    def choose_if_card(self, is_card: bool) -> None:
        """Relit le même relevé, une fois dit si ses montants positifs sont des achats."""
        if self._reading is None:
            return
        asked = replace(self._reading, is_card=is_card)
        self._read(lambda _: asked)

    def usual_account(self, part: int) -> str:
        """Compte où ce relevé va sans doute, vide si rien ne le prouve : la personne choisit alors.

        Args:
            part: Rang de ce compte dans le relevé.
        """
        if self.statement is None:
            return ""
        book, found = self._shown, self.statement.parts[part]
        return book.once(
            lambda: save_statement.find_account(book.ledger, found), "usual", part, self._ticket
        )

    def compare(self, part: int, account: str) -> tuple[str, ...]:
        """Ce que ce compte sait déjà de chaque ligne.

        Args:
            part: Rang de ce compte dans le relevé.
            account: Numéro du compte où l'enregistrer, vide pour un nouveau.

        Returns:
            Pour chacune : « new », « saved » (déjà enregistrée), « maybe », « changed » ou
            « left_out » (à vérifier), « refused » (déjà écartée par la personne), « gone »
            (enregistrée, mais la banque ne la donne plus : effacée si elle n'est pas gardée).
        """
        if self.statement is None:
            return ()
        book, found = self._shown, self.statement.parts[part]
        matches = book.once(
            lambda: save_statement.compare(book.ledger, found, account),
            *("compare", part, account, self._ticket),
        )
        return tuple(match.known for match in matches)

    def save_statement(self, choices: Sequence[PartChoice]) -> bool:
        """Enregistre les lignes gardées, puis oublie le relevé.

        Args:
            choices: Une par compte du relevé, dans le même ordre.
        """
        statement, before = self.statement, self.ledger
        if statement is None or self._book is None:
            return False
        add = add_answer if statement.session else save_statement.add_statement
        try:
            after = add(before, statement, choices)
            self._file.save(after)
        except (ValueError, LockedFile):
            return False
        old, new = (
            frozenset(line.key for line in (*ledger.operations, *ledger.refused))
            for ledger in (before, after)
        )
        # Une banque redonnerait aussitôt ce qui serait annulé.
        self._undo = None if statement.session else (before, new - old)
        self._drop_file()
        self._show(after)
        self._bank.forget_waiting(statement.session)
        return True

    def forget_file(self) -> None:
        """Oublie le relevé lu, sans rien enregistrer."""
        self._drop_file()
        self.changed.emit()

    @property
    def last_saved(self) -> int:
        """Opérations ajoutées par le dernier relevé, tant que ça peut s'annuler. 0 sinon."""
        added = self._undo[1] if self._undo else frozenset()
        return sum(line.key in added for line in self.ledger.operations) if added else 0

    def undo_statement(self) -> bool:
        """Retire tout ce que le dernier relevé a ajouté."""
        if self._undo is None:
            return False
        undo, self._undo = self._undo, None
        if self._change(lambda ledger: save_statement.remove_added(ledger, *undo)):
            return True
        self._undo = undo
        return False

    # ─── La connexion directe ─────────────────────────────────────────────────

    @property
    def connection(self) -> BankConnection | None:
        """Les banques connectées. `None` sans clé sur ce PC : rien ne s'en voit alors."""
        return self._bank if self._bank.key is not None else None

    @property
    def agreement(self) -> BankConnection | None:
        """La même, pour l'accord seulement : tant qu'il est donné, il peut se retirer.

        Même si la clé n'a pas été lue. Une fois retiré, tant qu'il y a quelque chose à en dire.
        """
        bank = self._bank
        is_left = bank.is_leaving or bank.problem or bank.may_be_open
        return bank if bank.key is not None or bank.is_allowed or is_left else None

    @property
    def ledger(self) -> Ledger:
        """Tout ce que la personne a donné. Vide tant que le fichier n'est pas ouvert."""
        return self._shown.ledger

    @property
    def is_reviewing(self) -> bool:
        """Vrai si un relevé est en train d'être lu ou vérifié."""
        return self.is_reading_file or self.statement is not None

    def open_ledger(self) -> bool:
        """Ouvre le livre s'il est fermé, même module éteint : pour fermer des banques.

        Returns:
            Vrai s'il est déjà ouvert.
        """
        if self._book is None:
            self._open()
        return self._book is not None

    def change_ledger(self, edit: Callable[[Ledger], Ledger]) -> bool:
        """Change le livre et l'enregistre.

        Args:
            edit: Rend le nouveau livre, ou lève `ValueError`.

        Returns:
            Faux si c'est impossible ou si le PC a refusé : rien n'a changé.
        """
        undo = self._undo

        def edit_accounts(before: Ledger) -> Ledger:
            after = edit(before)
            if _given(before) != _given(after):
                # Annuler le dernier relevé effacerait aussi ce que la banque vient de donner.
                self._undo = None
            return after

        if self._change(edit_accounts):
            return True
        self._undo = undo
        return False

    def review(self, statement: BankStatement) -> None:
        """Montre des opérations à vérifier, comme celles d'un relevé.

        Args:
            statement: Ce que la banque a donné.
        """
        self._drop_file()
        self.statement = statement
        self.changed.emit()

    # ─── Coulisses ────────────────────────────────────────────────────────────

    @property
    def _shown(self) -> _Book:
        """Le livre ouvert, vide tant qu'il ne l'est pas."""
        return self._book or _Book(Ledger())

    def _show(self, ledger: Ledger) -> None:
        self._book = _Book(ledger, self._guide)
        session = self.statement.session if self.statement else ""
        if session and all(link.session != session for link in ledger.links):
            # Sa banque est déconnectée : ce qu'elle a donné ne peut plus se ranger.
            self._drop_file()
        self.changed.emit()
        self._ask_guide()

    def _drop_file(self) -> None:
        self._ticket.set()
        self._ticket = threading.Event()
        self._reading = self.statement = self.file_problem = None
        self.is_reading_file = False

    def _start_empty(self) -> None:
        self._is_locked, self._undo = False, None
        self._retry.stop()
        self._drop_file()
        self._show(Ledger())

    def _change(self, edit: Callable[[Ledger], Ledger]) -> bool:
        if self._book is None:
            return False
        try:
            ledger = edit(self._book.ledger)
            self._file.save(ledger)
        except (ValueError, LockedFile):
            return False
        self._show(ledger)
        return True

    def _read(self, prepare: Callable[[threading.Event], _Reading]) -> None:
        self._ticket = ticket = threading.Event()
        self.is_reading_file, self.file_problem = True, None
        layouts, today = self.ledger.layouts, self._today()
        self._run(lambda: self._read_apart(ticket, prepare, layouts, today))
        self.changed.emit()

    def _read_apart(
        self,
        ticket: threading.Event,
        prepare: Callable[[threading.Event], _Reading],
        layouts: Sequence[Layout],
        today: date,
    ) -> None:
        found: tuple[_Reading, BankStatement] | FileProblem = FileProblem.UNREADABLE
        try:
            asked = prepare(ticket)
            read = read_statement(
                asked.rows,
                today,
                layouts,
                asked.roles,
                asked.month_first,
                asked.is_card,
                asked.unread_pages,
            )
            found = (asked, read) if read.columns else FileProblem.NOTHING_FOUND
        except TableFileError as error:
            found = error.problem
        except Exception as error:
            # Le nom de l'erreur seulement : son texte recopie parfois ce qui était dans le relevé.
            logger.warning("Relevé impossible à lire : %s", type(error).__name__)
        finally:
            self._was_read.emit(ticket, found)

    def _on_read(self, ticket: object, found: tuple[_Reading, BankStatement] | FileProblem) -> None:
        if ticket is not self._ticket:
            return
        self.is_reading_file = False
        if isinstance(found, FileProblem):
            self.file_problem = found
        else:
            self._reading, self.statement = found
            # Ce qui a été comparé pendant la lecture parlait de la précédente.
            self._ticket = threading.Event()
        self.changed.emit()


def _sums_of(roles: Sequence[ColumnRole]) -> list[ColumnRole | None]:
    """Les colonnes qui disent combien, et dans quel sens."""
    return [role if role in (*MONEY, ColumnRole.SIDE) else None for role in roles]


def _open_statement(path: Path, today: date, cancelled: threading.Event) -> _Reading:
    table = open_table(path, today, cancelled)
    return _Reading(table.rows, table.unread_pages)


def _given(ledger: Ledger) -> tuple[object, ...]:
    """Ce qu'une banque a changé, sauf les jours où elle n'avait rien : elle les redonnera."""
    accounts = [replace(account, known=(), bank_day=None) for account in ledger.accounts]
    return ledger.operations, accounts


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la fin de la lecture.
    threading.Thread(target=work, name="iris-finances", daemon=True).start()
