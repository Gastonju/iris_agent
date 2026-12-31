"""Ce que la personne décide d'un relevé, avant de l'enregistrer. Sans affichage."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from shared.bookkeeping import PartChoice
from shared.clean_text import one_line
from shared.i18n import tr
from shared.launcher.finance_controls import (
    AccountItem,
    BankStatementItem,
    FinanceControls,
    StatementPartItem,
)
from shared.launcher.finance_page import LONGEST_NAME, UNANSWERED
from shared.launcher.finance_words import (
    CURRENCIES,
    GONE,
    MAYBE_BALANCE,
    NEW,
    NO_SIGN,
    ONLY_WORDS,
    REFUSED,
    RIGHT,
    SAVED,
)

FIRST_ACCOUNT = "Compte courant"
NO_ACCOUNT = "Choisis le compte où ranger ces opérations."
NO_CURRENCY = "Choisis la devise de ce compte."
NO_NAME = "Donne un nom à ce compte."
# « Nouveau compte », puis « Ne pas garder ce compte », parmi les comptes où enregistrer.
NEW_ACCOUNT, LEFT_OUT = "", "-"
# Au-delà, la fenêtre se fige, et ce sont sans doute les comptes des autres.
MOST_ACCOUNTS = 12
# Une même cause touche souvent tout le relevé : la personne répond une fois pour toutes ces lignes.
# Un solde, une copie ou un jour à venir se regardent un par un.
_KEPT_TOGETHER = frozenset({"fees", "status", "too_wide", "two_readings", NO_SIGN, ONLY_WORDS})


class StatementDraft:
    """Ses réponses sur le relevé à vérifier. Elles durent autant que lui.

    La page qui les montre est refaite à chaque changement de thème, de langue ou d'écran : c'est la
    fenêtre qui garde cet objet.

    Attributes:
        statement: Le relevé, `None` s'il n'y en a pas.
        parts: Ses réponses, une par compte montré.
        not_shown: Combien de comptes du relevé ne sont pas montrés : ils ne seront pas gardés.
        roles: Rôle de chaque colonne, choisi ou proposé.
        shows_columns: Vrai si les colonnes sont montrées.
    """

    def __init__(self, finance: FinanceControls) -> None:
        """Suit le module.

        Args:
            finance: Le module.
        """
        self._finance = finance
        self.statement: BankStatementItem | None = None
        self.parts: list[PartDraft] = []
        self.not_shown = 0
        self.roles: list[str] = []
        self.shows_columns = False
        self._follow()
        finance.changed.connect(self._follow)

    def _follow(self) -> None:
        """Garde les réponses tant que c'est le même relevé, et les compare au livre d'aujourd'hui.

        Le relire donne un nouvel objet à la place du précédent. En ouvrir un autre, l'enregistrer
        ou l'oublier passe toujours par `None`.
        """
        statement, before = self._finance.statement, self.parts
        if statement is self.statement:
            for part in before:
                part.choose_account(part.account)
            return
        self.statement = statement
        self.parts, self.not_shown, self.roles = [], 0, []
        if statement is not None:
            usual, parts = statement.layout.currency, statement.parts
            if not any(part.bank_ids for part in parts):
                # Celui d'une banque connectée ne serait plus jamais proposé, faute de réponse.
                parts = parts[:MOST_ACCOUNTS]
            self.parts = [
                PartDraft(self._finance, rank, part, usual) for rank, part in enumerate(parts)
            ]
            self.not_shown = len(statement.parts) - len(parts)
            self.roles = [column.role for column in statement.columns]
        for part, old in zip(self.parts, before, strict=False):
            part.answer_like(old)
        # Si Iris n'a rien compris, la personne les choisit. Sinon, elles sont derrière un bouton.
        self.shows_columns = not self.parts

    def choices(self) -> list[PartChoice]:
        """Ce qui est demandé au module : une réponse par compte, même s'il n'est pas montré."""
        nothing = PartChoice(NEW_ACCOUNT, "", "", {})
        return [*(part.choice() for part in self.parts), *[nothing] * self.not_shown]


class PartDraft:
    """Un compte du relevé : où il va, et lesquelles de ses lignes sont gardées.

    Une ligne sûre est gardée, sauf si la personne la désactive. Une ligne à vérifier, ou déjà
    écartée la fois d'avant, ne l'est que si elle l'active, ou dit son montant ou son sens. Une
    ligne déjà enregistrée ne l'est jamais, sauf une que la banque ne donne plus : elle reste dans
    Iris tant que la personne ne la désactive pas.
    """

    def __init__(
        self, finance: FinanceControls, rank: int, part: StatementPartItem, usual_currency: str
    ) -> None:
        """Propose un compte seulement si le module le prouve, ou s'il n'y en a aucun.

        Un compte dont la personne n'avait pas voulu reste écarté, sauf si elle le reprend.

        Args:
            finance: Le module, qui a un relevé à vérifier.
            rank: Rang de ce compte dans le relevé.
            part: Ses lignes.
            usual_currency: Devise retenue d'un relevé d'avant, vide sans elle. Elle est proposée
                si celui-ci n'en écrit aucune.
        """
        self._finance, self._rank, self.part = finance, rank, part
        self.currency = part.currency or usual_currency
        # Devises au choix. Celle d'avant y est toujours, même rare.
        self.currencies = tuple(dict.fromkeys((*CURRENCIES, *filter(None, [self.currency]))))
        # Vrai si la banque a donné ces lignes elle-même, sans relevé.
        self.is_from_bank = bool(part.bank_ids)
        # Comptes où ces lignes peuvent aller : ceux de la même devise, tous si elle est inconnue.
        possible = [
            account
            for account in finance.accounts
            if part.currency is None or account.currency == part.currency
        ]
        # Sa première empreinte est sûrement la sienne. Une autre désigne parfois un voisin.
        linked = [account for account in possible if account.bank_id in part.bank_ids[:1]]
        self.is_linked = bool(linked)
        if self.is_from_bank:
            # Un compte d'Iris suit un seul compte de la banque.
            marks = ("", *part.bank_ids)
            possible = linked or [account for account in possible if account.bank_id in marks]
        self.offered: Sequence[AccountItem] = possible
        self.name = self._first_name()
        # Lignes activées ou non par la personne, celles dont elle a dit que l'argent entre, et
        # celles dont elle a pris l'autre montant.
        self._choices: dict[int, bool] = {}
        self._sides: dict[int, bool] = {
            # Compris d'après les mots : la personne n'a qu'à dire oui.
            index: operation.amount > 0
            for index, operation in enumerate(part.operations)
            if ONLY_WORDS in operation.doubts and operation.amount
        }
        self._others: dict[int, bool] = {}
        keys = [account.key for account in self.offered]
        usual = keys[0] if self.is_linked else finance.usual_account(rank)
        self._proposed = usual if usual in keys else UNANSWERED if keys else NEW_ACCOUNT
        if part.was_left_out:
            self._proposed = LEFT_OUT
        self._compare(self._proposed)

    def _first_name(self) -> str:
        """Nom proposé pour un nouveau compte : celui du relevé, sauf pour le tout premier."""
        if self._finance.accounts or self.is_from_bank:
            return self.part.name
        statement = self._finance.statement
        if statement is None or len(statement.parts) == 1:
            return tr(FIRST_ACCOUNT)
        return self.part.name or f"{tr(FIRST_ACCOUNT)} {self.part.currency or ''}".strip()

    def choose_account(self, account: str) -> None:
        """Change le compte où l'enregistrer, et compare ses lignes à celles qui y sont déjà.

        Args:
            account: Son numéro, `NEW_ACCOUNT`, `LEFT_OUT`, ou `UNANSWERED`.
        """
        before = self.account, self.known
        self._compare(account)
        self._keep_choices(self._choices, *before)

    def _compare(self, account: str) -> None:
        self.account = account
        operations = self.part.operations
        known: Sequence[str] = [NEW] * len(operations)
        if account not in (UNANSWERED, LEFT_OUT):
            known = self._finance.compare(self._rank, account)
        self.known = tuple(known)
        # Rang des lignes pas encore enregistrées, selon ce qu'il reste à en dire.
        self.to_check: list[int] = []
        self.unreadable: list[int] = []
        self.sure: list[int] = []
        self.refused: list[int] = []
        for index, (operation, answer) in enumerate(zip(operations, known, strict=True)):
            if answer == SAVED or account == LEFT_OUT:
                continue
            if not operation.is_complete:
                self.unreadable.append(index)
            elif answer == REFUSED:
                self.refused.append(index)
            elif answer == NEW and not operation.doubts:
                self.sure.append(index)
            else:
                self.to_check.append(index)
        self._gone = frozenset(index for index in self.to_check if known[index] == GONE)
        # Gardées tant que la personne n'en dit rien.
        self._usually_kept = self._gone.union(self.sure)
        self.saved = sum(answer == SAVED for answer in known)

    def _keep_choices(
        self, choices: Mapping[int, bool], account: str, known: Sequence[str]
    ) -> None:
        """Reprend les lignes activées ou non, quand le compte, le livre ou la lecture a changé.

        Une ligne activée qui est peut-être déjà enregistrée ici serait comptée deux fois : elle se
        vérifie à nouveau.

        Args:
            choices: Les réponses d'avant.
            account: Le compte d'avant.
            known: Ce qu'il savait alors de chaque ligne.
        """
        self._choices = {
            index: is_kept
            for index, is_kept in choices.items()
            if not is_kept
            or self.known[index] == NEW
            or (account, known[index]) == (self.account, self.known[index])
        }

    def answer_like(self, before: PartDraft) -> None:
        """Reprend les réponses données avant une nouvelle lecture du même relevé.

        Args:
            before: Le compte de même rang, à la lecture d'avant.
        """
        if (before.part.name, before.part.currency) == (self.part.name, self.part.currency):
            self.name, self.currency = before.name, before.currency
            if before.account != before._proposed:
                self._compare(before.account)
        if before._lines() == self._lines():
            # Sinon, elles ont changé de place ou de montant : elles se vérifient à nouveau.
            self._sides = {
                index: comes_in for index, comes_in in before._sides.items() if self.can_turn(index)
            }
            self._others = {
                index: is_other
                for index, is_other in before._others.items()
                if self.has_two_amounts(index)
            }
            self._keep_choices(before._choices, before.account, before.known)

    def _lines(self) -> list[tuple[str, Decimal | None]]:
        """De quoi reconnaître ses lignes. Pas le sens d'un montant : il dépend d'une réponse."""
        return [
            (operation.label, None if operation.amount is None else abs(operation.amount))
            for operation in self.part.operations
        ]

    # ─── Une ligne ────────────────────────────────────────────────────────────

    def amount(self, index: int) -> Decimal | None:
        """Montant d'une ligne, tel que la personne l'a dit. `None` s'il est illisible."""
        return self.amount_read(index, is_other=self._others.get(index, False))

    def amount_read(self, index: int, *, is_other: bool) -> Decimal | None:
        """L'un des montants d'une ligne, dans le sens dit par la personne. `None` s'il manque.

        Args:
            index: Son rang.
            is_other: Vrai pour le second.
        """
        operation, comes_in = self.part.operations[index], self._sides.get(index)
        amount = operation.other if is_other else operation.amount
        if amount is None or comes_in is None:
            return amount
        return amount.copy_abs() if comes_in else amount.copy_abs().copy_negate()

    def has_two_amounts(self, index: int) -> bool:
        """Vrai si le montant de cette ligne se lit de deux façons."""
        return self.part.operations[index].other is not None

    def is_other(self, index: int) -> bool | None:
        """Vrai si la personne a pris le second, faux pour le premier, `None` avant sa réponse."""
        return self._others.get(index)

    def has_no_side(self, index: int) -> bool:
        """Vrai si le relevé ne dit pas si l'argent de cette ligne entre ou sort."""
        operation = self.part.operations[index]
        return NO_SIGN in operation.doubts and operation.amount is not None

    def can_turn(self, index: int) -> bool:
        """Vrai si la personne peut dire que cet argent entre, ou sort."""
        return self.has_no_side(index) or ONLY_WORDS in self.part.operations[index].doubts

    def side(self, index: int) -> bool | None:
        """Vrai si l'argent de cette ligne entre, faux s'il sort, `None` si rien ne le dit."""
        return self._sides.get(index)

    def asks_side(self, index: int) -> bool:
        """Vrai si, en plus, la personne ne l'a pas encore dit."""
        return self.has_no_side(index) and index not in self._sides

    def asks_amount(self, index: int) -> bool:
        """Vrai si la personne doit encore choisir entre ses deux montants."""
        return self.has_two_amounts(index) and index not in self._others

    def is_unknown(self, index: int) -> bool:
        """Vrai si son montant ou son sens dépend d'une réponse que la personne n'a pas donnée."""
        return self.asks_side(index) or self.asks_amount(index)

    def is_counted(self, index: int) -> bool:
        """Vrai si les totaux comptent cette ligne.

        Le solde du compte les fausserait : il attend que la personne le dise une opération, ou
        qu'elle l'ait déjà dit la fois d'avant. Une opération que la banque ne donne plus aussi.
        """
        if index in self._gone:
            return False
        may_be_balance = self.may_be_balance(index)
        return not may_be_balance or self.known[index] == SAVED or self.is_kept(index)

    def may_be_balance(self, index: int) -> bool:
        """Vrai si cette ligne est peut-être un solde ou un total, et pas une opération."""
        return MAYBE_BALANCE in self.part.operations[index].doubts

    def choose_side(self, index: int, *, comes_in: bool) -> None:
        """Dit si l'argent entre ou sort. La ligne est alors gardée, si elle peut l'être.

        Args:
            index: Son rang.
            comes_in: Vrai s'il entre.
        """
        self._sides[index] = comes_in
        self._choices[index] = True

    def choose_every_side(self, ranks: Sequence[int], *, comes_in: bool) -> None:
        """Donne le même sens à toutes ces lignes, et garde celles dont c'était le seul doute.

        Une ligne désactivée le reste. Une copie ou un solde possibles attendent encore une réponse.

        Args:
            ranks: Leurs rangs. Seules comptent celles dont le relevé ne dit pas le sens.
            comes_in: Vrai si l'argent entre.
        """
        for index in filter(self.has_no_side, ranks):
            self._sides[index] = comes_in
            if self.known[index] == NEW and len(self.part.operations[index].doubts) == 1:
                self._choices.setdefault(index, True)

    def choose_amount(self, index: int, *, is_other: bool) -> None:
        """Choisit l'un de ses deux montants. La ligne est alors gardée, si elle peut l'être.

        Args:
            index: Son rang.
            is_other: Vrai pour le second.
        """
        self._others[index] = is_other
        self._choices[index] = True

    def can_keep(self, index: int) -> bool:
        """Faux s'il manque son jour, son montant ou son sens."""
        return self.part.operations[index].is_complete and not self.is_unknown(index)

    def is_kept(self, index: int) -> bool:
        """Vrai si cette ligne sera dans Iris."""
        return self.can_keep(index) and self._choices.get(index, index in self._usually_kept)

    def keep(self, index: int, is_kept: bool) -> None:
        """Active ou désactive une ligne."""
        self._choices[index] = is_kept

    @property
    def ready(self) -> list[int]:
        """Rang des lignes sans réponse que la personne peut garder toutes ensemble."""
        ranks = filter(self._goes_with_others, self.waiting)
        return [index for index in ranks if self.known[index] == NEW]

    @property
    def left_behind(self) -> list[int]:
        """Rang des lignes écartées la fois d'avant qu'elle peut reprendre toutes ensemble."""
        ranks = filter(self._goes_with_others, self.refused)
        return [index for index in ranks if index not in self._choices]

    def _goes_with_others(self, index: int) -> bool:
        doubts = self.part.operations[index].doubts
        return self.can_keep(index) and _KEPT_TOGETHER.issuperset(doubts)

    def keep_all(self, ranks: Sequence[int]) -> None:
        """Garde toutes ces lignes d'un seul coup. Chacune peut encore être désactivée.

        Args:
            ranks: Leurs rangs.
        """
        for index in ranks:
            self.keep(index, True)

    @property
    def waiting(self) -> list[int]:
        """Rang des lignes à vérifier qui n'ont pas encore de réponse."""
        return [index for index in self.to_check if self.is_waiting(index)]

    def is_waiting(self, index: int) -> bool:
        """Vrai si la personne n'a encore rien dit d'une ligne douteuse."""
        if self.known[index] == REFUSED:
            # Elle a déjà répondu, la fois d'avant.
            return False
        is_wanted = self._choices.get(index)
        return is_wanted is None or (is_wanted and not self.can_keep(index))

    def shared_side(self, ranks: Sequence[int]) -> bool | None:
        """Vrai si l'argent de toutes ces lignes entre, faux s'il sort. `None` si rien ne le dit.

        Args:
            ranks: Leurs rangs. Seules comptent celles dont le relevé ne dit pas le sens.
        """
        sides = {self._sides.get(index) for index in ranks if self.has_no_side(index)}
        return sides.pop() if len(sides) == 1 else None

    # ─── Son solde ────────────────────────────────────────────────────────────

    @property
    def has_last_balance(self) -> bool:
        """Vrai si son solde est celui du dernier jour : toutes ses lignes y sont comptées."""
        if self.part.uncounted:
            return False
        day, days = self.part.closing_day, (operation.day for operation in self.part.operations)
        return day is None or all(other is None or other <= day for other in days)

    @property
    def gap(self) -> Decimal | None:
        """De combien son solde est faux, zéro s'il est juste. `None` si rien ne permet de le dire.

        Le module a fait ce contrôle avec ce qu'il a lu : il se refait avec les réponses de la
        personne, là où elles y changent quelque chose.
        """
        part, lines = self.part, list(filter(self.is_counted, range(len(self.part.operations))))
        as_read = Decimal(0) if part.check == RIGHT else part.gap
        if as_read is None or not self._changes_the_check(lines):
            return as_read
        if part.opening is None or part.closing is None or part.uncounted:
            return None
        if any(map(self.is_unknown, lines)):
            return None
        moved = sum((self.amount(index) or Decimal(0) for index in lines), Decimal(0))
        return part.closing - part.opening - moved

    def _changes_the_check(self, lines: Sequence[int]) -> bool:
        """Vrai si une réponse à ces lignes, donnée ou attendue, change le contrôle du module."""
        if any(map(self.is_other, lines)):
            return True
        if self.part.check == RIGHT or self.part.opening is None:
            # Juste avec ce qu'Iris a lu, il le reste. Et sans solde de départ, chaque ligne a le
            # sien, qui a déjà dit son sens.
            return False
        return any(self.can_turn(index) or self.asks_amount(index) for index in lines)

    @property
    def has_nothing_new(self) -> bool:
        """Vrai si chacune de ses lignes est déjà enregistrée, ou écartée."""
        return self.saved + len(self.refused) == len(self.part.operations)

    @property
    def leaves_lines_out(self) -> bool:
        """Vrai si une de ses lignes nouvelles ne sera pas gardée : le module la retiendra."""
        return not self.kept().keys() >= {*self.sure, *self.to_check} - self._gone

    @property
    def added(self) -> int:
        """Combien de ses lignes s'ajouteront dans Iris."""
        return len(self.kept().keys() - self._gone)

    @property
    def erased(self) -> int:
        """Combien d'opérations seront effacées d'Iris : la banque ne les donne plus."""
        return len(self._gone - self.kept().keys())

    @property
    def is_only_a_balance(self) -> bool:
        """Vrai si seul son solde est à garder : celui d'un livret où rien n'a bougé, ou un solde
        plus récent que celui d'Iris."""
        day = self.part.closing_day
        if day is None or self.account == LEFT_OUT:
            return False
        if (account := self._chosen()) is None:
            return not self.part.operations
        is_newer = account.balance_day is None or day > account.balance_day
        return is_newer and self.has_nothing_new

    # ─── Le résultat ──────────────────────────────────────────────────────────

    def kept(self) -> dict[int, Decimal]:
        """Rang et montant des lignes gardées, dans l'ordre du relevé."""
        kept = {}
        for index in sorted((*self.sure, *self.to_check, *self.refused)):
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
        if self.account == NEW_ACCOUNT and not one_line(self.name, LONGEST_NAME):
            return tr(NO_NAME)
        return ""

    def choice(self) -> PartChoice:
        """Ce qui est demandé au module."""
        if self.account == LEFT_OUT:
            # Sans nom ni ligne, le module ne crée rien.
            return PartChoice(NEW_ACCOUNT, "", self.currency, {})
        account = self._chosen()
        if account is None:
            name = one_line(self.name, LONGEST_NAME)
            return PartChoice(NEW_ACCOUNT, name, self.currency, self.kept())
        return PartChoice(account.key, account.name, account.currency, self.kept())

    @property
    def shown_currency(self) -> str:
        """Devise de ses montants, vide tant que rien ne la dit."""
        if (account := self._chosen()) is not None:
            return account.currency
        # Une devise proposée ne vaut que pour un nouveau compte.
        return self.currency if self.account == NEW_ACCOUNT else self.part.currency or ""

    def _chosen(self) -> AccountItem | None:
        return next((account for account in self.offered if account.key == self.account), None)
