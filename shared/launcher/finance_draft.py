"""Ce que la personne décide pour un compte du relevé, avant de l'enregistrer. Sans affichage."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from shared.bookkeeping import PartChoice
from shared.i18n import tr
from shared.launcher.finance_controls import AccountItem, FinanceControls, StatementPartItem
from shared.launcher.finance_page import UNANSWERED
from shared.launcher.finance_words import MAYBE_BALANCE, NEW, NO_SIGN, SAVED

FIRST_ACCOUNT = "Compte courant"
NO_ACCOUNT = "Choisis le compte où ranger ces opérations."
NO_CURRENCY = "Choisis la devise de ce compte."
NO_NAME = "Donne un nom à ce compte."
# « Nouveau compte », puis « Ne pas garder ce compte », parmi les comptes où enregistrer.
NEW_ACCOUNT, LEFT_OUT = "", "-"


class PartDraft:
    """Un compte du relevé : où il va, et lesquelles de ses lignes sont gardées.

    Une ligne sûre est gardée, sauf si la personne la décoche. Une ligne à vérifier ne l'est que si
    elle la coche, ou dit dans quel sens va l'argent. Une ligne déjà enregistrée ne l'est jamais.
    """

    def __init__(self, finance: FinanceControls, rank: int, part: StatementPartItem) -> None:
        """Propose un compte seulement si le module le prouve, ou s'il n'y en a aucun.

        Un compte dont la personne n'avait pas voulu reste écarté, sauf si elle le reprend.

        Args:
            finance: Le module, qui a un relevé à vérifier.
            rank: Rang de ce compte dans le relevé.
            part: Ses lignes.
        """
        self._finance, self._rank, self.part = finance, rank, part
        self.currency = part.currency or ""
        # Vrai si la banque a donné ces lignes elle-même, sans relevé.
        self.is_from_bank = bool(part.bank_ids)
        # Comptes où ces lignes peuvent aller : ceux de la même devise, tous si elle est inconnue.
        possible = [
            account
            for account in finance.accounts
            if part.currency is None or account.currency == part.currency
        ]
        linked = [account for account in possible if account.bank_id in part.bank_ids]
        self.is_linked = bool(linked)
        if self.is_from_bank:
            # Un compte d'Iris suit un seul compte de la banque.
            possible = linked or [account for account in possible if not account.bank_id]
        self.offered: Sequence[AccountItem] = possible
        self.name = self._first_name()
        self._choices: dict[int, bool] = {}
        self._amounts: dict[int, Decimal] = {}
        keys = [account.key for account in self.offered]
        usual = keys[0] if self.is_linked else finance.usual_account(rank)
        self._proposed = usual if usual in keys else UNANSWERED if keys else NEW_ACCOUNT
        if part.was_left_out:
            self._proposed = LEFT_OUT
        self.choose_account(self._proposed)

    def _first_name(self) -> str:
        """Nom proposé pour un nouveau compte : celui du relevé, sauf pour le tout premier."""
        if self._finance.accounts or self.is_from_bank:
            return self.part.name
        statement = self._finance.statement
        if statement is None or len(statement.parts) == 1:
            return tr(FIRST_ACCOUNT)
        return self.part.name or f"{tr(FIRST_ACCOUNT)} {self.currency}".strip()

    def choose_account(self, account: str) -> None:
        """Change le compte où l'enregistrer, et compare ses lignes à celles qui y sont déjà.

        Args:
            account: Son numéro, `NEW_ACCOUNT`, `LEFT_OUT`, ou `UNANSWERED`.
        """
        self.account = account
        operations = self.part.operations
        known: Sequence[str] = [NEW] * len(operations)
        if account not in (UNANSWERED, LEFT_OUT):
            known = self._finance.compare(self._rank, account)
        self.known = known
        # Rang des lignes à vérifier, puis de celles qui sont sûres.
        self.to_check: list[int] = []
        self.sure: list[int] = []
        for index, (operation, answer) in enumerate(zip(operations, known, strict=True)):
            if answer == SAVED or account == LEFT_OUT:
                continue
            is_sure = answer == NEW and operation.is_complete and not operation.doubts
            (self.sure if is_sure else self.to_check).append(index)
        self._sure = frozenset(self.sure)
        self.saved = sum(answer == SAVED for answer in known)

    def compare_again(self) -> bool:
        """Compare à nouveau ses lignes au livre, qui a pu changer entre-temps.

        Une banque connectée a peut-être apporté les mêmes : elles seraient comptées deux fois.

        Returns:
            Vrai si l'une d'elles n'a plus la même réponse. Celle-là se vérifie à nouveau.
        """
        before = self.known
        self.choose_account(self.account)
        changed = [
            index
            for index, (old, new) in enumerate(zip(before, self.known, strict=True))
            if old != new
        ]
        for index in changed:
            self._choices.pop(index, None)
        return bool(changed)

    def answer_like(self, before: PartDraft) -> None:
        """Reprend les réponses données avant une nouvelle lecture du même relevé.

        Ses lignes ont peut-être changé d'ordre ou de montant : celles-là se vérifient à nouveau.

        Args:
            before: Le même compte, à la lecture d'avant.
        """
        same = (before.part.name, before.part.currency) == (self.part.name, self.part.currency)
        if same:
            self.name, self.currency = before.name, before.currency
            if before.account != before._proposed:
                self.choose_account(before.account)

    # ─── Une ligne ────────────────────────────────────────────────────────────

    def amount(self, index: int) -> Decimal | None:
        """Montant d'une ligne, dans le sens dit par la personne. `None` s'il est illisible.

        Args:
            index: Son rang.
        """
        return self._amounts.get(index, self.part.operations[index].amount)

    def has_no_side(self, index: int) -> bool:
        """Vrai si le relevé ne dit pas si l'argent de cette ligne entre ou sort."""
        operation = self.part.operations[index]
        return NO_SIGN in operation.doubts and operation.amount is not None

    def asks_side(self, index: int) -> bool:
        """Vrai si, en plus, la personne ne l'a pas encore dit."""
        return self.has_no_side(index) and index not in self._amounts

    def is_counted(self, index: int) -> bool:
        """Vrai si les totaux comptent cette ligne.

        Le solde du compte les fausserait : il attend que la personne le dise une opération.
        """
        may_be_balance = MAYBE_BALANCE in self.part.operations[index].doubts
        return not may_be_balance or self.is_kept(index)

    def choose_side(self, index: int, *, comes_in: bool) -> None:
        """Dit si l'argent entre ou sort. La ligne est alors gardée, si elle peut l'être.

        Args:
            index: Son rang.
            comes_in: Vrai s'il entre.
        """
        amount = self.part.operations[index].amount
        if amount is not None:
            size = amount.copy_abs()
            self._amounts[index] = size if comes_in else size.copy_negate()
            self._choices[index] = True

    def can_keep(self, index: int) -> bool:
        """Faux s'il manque son jour, son montant ou son sens."""
        return self.part.operations[index].is_complete and not self.asks_side(index)

    def is_kept(self, index: int) -> bool:
        """Vrai si cette ligne, pas encore enregistrée, le sera."""
        return self.can_keep(index) and self._choices.get(index, index in self._sure)

    def keep(self, index: int, is_kept: bool) -> None:
        """Coche ou décoche une ligne."""
        self._choices[index] = is_kept

    # ─── Le résultat ──────────────────────────────────────────────────────────

    def kept(self) -> dict[int, Decimal]:
        """Rang et montant des lignes gardées, dans l'ordre du relevé."""
        kept = {}
        for index in sorted((*self.sure, *self.to_check)):
            amount = self.amount(index)
            if amount is not None and self.is_kept(index):
                kept[index] = amount
        return kept

    def unanswered(self) -> str:
        """Ce qui manque encore pour enregistrer, vide s'il ne manque rien."""
        if self.account == UNANSWERED:
            return tr(NO_ACCOUNT)
        if self.account == NEW_ACCOUNT and not self.currency:
            return tr(NO_CURRENCY)
        if self.account == NEW_ACCOUNT and not self.name.strip():
            return tr(NO_NAME)
        return ""

    def choice(self) -> PartChoice:
        """Ce qui est demandé au module."""
        if self.account == LEFT_OUT:
            # Sans nom ni ligne, le module ne crée rien.
            return PartChoice(NEW_ACCOUNT, "", self.currency, {})
        account = self._chosen()
        if account is None:
            return PartChoice(NEW_ACCOUNT, self.name.strip(), self.currency, self.kept())
        return PartChoice(account.key, account.name, account.currency, self.kept())

    @property
    def shown_currency(self) -> str:
        """Devise de ses montants, vide tant que rien ne la dit."""
        account = self._chosen()
        return account.currency if account else self.currency

    def _chosen(self) -> AccountItem | None:
        return next((account for account in self.offered if account.key == self.account), None)
