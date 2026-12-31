"""Remplace « Paiements par carte : 1 173,16 » par les achats que le relevé détaille plus bas.

Des banques écrivent la somme des achats du mois dans le compte, et chacun d'eux dans un tableau à
part. Lire les deux compterait cet argent deux fois.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal

from modules.finance_tracker.use_cases.find_sides import side_said_in
from modules.finance_tracker.use_cases.read_lines import Line, Lines, asks_sign, with_amount
from modules.finance_tracker.use_cases.read_surroundings import Surroundings

# Un seul achat, de la même somme qu'une opération, est peut-être cette opération.
_FEWEST = 2
_ZERO = Decimal(0)

_Read = tuple[Surroundings, Lines]


def with_card_details(tables: Iterable[_Read]) -> list[_Read]:
    """Met les achats d'une carte à la place de leur somme, écrite dans un autre tableau.

    Args:
        tables: Les tableaux du relevé, avec le texte écrit autour de chacun.

    Returns:
        Les mêmes, sans le détail qui a pris la place de sa somme.
    """
    left = [
        (around, replace(lines, lines=tuple(without_their_total(lines.lines))))
        for around, lines in tables
    ]
    for detail in [table for table in left if len(table[1].lines) >= _FEWEST]:
        for at, (around, lines) in enumerate(left):
            if left[at] is detail:
                continue
            whole = _with_details(lines, detail[1].lines)
            if whole is not None:
                left[at] = around, whole
                left = [table for table in left if table is not detail]
                break
    return left


def without_their_total(lines: Sequence[Line]) -> list[Line]:
    """Oublie « À votre débit le 31/05/2026 : 1 147,17 », la somme de toutes les autres lignes.

    Args:
        lines: Les opérations. Seule une ligne sans jour peut être leur somme.
    """
    amounts = [line.operation.amount for line in lines if line.operation.day is not None]
    known = [amount for amount in amounts if amount]
    if len(known) < _FEWEST:
        return [*lines]
    goes_out = -sum((amount for amount in known if amount < 0), _ZERO)
    comes_in = sum((amount for amount in known if amount > 0), _ZERO)
    totals = {goes_out, comes_in, goes_out + comes_in, abs(comes_in - goes_out)}
    return [
        line
        for line in lines
        if line.operation.day is not None or abs(line.operation.amount or _ZERO) not in totals
    ]


def _with_details(lines: Lines, details: Sequence[Line]) -> Lines | None:
    """Ces opérations, l'une remplacée par ses détails. `None` si aucune n'en est la somme."""
    found = [
        (at, amounts)
        for at, line in enumerate(lines.lines)
        if (amounts := _amounts_of(details, line)) is not None
    ]
    if len(found) != 1:
        return None
    at, amounts = found[0]
    whole = lines.lines[at]
    parts = [
        replace(
            with_amount(line, amount),
            account=whole.account,
            currency=whole.currency,
            balance=None,
        )
        for line, amount in zip(details, amounts, strict=True)
    ]
    parts[-1] = replace(parts[-1], balance=whole.balance)
    more = len(parts) - 1
    balances = tuple(
        (name, currency, balance, before if not before or before <= at else before + more)
        for name, currency, balance, before in lines.balances
    )
    return replace(
        lines, lines=(*lines.lines[:at], *parts, *lines.lines[at + 1 :]), balances=balances
    )


def _amounts_of(details: Sequence[Line], whole: Line) -> list[Decimal] | None:
    """Montant de chaque détail, avec son sens, si leur somme est cette opération."""
    amount, day = whole.operation.amount, whole.operation.day
    days = [line.operation.day for line in details if line.operation.day]
    if not amount or asks_sign(whole) or day is None or not days or day < min(days):
        return None
    side = 1 if amount > 0 else -1
    sums = [line.operation.amount or _ZERO for line in details]
    alike = [abs(one) * side for one in sums]
    said = [
        abs(one) * (side_said_in(line.operation.label) or side) if asks_sign(line) else one
        for one, line in zip(sums, details, strict=True)
    ]
    # Une carte écrit ses achats en positif, et ses remboursements en négatif.
    ways = (alike, said, [-one for one in said])
    return next((way for way in ways if sum(way, _ZERO) == amount), None)
