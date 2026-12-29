"""Propose un rôle aux colonnes dont l'intitulé manque, ou est dans une langue inconnue.

C'est une proposition : la personne choisit. Elle n'est sûre que si les soldes la prouvent ligne
après ligne, ou s'il n'y a qu'une lecture possible.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from itertools import islice, permutations

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.check_balance import Step, follow_each_other
from modules.finance_tracker.use_cases.column_contents import MONEY, Contents, Row, contents_of
from modules.finance_tracker.use_cases.find_columns import Roles
from modules.finance_tracker.use_cases.statement_cells import read_day, read_sum
from modules.finance_tracker.use_cases.statement_currency import is_a_currency
from shared.table_cells import Habits

_HABITS = Habits()
# Un numéro de chèque ou un code n'a ni centimes, ni signe.
_LOOKS_LIKE_MONEY = re.compile(r"[-−(+]\s?\W?\d|\d[.,]\d{2,3}(?!\d)")
# Au-delà, les essais prendraient trop de temps, et ce n'est plus un relevé.
_MOST_SUMS = 6
_MOST_LINES = 200
_ZERO = Decimal(0)


def guess_roles(rows: Sequence[Row], roles: Roles, has_titles: bool) -> tuple[Roles, bool]:
    """Complète les rôles d'après le contenu des colonnes.

    Args:
        rows: Les lignes du tableau.
        roles: Ce que les intitulés ont dit.
        has_titles: Vrai si le tableau en a : Iris ne les comprend pas, mais la personne, si.

    Returns:
        Tous les rôles, et vrai s'il n'y a aucun doute sur le jour ni sur les montants.
    """
    contents = contents_of(len(roles), rows)
    found: dict[int, ColumnRole] = {
        at: role for at, role in enumerate(roles) if role is not ColumnRole.IGNORED
    }
    free = [at for at, column in enumerate(contents) if at not in found and column.cells]
    days = [at for at in free if contents[at].has_days]
    # Deux colonnes de jours : l'opération et sa valeur, dans un ordre que rien ne dit.
    is_day_sure = ColumnRole.DAY in roles or len({tuple(contents[at].cells) for at in days}) == 1
    if ColumnRole.DAY not in roles and days:
        found[days[0]] = ColumnRole.DAY
    sums = [at for at in free if at not in days and _are_money(contents[at])][:_MOST_SUMS]
    are_sums_sure = any(role in roles for role in MONEY)
    if not are_sums_sure and ColumnRole.DAY in found.values() and sums:
        proven = _prove(rows, found, sums)
        is_only_one = len(sums) == 1 and contents[sums[0]].has_a_negative_sum
        are_sums_sure = bool(proven) or (is_only_one and not has_titles)
        found |= proven or {sums[0]: ColumnRole.AMOUNT}
    _guess_texts(found, contents, [at for at in free if at not in (*found, *sums)])
    all_roles = tuple(found.get(at, ColumnRole.IGNORED) for at in range(len(roles)))
    return all_roles, is_day_sure and are_sums_sure


def _guess_texts(
    found: dict[int, ColumnRole], contents: Sequence[Contents], free: Sequence[int]
) -> None:
    texts = [at for at in free if contents[at].may_be_a_label]
    if ColumnRole.CURRENCY not in found.values():
        codes = (at for at in texts if contents[at].are_mostly(is_a_currency))
        if (currency := next(codes, None)) is not None:
            found[currency] = ColumnRole.CURRENCY
            texts.remove(currency)
    if ColumnRole.LABEL not in found.values() and texts:
        found[max(texts, key=lambda at: contents[at].variety)] = ColumnRole.LABEL


def _are_money(column: Contents) -> bool:
    return column.has_sums and any(
        isinstance(cell, float) or _LOOKS_LIKE_MONEY.search(str(cell)) for cell in column.cells
    )


def _prove(
    rows: Sequence[Row], found: Mapping[int, ColumnRole], sums: Sequence[int]
) -> dict[int, ColumnRole]:
    """Colonnes dont chaque solde est le précédent plus le montant, s'il n'y a qu'une solution."""
    by_role = {role: at for at, role in found.items()}
    day, known = by_role[ColumnRole.DAY], by_role.get(ColumnRole.BALANCE)
    dated = (row for row in rows if day < len(row) and read_day(row[day], _HABITS))
    lines = list(islice(dated, _MOST_LINES))
    balances = sums if known is None else [known]
    columns = {
        at: [read_sum(row[at], _HABITS) if at < len(row) else None for row in lines]
        for at in {*sums, *balances}
    }
    proven: list[dict[int, ColumnRole]] = []
    for balance in balances:
        others = [at for at in sums if at != balance]
        for amount in others:
            if follow_each_other(_steps(columns[amount], columns[balance])):
                proven.append({amount: ColumnRole.AMOUNT, balance: ColumnRole.BALANCE})
        for debit, credit in permutations(others, 2):
            amounts = _differences(columns[debit], columns[credit])
            if follow_each_other(_steps(amounts, columns[balance])):
                split = {debit: ColumnRole.DEBIT, credit: ColumnRole.CREDIT}
                proven.append({**split, balance: ColumnRole.BALANCE})
    return proven[0] if len(proven) == 1 else {}


def _steps(amounts: Iterable[Decimal | None], balances: Iterable[Decimal | None]) -> list[Step]:
    return [Step(amount, balance) for amount, balance in zip(amounts, balances, strict=True)]


def _differences(
    debits: Iterable[Decimal | None], credits: Iterable[Decimal | None]
) -> list[Decimal | None]:
    """Montants de deux colonnes dont une seule est remplie, `None` partout ailleurs."""
    return [
        None if (debit is None) is (credit is None) else (credit or _ZERO) - abs(debit or _ZERO)
        for debit, credit in zip(debits, credits, strict=True)
    ]
