"""Lit les lignes d'un tableau dont les colonnes sont connues.

Rien n'est deviné en silence : un montant qui se lit de deux façons, ou dont rien ne dit s'il entre
ou s'il sort, porte son doute. Une ligne illisible est rendue sans jour ou sans montant.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from itertools import chain, pairwise

from modules.finance_tracker.entities.bank_statement import ColumnRole, FoundOperation, LineDoubt
from modules.finance_tracker.use_cases.column_contents import MONEY, SUMS, Row
from modules.finance_tracker.use_cases.find_columns import Roles
from modules.finance_tracker.use_cases.find_sides import side_of_section
from modules.finance_tracker.use_cases.find_tables import Table
from modules.finance_tracker.use_cases.operation_states import (
    doubtful_states,
    is_not_done,
    is_section_not_done,
)
from modules.finance_tracker.use_cases.read_surroundings import (
    LineKind,
    Surroundings,
    WrittenBalance,
    balance_in,
    balance_said_in,
    is_a_lone_total,
    kind_of_line,
)
from modules.finance_tracker.use_cases.statement_cells import (
    has_letters,
    has_written_sign,
    is_blank,
    join_texts,
    read_day,
    read_side,
    read_sum,
    read_text,
)
from modules.finance_tracker.use_cases.statement_currency import (
    NO_DECIMALS,
    THREE_DECIMALS,
    currency_in_column,
    currency_in_title,
)
from shared.table_cells import Cell, Habits, find_habits

_ZERO = Decimal(0)
_TEXTS = (ColumnRole.LABEL, ColumnRole.DETAIL)
# Elles disent si un nombre se lit de deux façons, quoi que prouve le reste du relevé.
_UNSURE = Habits(is_decimal_sure=False)


@dataclass(frozen=True)
class Line:
    """Une opération et ce qui est écrit à côté.

    Attributes:
        account: Nom ou numéro du compte, vide s'il n'est pas dit.
        currency: Devise, `None` si elle n'est pas dite.
        operation: L'opération, sans ses frais.
        fee: Ce qu'elle a coûté en plus, si le montant ne le contient pas déjà.
        balance: Solde écrit sur la ligne, `None` s'il n'y en a pas.
        contradicts_itself: Vrai si son signe et son sens ne disent pas la même chose.
        has_no_date: Vrai si rien n'est écrit à la place de son jour. Faux s'il est illisible.
    """

    account: str = field(repr=False)
    currency: str | None
    operation: FoundOperation
    fee: Decimal = field(repr=False)
    balance: Decimal | None = field(repr=False)
    contradicts_itself: bool = False
    has_no_date: bool = False


@dataclass(frozen=True)
class Lines:
    """Tout ce qu'un tableau contient.

    Attributes:
        lines: Ses opérations, dans l'ordre du relevé.
        balances: Les soldes écrits sur leur propre ligne, avec leur compte et leur devise, et le
            nombre d'opérations lues avant : `None` pour une phrase, qui ne suit pas les colonnes.
        skipped: Combien d'opérations n'ont pas eu lieu, par compte et par devise.
        usual: Compte et devise du tableau, là où une ligne ne les dit pas.
        says_what_comes_in: Le relevé le dit par un « + », un sens, ou un intitulé pour l'argent
            entré et un autre pour l'argent sorti. Faux si un montant positif peut être un achat.
    """

    lines: tuple[Line, ...]
    balances: tuple[tuple[str, str | None, WrittenBalance, int | None], ...]
    skipped: Mapping[tuple[str, str | None], int]
    usual: tuple[str, str | None]
    says_what_comes_in: bool


def read_lines(
    table: Table,
    roles: Roles,
    month_first: bool,
    around: Surroundings,
    usual_currency: str,
    today: date,
) -> Lines:
    """Lit un tableau.

    Args:
        table: Le tableau.
        roles: Rôle de chacune de ses colonnes.
        month_first: Vrai si le mois est écrit avant le jour.
        around: Ce que dit le texte autour de lui.
        usual_currency: Devise retenue pour ce relevé, vide sans elle. Elle aide à lire ses nombres,
            mais ne dit pas la sienne : deux banques ont parfois les mêmes intitulés.
        today: Date du jour : une opération plus tardive est à vérifier.
    """
    return _Reader(table, roles, month_first, around, usual_currency, today).read()


class _Reader:
    """Un tableau, ses colonnes, et la façon dont chacune écrit ses nombres."""

    def __init__(
        self,
        table: Table,
        roles: Roles,
        month_first: bool,
        around: Surroundings,
        usual_currency: str,
        today: date,
    ) -> None:
        self._rows, self._today, self._titled = table.rows, today, len(table.titles)
        self._days = Habits(month_first=month_first)
        self._columns: defaultdict[ColumnRole, list[int]] = defaultdict(list)
        for at, role in enumerate(roles):
            self._columns[role].append(at)
        names = set(map(read_text, self._cells_of(ColumnRole.ACCOUNT)))
        # Le solde écrit sous le tableau laisse vide la colonne du compte.
        self._name = names.pop() if len(names) == 1 else around.name
        self._currency = self._find_currency(table.titles) or around.currency
        self._habits = self._find_habits(self._currency or usual_currency)
        self._sums = {
            at: [read_sum(_cell(row, at), habits) for row in self._rows]
            for at, habits in self._habits.items()
        }
        self._thousandths = self._find_thousandths(self._currency or usual_currency)
        self._day_of = [self._day(row) for row in self._rows]
        self._put_signs_right()
        self._has_signs = self._find_signs()
        states = [self._state(at) for at, day in enumerate(self._day_of) if day]
        self._doubtful_states = doubtful_states(states)
        self._lines: list[Line] = []
        self._balances: list[tuple[str, str | None, WrittenBalance, int | None]] = []
        self._skipped: Counter[tuple[str, str | None]] = Counter()
        self._is_under_an_operation = False
        # Sens de l'argent dans la rubrique en cours : « Virements reçus ». Zéro s'il n'est pas dit,
        # `None` avant la première.
        self._section = _side_above(table.before)
        # Vrai dans la rubrique « Opérations à venir ».
        self._is_to_come = False
        # Lignes du tableau dont seule la rubrique dit le sens, et ligne de chaque opération.
        self._said_by_section: set[int] = set()
        self._places: list[int] = []
        # Rang des opérations qui sont peut-être un solde.
        self._suspects: set[int] = set()

    def read(self) -> Lines:
        """Lit toutes les lignes, une seule fois."""
        for at, row in enumerate(self._rows):
            self._read_row(at, row)
        lines = self._lines
        while lines and not (lines[-1].operation.day or lines[-1].operation.amount is not None):
            # Ni jour ni somme : entre deux opérations, elle est illisible ; à la fin, c'est un pied
            # de page.
            lines.pop()
        if not self._columns[ColumnRole.SIDE]:
            self._settle_signs()
        self._suspect_other_balances()
        return Lines(
            tuple(_without_repeated_references(lines)),
            tuple(self._balances),
            self._skipped,
            (self._name, self._currency),
            self._says_what_comes_in(),
        )

    def _settle_signs(self) -> None:
        """Donne leur sens aux montants qui n'ont pas de signe, si l'un des deux sens est marqué.

        Une banque n'écrit que le « - » de l'argent qui sort, l'autre que le « CR » de celui qui
        entre : ce qui n'est pas marqué va dans l'autre sens. Un solde ou un total ne prouve rien,
        ni une rubrique : « Virements reçus » ne dit rien de celle d'après.
        """
        sure = [
            line
            for at, line in enumerate(self._lines)
            if at not in self._suspects and self._places[at] not in self._said_by_section
        ]
        goes_out = any((line.operation.amount or _ZERO) < 0 for line in sure)
        comes_in = any(
            (line.operation.amount or _ZERO) > 0 and not asks_sign(line) for line in sure
        )
        if goes_out is comes_in:
            return
        for at, line in enumerate(self._lines):
            # Un solde n'entre ni ne sort : il garde ce qui est écrit.
            if goes_out or at not in self._suspects:
                self._lines[at] = with_sign(line, 1 if goes_out else -1)

    def _suspect_other_balances(self) -> None:
        """Marque les opérations qui sont peut-être un solde, écrit avec des mots inconnus.

        Une banque écrit ses soldes au début et à la fin, une seule fois, ou bien chaque soir.
        """
        lines, places = self._lines, [before for *_, before in self._balances if before is not None]
        edges = [] if not lines or 0 in places else [0]
        if lines and max(places, default=0) < len(lines):
            edges.append(len(lines) - 1)
        self._suspects.update(at for at in edges if is_a_lone_total(lines[at].operation.label))
        ranks: defaultdict[str, list[int]] = defaultdict(list)
        for at, line in enumerate(lines):
            if said := balance_said_in(line.operation.label):
                ranks[said].append(at)
        for alike in ranks.values():
            is_proven = self._move_like_balances(alike)
            self._suspects.update(at for at in alike if is_proven or at in edges)
        for at in self._suspects.intersection(range(len(lines))):
            lines[at] = with_doubt(lines[at], LineDoubt.BALANCE)

    def _move_like_balances(self, ranks: Sequence[int]) -> bool:
        """Vrai si l'une de ces sommes est la précédente, plus les opérations d'entre les deux."""
        amounts = [line.operation.amount or _ZERO for line in self._lines]
        return any(
            abs(amounts[after] - amounts[before]) == abs(sum(amounts[before + 1 : after])) != 0
            for before, after in pairwise(ranks)
        )

    # ─── Une ligne ────────────────────────────────────────────────────────────

    def _read_row(self, at: int, row: Row) -> None:
        """Range une ligne : une opération, un solde, ou rien d'utile."""
        was_under, self._is_under_an_operation = self._is_under_an_operation, False
        filled = [cell for cell in row if cell != ""]
        # Sous une opération, un texte seul est la suite de son libellé, sauf dans un relevé qui a
        # commencé par une rubrique.
        may_be_a_section = len(filled) == 1 and not (was_under and self._section is None)
        if may_be_a_section and self._starts_a_section(read_text(filled[0])):
            return
        day, label = self._day_of[at], join_texts(self._cells(row, *_TEXTS))
        # Sous le tableau, « Nouveau solde ; 195,90 » ne suit pas ses colonnes.
        text = next(filter(has_letters, chain([label], map(read_text, filled))), "")
        in_place_of_the_day = list(map(read_text, self._cells(row, ColumnRole.DAY)))
        # « Total 03/12/2026 » : ce jour est celui qu'il additionne, pas celui d'une opération.
        has_a_day = text not in in_place_of_the_day and (
            day is not None or bool(text == label and in_place_of_the_day)
        )
        kind = kind_of_line(text, is_dated=has_a_day)
        if kind is LineKind.TOTAL:
            return
        count, is_suspect = len(self._lines), kind is LineKind.MAYBE_BALANCE
        if is_suspect:
            # Écrit dans la colonne des soldes, c'en est un.
            kind = LineKind.BALANCE if self._amount(at, row)[0] is None else None
        if kind is None and not self._cells(row, *SUMS) and balance_in([label], self._days, day):
            # « 4 de Maio ; Saldo do dia: R$ 466,30 » : le titre d'une journée.
            return
        if kind is None and self._read_operation(at, row, filled, day, label, was_under):
            if is_suspect and len(self._lines) > count:
                self._suspects.add(count)
            return
        if kind is not None and len(row) > 2:
            balance, before = self._balance_of(at, row, filled, kind, day), len(self._lines)
        else:
            # « Votre solde au 28/12/2026 est de 195,90 euros » : une phrase, hors du tableau.
            balance, before = balance_in(filled, self._days, day), None
        if balance is not None:
            self._balances.append((*self._account(row, at), balance, before))

    def _starts_a_section(self, title: str) -> bool:
        """Retient ce que ce titre dit des opérations qui le suivent. Faux si ce n'en est pas un."""
        is_to_come, side = is_section_not_done(title), side_of_section(title)
        if side is None and not is_to_come:
            return False
        self._is_to_come, self._section = is_to_come, side or 0
        return True

    def _read_operation(
        self, at: int, row: Row, filled: Row, day: date | None, label: str, was_under: bool
    ) -> bool:
        """Lit une opération, ou la suite du libellé de la précédente. Faux pour autre chose."""
        if was_under and filled and len(filled) == len(self._cells(row, *_TEXTS)):
            self._lines[-1] = _with_more_label(self._lines[-1], label)
            self._is_under_an_operation = True
            return True
        if len(filled) < 2:
            # Une ligne vide, ou une phrase : une opération a au moins un jour et une somme.
            return False
        if self._is_not_done(at, day) or (self._is_to_come and day is not None):
            self._skipped[self._account(row, at)] += 1
            return True
        line = self._line(at, row, day, label)
        if line is None:
            return False
        self._lines.append(line)
        self._places.append(at)
        self._is_under_an_operation = True
        return True

    def _line(self, at: int, row: Row, day: date | None, label: str) -> Line | None:
        """L'opération d'une ligne, `None` si rien ne dit que c'en est une."""
        amount, doubts = self._amount(at, row)
        written_day = " ".join(map(read_text, self._cells(row, ColumnRole.DAY)))
        if day is None:
            if amount is None and not (written_day and self._cells(row, *MONEY)):
                return None
            if not label and not any(map(str.isdigit, written_day)):
                # « Nombre d'opérations ; 25 » sous le tableau.
                return None
        doubts = [*([LineDoubt.NO_DAY] if day is None else []), *doubts]
        if day is not None and day > self._today:
            doubts.append(LineDoubt.LATER)
        if self._state(at) in self._doubtful_states:
            doubts.append(LineDoubt.STATUS)
        if self._titled and any(cell != "" for cell in row[self._titled :]):
            doubts.append(LineDoubt.TOO_WIDE)
        reference = next(map(read_text, self._cells(row, ColumnRole.REFERENCE)), "")
        account, currency = self._account(row, at)
        other_day = self._day(row, ColumnRole.OTHER_DAY)
        return Line(
            account,
            currency,
            FoundOperation(
                day,
                label,
                amount,
                tuple(doubts),
                reference,
                other_day=None if other_day == day else other_day,
            ),
            self._fee(at),
            next(iter(self._sums_at(at, ColumnRole.BALANCE)), None),
            contradicts_itself=LineDoubt.NO_SIGN in doubts and self._side_at(at) is not None,
            has_no_date=not written_day,
        )

    def _amount(self, at: int, row: Row) -> tuple[Decimal | None, list[LineDoubt]]:
        """Montant d'une ligne, avec son signe, et ce qui empêche d'en être sûr."""
        columns = [
            column
            for role in MONEY
            for column in self._columns[role]
            if not is_blank(_cell(row, column))
        ]
        signed = [column for column in columns if column in self._columns[ColumnRole.AMOUNT]]
        used = signed[:1] or columns
        if not used or any(self._sums[column][at] is None for column in used):
            return None, [LineDoubt.NO_AMOUNT]
        doubts = [
            LineDoubt.TWO_READINGS
            for column in used
            if (column, at) in self._thousandths
            or self._habits[column].has_two_readings(_cell(row, column))
        ][:1]
        if not signed:
            entered = [amount for column in used if (amount := self._entered(column, at))]
            if len(entered) > 1:
                # Au débit et au crédit à la fois : une addition, pas une opération.
                return None, [LineDoubt.NO_AMOUNT]
            return sum(entered, _ZERO), doubts
        amount, side = self._sums[used[0]][at] or _ZERO, self._side_at(at)
        if not amount:
            return amount, doubts
        if self._has_signs[used[0]]:
            # « -25,00 » et « Crédit » : l'un des deux se trompe.
            is_agreed = side is None or (amount > 0) is (side > 0)
            return amount, doubts if is_agreed else [*doubts, LineDoubt.NO_SIGN]
        if side is None:
            is_said = amount < 0 or has_written_sign(_cell(row, used[0]))
            if self._section and not is_said:
                self._said_by_section.add(at)
                return amount * self._section, doubts
            return amount, doubts if is_said else [*doubts, LineDoubt.NO_SIGN]
        return amount * side, doubts

    def _entered(self, column: int, at: int) -> Decimal:
        """Somme d'une colonne de débit ou de crédit, négative si l'argent sort.

        Une carte de crédit écrit parfois ses remboursements en négatif, au crédit.
        """
        amount = self._sums[column][at] or _ZERO
        is_debit = column in self._columns[ColumnRole.DEBIT]
        return amount if is_debit is self._has_signs[column] else -amount

    def _fee(self, at: int) -> Decimal:
        """Frais d'une ligne : une banque écrit « 1,00 », une autre « -1,00 »."""
        fee = next(iter(self._sums_at(at, ColumnRole.FEE)), _ZERO)
        columns = self._columns[ColumnRole.FEE]
        return -fee if any(self._has_signs[column] for column in columns) else fee

    def _day(self, row: Row, role: ColumnRole = ColumnRole.DAY) -> date | None:
        days = (read_day(cell, self._days) for cell in self._cells(row, role))
        return next((day for day in days if day is not None), None)

    def _state(self, at: int) -> str:
        return " ".join(map(read_text, self._cells(self._rows[at], ColumnRole.STATUS)))

    def _is_not_done(self, at: int, day: date | None) -> bool:
        """Vrai pour une opération en attente ou annulée : « offen » remplace parfois le jour."""
        instead = self._cells(self._rows[at], ColumnRole.DAY) if day is None else ()
        return any(map(is_not_done, (self._state(at), *map(read_text, instead))))

    def _account(self, row: Row, at: int) -> tuple[str, str | None]:
        """Compte et devise d'une ligne."""
        name = next(map(read_text, self._cells(row, ColumnRole.ACCOUNT)), self._name)
        codes = [cell for cell in self._cells(row, ColumnRole.CURRENCY) if not is_blank(cell)]
        if codes:
            # « $ » est le signe d'une vingtaine de monnaies : la personne dira laquelle.
            return name, currency_in_column(codes[0])
        written = None
        if not self._columns[ColumnRole.CURRENCY]:
            cells = self._cells(row, *MONEY)
            written = next(filter(None, map(currency_in_title, cells)), None)
        return name, written or self._currency

    def _balance_of(
        self, at: int, row: Row, filled: Row, kind: LineKind, day: date | None
    ) -> WrittenBalance | None:
        """Solde écrit sur sa propre ligne, au débit, au crédit, ou dans la colonne des soldes."""
        in_text = balance_in(filled, self._days, day)
        amount = self._amount(at, row)[0]
        if amount is None:
            amount = next(iter(self._sums_at(at, ColumnRole.BALANCE)), None)
        if in_text is None or amount is None:
            return in_text if amount is None else WrittenBalance(kind, amount, day)
        # « Solde débiteur » : le texte dit le signe que la colonne n'écrit pas.
        amount = -abs(amount) if in_text.amount < 0 else amount
        return WrittenBalance(kind, amount, in_text.day)

    # ─── Tout le tableau ──────────────────────────────────────────────────────

    def _find_currency(self, titles: Row) -> str | None:
        """Devise d'un intitulé, « Débit euros », ou la plus fréquente dans sa colonne."""
        columns = (at for role in MONEY for at in self._columns[role] if at < len(titles))
        named = (currency_in_title(titles[at]) for at in columns)
        written = Counter(map(currency_in_column, self._cells_of(ColumnRole.CURRENCY)))
        usual = (code for code, _ in written.most_common())
        return next(filter(None, (*named, *usual)), None)

    def _find_habits(self, currency: str) -> dict[int, Habits]:
        """Comment chaque colonne écrit ses nombres, d'abord d'après elle, puis d'après sa devise.

        Dans un même fichier, une banque écrit « -45,30 » dans une colonne et « 1234.56 » dans
        l'autre : chacune parle d'abord pour elle-même.
        """
        columns = {
            at: [_cell(row, at) for row in self._rows]
            for role in SUMS
            for at in self._columns[role]
        }
        # Une somme écrite mille fois ne prouve rien de plus.
        own = {at: find_habits(set(cells)) for at, cells in columns.items()}
        if all(habits.is_decimal_sure for habits in own.values()):
            return own
        everywhere = find_habits({cell for cells in columns.values() for cell in cells})
        return {
            at: next(
                (habits for habits in (own[at], everywhere) if habits.is_decimal_sure),
                _usual_habits(cells, currency),
            )
            for at, cells in columns.items()
        }

    def _find_thousandths(self, currency: str) -> set[tuple[int, int]]:
        """Colonne et rang des « 1.650 » parmi des centimes : peut-être mille six cent cinquante.

        Le dinar a trois décimales. Ailleurs, « 0.000 » ou « 1850.000 » prouve qu'on en écrit.
        """
        found = {
            (column, at)
            for column, sums in self._sums.items()
            for at, amount in enumerate(sums)
            if amount is not None and _has_thousandths(amount)
        }
        cells = (_cell(self._rows[at], column) for column, at in found)
        is_unsure = currency not in THREE_DECIMALS and all(map(_UNSURE.has_two_readings, cells))
        return found if is_unsure else set()

    def _put_signs_right(self) -> None:
        """Retourne les montants d'un relevé où un débit est positif, et un crédit négatif."""
        for column in self._columns[ColumnRole.AMOUNT]:
            sums = self._sums[column]
            out, entered = (
                [amount for at, amount in enumerate(sums) if amount and self._side_at(at) == side]
                for side in (-1, 1)
            )
            if out and not _are_mostly_negative(out) and _are_mostly_negative(entered):
                self._sums[column] = [None if amount is None else -amount for amount in sums]

    def _find_signs(self) -> dict[int, bool]:
        """Pour chaque colonne de sommes, vrai si le signe y est déjà écrit.

        Le débit est négatif chez une banque et positif chez l'autre, où un débit négatif est un
        débit annulé : c'est la majorité qui tranche.
        """
        signs = {}
        sides = self._columns[ColumnRole.SIDE]
        for column, sums in self._sums.items():
            rows = list(range(len(sums)))
            if column in self._columns[ColumnRole.AMOUNT]:
                if not sides:
                    # Il faut avoir lu toutes les opérations : voir `_settle_signs`.
                    signs[column] = False
                    continue
                rows = [at for at in rows if self._side_at(at) == -1]
            signs[column] = _are_mostly_negative([amount for at in rows if (amount := sums[at])])
        return signs

    def _says_what_comes_in(self) -> bool:
        signed = self._columns[ColumnRole.AMOUNT]
        if self._columns[ColumnRole.SIDE] or self._said_by_section:
            return True
        if not signed:
            # Sans intitulé, le débit et le crédit viennent des soldes : ceux d'une carte montent
            # quand la personne dépense.
            return self._titled > 0 and not self._has_unsure_debits()
        return any(
            day and has_written_sign(_cell(row, at))
            for at in signed
            for day, row in zip(self._day_of, self._rows, strict=True)
        )

    def _has_unsure_debits(self) -> bool:
        """Vrai si toutes les sommes sont au débit, surtout négatives, mais pas toutes.

        Rien ne dit alors si une positive est un débit annulé, ou le seul achat d'une carte.
        """
        debits = self._columns[ColumnRole.DEBIT]
        if self._columns[ColumnRole.CREDIT] or len(debits) != 1 or not self._has_signs[debits[0]]:
            return False
        return any((amount or _ZERO) > 0 for amount in self._sums[debits[0]])

    def _side_at(self, at: int) -> int | None:
        return next(map(read_side, self._cells(self._rows[at], ColumnRole.SIDE)), None)

    # ─── Les cellules ─────────────────────────────────────────────────────────

    def _cells(self, row: Row, *roles: ColumnRole) -> list[Cell]:
        """Cellules remplies de ces rôles, dans l'ordre des rôles."""
        cells = (_cell(row, at) for role in roles for at in self._columns[role])
        return [cell for cell in cells if cell != ""]

    def _cells_of(self, role: ColumnRole) -> list[Cell]:
        return [cell for row in self._rows for cell in self._cells(row, role)]

    def _sums_at(self, at: int, role: ColumnRole) -> Iterable[Decimal]:
        found = (self._sums[column][at] for column in self._columns[role])
        return (amount for amount in found if amount is not None)


