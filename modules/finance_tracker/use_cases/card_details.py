"""Remplace « Paiements par carte : 1 173,16 » par les achats que le relevé détaille plus bas.

Des banques écrivent la somme des achats du mois dans le compte, et chacun d'eux dans un tableau à
part. Lire les deux compterait cet argent deux fois.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal

from modules.finance_tracker.use_cases.find_sides import side_said_in
from modules.finance_tracker.use_cases.name_merchant import Means, read_label
from modules.finance_tracker.use_cases.read_lines import Line, Lines, asks_sign, with_amount
from modules.finance_tracker.use_cases.read_surroundings import Surroundings

# Un seul achat, de la même somme qu'une opération, est peut-être cette opération.
_FEWEST = 2
_ZERO = Decimal(0)
_SIDES = (1, -1)

_Read = tuple[Surroundings, Lines]


def with_card_details(tables: Iterable[_Read]) -> list[_Read]:
    """Met les achats d'une carte à la place de leur somme, écrite dans un autre tableau.

    Args:
        tables: Les tableaux du relevé, avec le texte écrit autour de chacun.

    Returns:
        Les mêmes, sans le détail qui a pris la place de sa somme.
    """
    read = [
        (around, replace(lines, lines=tuple(without_their_total(lines.lines))))
        for around, lines in tables
    ]
    if len(read) == 1:
        return read
    # Rang du tableau et de la ligne de chaque dépense de carte, d'après son montant.
    wholes: defaultdict[Decimal, list[tuple[int, int]]] = defaultdict(list)
    for rank, (_, lines) in enumerate(read):
        for at, line in enumerate(lines.lines):
            if _may_be_their_sum(line):
                wholes[abs(line.operation.amount or _ZERO)].append((rank, at))
    details: dict[tuple[int, int], list[Line]] = {}
    used: set[int] = set()
    for rank, table in enumerate(read):
        if not _may_be_details(*table) or any(rank == whole for whole, _ in details):
            continue
        purchases = table[1].lines
        sums = {abs(sum(way, _ZERO)) for side in _SIDES for way in _ways(purchases, side)}
        found = {
            place: parts
            for place in {place for one in sums for place in wholes.get(one, ())}
            if place[0] != rank and place[0] not in used and place not in details
            if (parts := _parts_of(read[place[0]][1].lines[place[1]], purchases))
        }
        if len(found) == 1:
            details.update(found)
            used.add(rank)
    for rank, at in sorted(details, reverse=True):
        around, lines = read[rank]
        read[rank] = around, _with_details(lines, at, details[rank, at])
    return [table for rank, table in enumerate(read) if rank not in used]


def without_their_total(lines: Sequence[Line]) -> list[Line]:
    """Oublie « À votre débit le 31/05/2026 : 1 147,17 », la somme de toutes les autres lignes.

    Args:
        lines: Les opérations. Seule une ligne sans jour, dont le libellé ne parle ni d'un virement
            ni d'un achat, peut être leur somme.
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
        if not line.has_no_date
        or abs(line.operation.amount or _ZERO) not in totals
        or read_label(line.operation.label).means
    ]


def _may_be_their_sum(line: Line) -> bool:
    """Vrai pour une dépense de carte, ou ce qu'elle a rendu : « PAIEMENTS PAR CARTE »."""
    if line.operation.day is None or not line.operation.amount or asks_sign(line):
        return False
    return Means.CARD in read_label(line.operation.label).means


def _may_be_details(around: Surroundings, lines: Lines) -> bool:
    """Vrai si ce tableau n'a aucun solde : avec les siens, ce serait un autre compte."""
    if around.balances or lines.balances or len(lines.lines) < _FEWEST:
        return False
    return all(line.balance is None for line in lines.lines)


def _parts_of(whole: Line, details: Sequence[Line]) -> list[Line]:
    """Ces achats, à la place de leur somme. Vide si ce n'est pas elle."""
    day, amount = whole.operation.day, whole.operation.amount or _ZERO
    days = [line.operation.day for line in details if line.operation.day]
    currencies = {line.currency for line in details} - {None, whole.currency}
    if day is None or not days or day < min(days) or (whole.currency and currencies):
        return []
    ways = _ways(details, 1 if amount > 0 else -1)
    amounts = next((way for way in ways if sum(way, _ZERO) == amount), [])
    parts = [
        replace(
            with_amount(line, one), account=whole.account, currency=whole.currency, balance=None
        )
        for line, one in zip(details, amounts, strict=False)
    ]
    return [*parts[:-1], replace(parts[-1], balance=whole.balance)] if parts else []


def _ways(details: Sequence[Line], side: int) -> list[list[Decimal]]:
    """Ce que valent peut-être ces achats, avec leur signe.

    Args:
        details: Les achats.
        side: Sens de leur somme : -1 si elle sort.
    """
    sums = [line.operation.amount or _ZERO for line in details]
    said = [
        abs(one) * (side_said_in(line.operation.label) or side) if asks_sign(line) else one
        for one, line in zip(sums, details, strict=True)
    ]
    # Une carte écrit ses achats en positif, et ses remboursements en négatif.
    ways = [said, [-one for one in said]]
    if len({one > 0 for one in sums}) == 1:
        ways.insert(0, [abs(one) * side for one in sums])
    return ways


def _with_details(lines: Lines, at: int, parts: Sequence[Line]) -> Lines:
    """Ces opérations, dont l'une est remplacée par ses achats."""
    more = len(parts) - 1
    balances = tuple(
        (name, currency, balance, before if not before or before <= at else before + more)
        for name, currency, balance, before in lines.balances
    )
    return replace(
        lines, lines=(*lines.lines[:at], *parts, *lines.lines[at + 1 :]), balances=balances
    )
