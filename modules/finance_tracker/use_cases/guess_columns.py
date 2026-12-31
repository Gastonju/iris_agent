"""Propose un rôle aux colonnes dont l'intitulé manque, ou est dans une langue inconnue.

C'est une proposition : la personne choisit. Elle n'est sûre que si les soldes la prouvent ligne
après ligne, ou s'il n'y a qu'une lecture possible.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from itertools import islice, permutations

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.check_balance import (
    Step,
    follow_each_other,
    move_like_amounts,
)
from modules.finance_tracker.use_cases.column_contents import (
    MONEY,
    SUMS,
    Contents,
    Row,
    contents_of,
)
from modules.finance_tracker.use_cases.find_columns import Roles
from modules.finance_tracker.use_cases.statement_cells import is_blank, read_day, read_sum
from modules.finance_tracker.use_cases.statement_currency import is_a_currency
from shared.table_cells import Habits

_HABITS = Habits()
# Un numéro de chèque ou un code n'a ni centimes, ni signe.
_LOOKS_LIKE_MONEY = re.compile(r"[-−(+]\s?\W?\d|\d[.,]\d{2,3}(?!\d)")
# Au-delà, les essais prendraient trop de temps, et ce n'est plus un relevé.
_MOST_SUMS = 6
_MOST_LINES = 200
# Une ligne d'addition remplit les deux.
_MOST_FILLED_ONCE = 0.8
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


def with_hidden_balance(rows: Sequence[Row], roles: Roles) -> Roles:
    """Trouve la colonne du solde quand son intitulé dit autre chose, comme « Amount ».

    Args:
        rows: Les lignes du tableau.
        roles: Ce que les intitulés ont dit.

    Returns:
        Les mêmes rôles si le solde est déjà connu, ou si rien ne prouve, ligne après ligne, que
        c'en est un.
    """
    if ColumnRole.BALANCE in roles or ColumnRole.DAY not in roles:
        return roles
    kept, sums = _forget_sums(rows, roles)
    proven = _all_proven(rows, dict(enumerate(kept)), sums[:_MOST_SUMS])
    # « Incoming » et « Outgoing » disent leur sens : les soldes ne le prouvent pas toujours.
    agreed = [
        way
        for way in proven
        if all(roles[at] in (role, ColumnRole.IGNORED) for at, role in way.items())
    ]
    ways = agreed or proven
    return tuple(ways[0].get(at, role) for at, role in enumerate(kept)) if len(ways) == 1 else roles


def _forget_sums(rows: Sequence[Row], roles: Roles) -> tuple[Roles, list[int]]:
    """Les rôles sans ceux des colonnes d'argent, et le rang de chacune de celles-ci."""
    contents = contents_of(len(roles), rows)
    kept = tuple(ColumnRole.IGNORED if role in SUMS else role for role in roles)
    sums = [
        at
        for at, column in enumerate(contents)
        if kept[at] is ColumnRole.IGNORED and column.cells and _are_money(column)
    ]
    return kept, sums


def ways_to_read_sums(rows: Sequence[Row], roles: Roles) -> Iterator[Roles]:
    """Chaque façon de lire deux colonnes d'argent dont les intitulés ne disent rien.

    L'une est ce qui sort, l'autre ce qui entre, et chaque ligne n'en remplit qu'une.

    Args:
        rows: Les lignes du tableau.
        roles: Ce qui est déjà connu ou proposé. Ses colonnes d'argent sont oubliées.
    """
    kept, sums = _forget_sums(rows, roles)
    lines = rows[:_MOST_LINES]
    for debit, credit in permutations(sums[:_MOST_SUMS], 2):
        filled = [
            sum(at < len(row) and not is_blank(row[at]) for at in (debit, credit)) for row in lines
        ]
        if filled.count(1) > _MOST_FILLED_ONCE * (len(filled) - filled.count(0)):
            found = {debit: ColumnRole.DEBIT, credit: ColumnRole.CREDIT}
            yield tuple(found.get(at, role) for at, role in enumerate(kept))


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
    """Colonnes que les soldes prouvent, s'il n'y a qu'une solution."""
    proven = _all_proven(rows, found, sums)
    return proven[0] if len(proven) == 1 else {}


def _all_proven(
    rows: Sequence[Row], found: Mapping[int, ColumnRole], sums: Sequence[int]
) -> list[dict[int, ColumnRole]]:
    """Chaque choix de colonnes où un solde est toujours le précédent plus le montant."""
    by_role = {role: at for at, role in found.items()}
    day, known = by_role[ColumnRole.DAY], by_role.get(ColumnRole.BALANCE)
    dated = (row for row in rows if day < len(row) and read_day(row[day], _HABITS))
    # « 4 mai 2026 | Solde du jour », sans aucune somme dans leurs colonnes, ne prouve rien.
    dated = (row for row in dated if any(at < len(row) and not is_blank(row[at]) for at in sums))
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
            steps = _steps(columns[amount], columns[balance])
            if follow_each_other(steps) or move_like_amounts(steps):
                proven.append({amount: ColumnRole.AMOUNT, balance: ColumnRole.BALANCE})
        for debit, credit in permutations(others, 2):
            amounts = _differences(columns[debit], columns[credit])
            if follow_each_other(_steps(amounts, columns[balance])):
                split = {debit: ColumnRole.DEBIT, credit: ColumnRole.CREDIT}
                proven.append({**split, balance: ColumnRole.BALANCE})
    return proven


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