def _side_above(before: Sequence[Row]) -> int | None:
    """Sens de la première rubrique, écrite juste au-dessus des intitulés, `None` sans elle."""
    lines = ([cell for cell in row if cell != ""] for row in reversed(before))
    last = next(filter(None, lines), [])
    return side_of_section(read_text(last[0])) if len(last) == 1 else None


def _has_thousandths(amount: Decimal) -> bool:
    return amount.as_tuple().exponent == -3


def _are_mostly_negative(amounts: Sequence[Decimal]) -> bool:
    return 2 * sum(amount < 0 for amount in amounts) > len(amounts)


def _with_more_label(line: Line, more: str) -> Line:
    """La même opération, dont le libellé continue sur la ligne du dessous."""
    label = join_texts([line.operation.label, more])
    return replace(line, operation=replace(line.operation, label=label))


def asks_sign(line: Line) -> bool:
    """Vrai si rien ne dit encore si l'argent de cette ligne entre ou sort.

    Args:
        line: L'opération.
    """
    return LineDoubt.NO_SIGN in line.operation.doubts


def with_sign(line: Line, sign: int) -> Line:
    """La même opération, dont le montant sans signe a reçu son sens.

    Args:
        line: L'opération. Elle ne change pas si son sens était déjà connu.
        sign: 1 si l'argent entre, -1 s'il sort, 0 si rien ne le dit.
    """
    operation = line.operation
    if not sign or operation.amount is None or not asks_sign(line):
        return line
    doubts = tuple(doubt for doubt in operation.doubts if doubt is not LineDoubt.NO_SIGN)
    operation = replace(operation, amount=abs(operation.amount) * sign, doubts=doubts)
    return replace(line, operation=operation)


def with_amount(line: Line, amount: Decimal) -> Line:
    """La même opération, avec ce montant et ce sens, prouvés ailleurs dans le relevé.

    Args:
        line: L'opération.
        amount: Son montant, négatif si l'argent sort.
    """
    doubts = tuple(doubt for doubt in line.operation.doubts if doubt is not LineDoubt.NO_SIGN)
    return replace(line, operation=replace(line.operation, amount=amount, doubts=doubts))


def with_doubt(line: Line, doubt: LineDoubt) -> Line:
    """La même opération, avec une raison de plus de la vérifier.

    Args:
        line: L'opération.
        doubt: Cette raison.
    """
    doubts = (*line.operation.doubts, doubt)
    return replace(line, operation=replace(line.operation, doubts=doubts))


def _cell(row: Row, at: int) -> Cell:
    return row[at] if at < len(row) else ""


def _usual_habits(cells: Sequence[Cell], currency: str) -> Habits:
    """Comment lire « 1,234 » quand rien d'autre n'est écrit dans le relevé.

    La monnaie le dit parfois : le dinar a trois décimales, le yen aucune.
    """
    has_comma = any(isinstance(cell, str) and "," in cell for cell in cells)
    mark, other = (",", ".") if has_comma else (".", ",")
    if currency in THREE_DECIMALS:
        return Habits(mark)
    # Presque aucune monnaie n'a trois décimales : ce sont plutôt des milliers.
    return Habits(other, is_decimal_sure=currency in NO_DECIMALS)


def _without_repeated_references(lines: Sequence[Line]) -> Iterable[Line]:
    """Une référence écrite deux fois ne reconnaît pas une opération : elle est oubliée."""
    count = Counter(line.operation.reference for line in lines)
    for line in lines:
        if line.operation.reference and count[line.operation.reference] > 1:
            line = replace(line, operation=replace(line.operation, reference=""))
        yield line
