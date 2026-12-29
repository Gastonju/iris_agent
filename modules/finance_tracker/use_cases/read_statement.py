"""Retrouve les opérations du relevé de n'importe quelle banque, sans en connaître aucune.

Le tableau se reconnaît à ses intitulés, son contenu confirme le rôle de chaque colonne, et les
soldes, quand le relevé les donne, prouvent au centime que rien ne manque. Rien n'est enregistré
ici : la personne vérifie avant.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import islice

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    Column,
    ColumnRole,
    FoundOperation,
    Layout,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.use_cases.check_balance import (
    Step,
    Verdict,
    check_both_ends,
    check_each_line,
    find_signs,
)
from modules.finance_tracker.use_cases.find_columns import (
    Roles,
    find_roles,
    is_understood,
    signature_of,
)
from modules.finance_tracker.use_cases.find_day_order import find_day_order
from modules.finance_tracker.use_cases.find_purchase_sign import (
    ask_if_card,
    seem_purchases,
    turn_around,
)
from modules.finance_tracker.use_cases.find_tables import Table, find_tables
from modules.finance_tracker.use_cases.guess_columns import guess_roles
from modules.finance_tracker.use_cases.read_lines import Line, Lines, read_lines
from modules.finance_tracker.use_cases.read_surroundings import (
    LineKind,
    Surroundings,
    WrittenBalance,
    read_surroundings,
)
from modules.finance_tracker.use_cases.statement_cells import read_text, tidy
from shared.table_cells import Cell, Habits, simple_text

_SAMPLES = 3
_SUMS = (ColumnRole.AMOUNT, ColumnRole.DEBIT, ColumnRole.CREDIT, ColumnRole.BALANCE)
# Un trimestre sans aucune opération se peut. « Taux du 01/01 au 31/12 » parle d'autre chose.
_LONGEST_GAP = timedelta(days=100)
_NEXT_DAY = timedelta(days=1)
# Un compte et une devise.
_Key = tuple[str, str | None]


@dataclass
class _Group:
    """Ce qui a été lu d'un compte dans une devise."""

    lines: list[Line] = field(default_factory=list)
    # Avec le nombre d'opérations lues avant : `None` pour un solde écrit hors du tableau.
    balances: list[tuple[WrittenBalance, int | None]] = field(default_factory=list)
    # Les périodes écrites autour du tableau.
    periods: list[tuple[date, date]] = field(default_factory=list)
    skipped: int = 0
    # Faux si une page du relevé n'a pas pu être lue.
    is_whole: bool = True


def read_statement(
    rows: Sequence[Sequence[Cell]],
    today: date,
    layouts: Sequence[Layout] = (),
    roles: Sequence[ColumnRole] | None = None,
    month_first: bool | None = None,
    is_card: bool | None = None,
    unread_pages: tuple[int, ...] = (),
) -> BankStatement:
    """Lit un relevé.

    Args:
        rows: Lignes et cellules du fichier.
        today: Date du jour.
        layouts: Dispositions déjà validées : une même banque n'est expliquée qu'une fois.
        roles: Rôle de chaque colonne, choisi à l'instant par la personne : il l'emporte.
        month_first: Vrai si la personne a dit que le mois est écrit avant le jour, faux si elle a
            dit l'inverse : sa réponse l'emporte.
        is_card: Vrai si elle a dit que les montants positifs sont des achats, faux si elle a dit
            que cet argent entre : sa réponse l'emporte.
        unread_pages: Pages d'un PDF qui sont des images : `rows` n'a rien d'elles.

    Returns:
        Le relevé. Sans colonne s'il n'a pas de tableau, sans opération si ses colonnes n'ont pas
        été comprises : la personne les choisit alors.
    """
    tables = find_tables([[tidy(cell) for cell in row] for row in rows])
    if not tables:
        return BankStatement(Layout("", ()), (), ())
    main = max(tables, key=lambda table: len(table.rows))
    signature = signature_of(main.titles, main.rows)
    known = next((layout for layout in layouts if layout.signature == signature), None)
    chosen = roles if roles is not None else known.roles if known else None
    found, is_sure = _roles_of(main) if chosen is None else (_fit(chosen, main.width), True)
    layout = replace(known or Layout(signature, ()), roles=found)
    if not (is_sure and is_understood(found)):
        return BankStatement(layout, _columns(main, found), ())
    asks = False
    if month_first is None:
        days, sums = _cells(main, found, ColumnRole.DAY), _cells(main, found, *_SUMS)
        month_first, asks = find_day_order(days, sums, today, layout.month_first)
    layout = replace(layout, month_first=month_first)
    read = _read_all(tables, main, layout, today)
    # Une disposition retenue ne prouve rien : elle vient peut-être d'un relevé sans aucuns frais.
    if roles is None and ColumnRole.FEE in found and _amounts_include_fees(read):
        found = tuple(ColumnRole.IGNORED if role is ColumnRole.FEE else role for role in found)
        layout = replace(layout, roles=found)
        read = _read_all(tables, main, layout, today)
    lines = [lines for _, lines in read]
    asks_if_card, is_card = ask_if_card(lines, layout.is_card, is_card)
    if asks_if_card:
        # Deux banques peuvent avoir cette disposition : un « non » n'est retenu que pour un relevé
        # où la question se posait d'elle-même.
        is_kept = is_card or seem_purchases(lines)
        layout = replace(layout, is_card=is_card if is_kept else None)
    if is_card:
        read = [turn_around(*table) for table in read]
    groups = _gather(read)
    for group in groups.values():
        group.is_whole = not unread_pages
    parts = tuple(
        _part(key, group, today, are_fees_sure=roles is not None) for key, group in groups.items()
    )
    if all(part.check is BalanceCheck.RIGHT for part in parts):
        # Les soldes écrits le prouvent : aucune opération ne manque, l'image parle d'autre chose.
        unread_pages = ()
    return BankStatement(
        layout, _columns(main, found), parts, asks, asks_if_card, is_card, unread_pages
    )


def _roles_of(table: Table) -> tuple[Roles, bool]:
    """Rôles d'un tableau, et faux s'il faut demander à la personne."""
    roles = find_roles(table.titles or ("",) * table.width, table.rows)
    if is_understood(roles):
        return roles, True
    return guess_roles(table.rows, roles, has_titles=bool(table.titles))


def _fit(roles: Sequence[ColumnRole], width: int) -> Roles:
    """Autant de rôles que de colonnes."""
    return tuple(roles[:width]) + (ColumnRole.IGNORED,) * (width - len(roles))


def _columns(table: Table, roles: Roles) -> tuple[Column, ...]:
    columns = []
    for at, role in enumerate(roles):
        title = read_text(table.titles[at]) if at < len(table.titles) else ""
        texts = (read_text(row[at]) for row in table.rows if at < len(row))
        columns.append(Column(title, tuple(islice(filter(None, texts), _SAMPLES)), role))
    return tuple(columns)


def _cells(table: Table, roles: Roles, *wanted: ColumnRole) -> list[Cell]:
    columns = [at for at, role in enumerate(roles) if role in wanted]
    return [row[at] for row in table.rows for at in columns if at < len(row)]


def _read_all(
    tables: Iterable[Table], main: Table, layout: Layout, today: date
) -> list[tuple[Surroundings, Lines]]:
    """Lit tous les tableaux, avec les colonnes du principal si leurs intitulés sont les mêmes."""
    read, month_first = [], bool(layout.month_first)
    main_titles = [simple_text(str(title)) for title in main.titles]
    for table in tables:
        is_alike = [simple_text(str(title)) for title in table.titles] == main_titles
        roles = layout.roles if is_alike else find_roles(table.titles, table.rows)
        if is_understood(roles):
            around = read_surroundings(table.before, Habits(month_first=month_first))
            lines = read_lines(table, roles, month_first, around, layout.currency, today)
            read.append((around, lines))
    return read


def _gather(read: Iterable[tuple[Surroundings, Lines]]) -> Mapping[_Key, _Group]:
    """Réunit les opérations par compte et par devise."""
    groups: defaultdict[_Key, _Group] = defaultdict(_Group)
    for around, lines in read:
        keys = {(line.account, line.currency) for line in lines.lines} or {lines.usual}
        if len(keys) == 1:
            # Écrit hors du tableau, un solde ne dit pas de quel compte il parle.
            groups[next(iter(keys))].balances += [(balance, None) for balance in around.balances]
        for line in lines.lines:
            groups[line.account, line.currency].lines.append(line)
        for name, currency, balance, before in lines.balances:
            groups[name, currency].balances.append((balance, before))
        for key, count in lines.skipped.items():
            groups[key].skipped += count
        for key in keys:
            groups[key].periods += around.periods
    return groups


def _amounts_include_fees(read: Iterable[tuple[Surroundings, Lines]]) -> bool:
    """Vrai si les soldes prouvent que les frais sont déjà dans les montants."""
    right = {True: 0, False: 0}
    for group in _gather(read).values():
        if any(line.fee for line in group.lines):
            for adds_fees in right:
                verdict = _check_lines(group.lines, adds_fees)
                right[adds_fees] += verdict.check is BalanceCheck.RIGHT
    return right[False] > right[True]


def _amount(line: Line, adds_fees: bool = True) -> Decimal | None:
    amount = line.operation.amount
    return amount if amount is None or not adds_fees else amount - line.fee


def _check_lines(lines: Sequence[Line], adds_fees: bool = True) -> Verdict:
    steps = [Step(_amount(line, adds_fees), line.balance, line.operation.day) for line in lines]
    return check_each_line(steps, _seems_newest_first(lines))


def _seems_newest_first(lines: Sequence[Line]) -> bool:
    days = [line.operation.day for line in lines if line.operation.day]
    return bool(days) and days[0] > days[-1]


def _part(key: _Key, group: _Group, today: date, are_fees_sure: bool) -> StatementPart:
    """Un compte du relevé, dont chaque ligne qui parle d'un solde en est un, ou une opération."""
    part = _read_part(key, group, today, are_fees_sure)
    without = replace(group, lines=[], balances=list(group.balances))
    named = set()
    for line in group.lines:
        day, amount = line.operation.day, line.operation.amount
        if amount is None or LineDoubt.BALANCE not in line.operation.doubts:
            without.lines.append(line)
        else:
            balance = WrittenBalance(LineKind.BALANCE, amount, day)
            without.balances.append((balance, len(without.lines)))
            named.add(abs(amount))
    if not named:
        return part
    other = _read_part(key, without, today, are_fees_sure)
    if other.check is not BalanceCheck.RIGHT or other.closing is None:
        return part
    moved = sum((line.amount or Decimal(0) for line in other.operations), Decimal(0))
    # Sans ces lignes, tout tombe juste, et elles disent bien le solde de départ ou d'arrivée.
    are_balances = named <= {abs(other.closing), abs(other.closing - moved)}
    return other if are_balances else part


def _read_part(key: _Key, group: _Group, today: date, are_fees_sure: bool) -> StatementPart:
    """Range les opérations d'un compte de la plus ancienne à la plus récente, et les contrôle."""
    lines = _with_signs(group.lines)
    verdict = _check_lines(lines)
    is_newest_first = verdict.is_newest_first
    if is_newest_first is None:
        is_newest_first = _seems_newest_first(lines)
    lines = lines[::-1] if is_newest_first else lines
    days = [line.operation.day for line in lines if line.operation.day]
    opening, closing = _both_ends(group, days, is_newest_first)
    # Sans toutes les pages, le solde de la dernière ligne lue n'est peut-être pas le dernier.
    arrival = verdict.closing if group.is_whole else None
    if arrival is None and closing is not None:
        arrival = closing.amount
    amounts = [_amount(line) for line in lines]
    whole = check_both_ends(amounts, opening.amount if opening else None, arrival)
    if verdict.check is BalanceCheck.IMPOSSIBLE or not group.is_whole:
        verdict = whole
    closing_day = max(days, default=None)
    if closing is not None and closing.day and closing.amount == verdict.closing:
        closing_day = closing.day
    first_day, last_day = _known_days(days, opening, closing, group.periods, today)
    if not group.is_whole and verdict.check is not BalanceCheck.RIGHT:
        first_day = last_day = None
    # Écrits à côté des opérations, les soldes ne disent rien de la première : on demande.
    proven = {LineDoubt.NO_SIGN} if whole.check is BalanceCheck.RIGHT else set()
    if verdict.check is BalanceCheck.RIGHT:
        proven.add(LineDoubt.BALANCE)
        are_fees_sure = True
    return StatementPart(
        name=key[0],
        currency=key[1],
        operations=tuple(_in_order([_finish(line, proven, are_fees_sure) for line in lines])),
        check=verdict.check,
        gap=verdict.gap,
        closing=verdict.closing,
        closing_day=None if verdict.closing is None else closing_day,
        first_day=first_day,
        last_day=last_day,
        skipped=group.skipped,
    )


def _known_days(
    days: Sequence[date],
    opening: WrittenBalance | None,
    closing: WrittenBalance | None,
    periods: Iterable[tuple[date, date]],
    today: date,
) -> tuple[date, date] | tuple[None, None]:
    """Premier et dernier jours dont le relevé donne toutes les opérations.

    Ce sont ceux de ses opérations, sauf s'il dit lui-même commencer plus tôt ou finir plus tard :
    par sa période, ou par le jour de ses soldes.
    """
    known = [*days]
    # La plus courte : l'autre est peut-être celle des intérêts du trimestre.
    for first, last in sorted(periods, key=lambda period: period[1] - period[0]):
        around = (min(days, default=last) - first, last - max(days, default=first))
        if all(timedelta(0) <= gap <= _LONGEST_GAP for gap in around):
            known += [first, last]
            break
    edges = [closing.day] if closing and closing.day else []
    if opening and opening.day and opening.day < today:
        edges.append(opening.day + _NEXT_DAY)
    for day in edges:
        if not known or max(min(known) - day, day - max(known)) <= _LONGEST_GAP:
            known.append(day)
    # Rien n'est connu des jours à venir.
    return (min(*known, today), min(max(known), today)) if known else (None, None)


def _with_signs(lines: Sequence[Line]) -> Sequence[Line]:
    """Donne leur sens aux montants sans signe, là où le solde écrit à côté le prouve."""
    if not any(LineDoubt.NO_SIGN in line.operation.doubts for line in lines):
        return lines
    steps = [Step(line.operation.amount, line.balance) for line in lines]
    signs = find_signs(steps, _seems_newest_first(lines))
    return [_with_sign(line, sign) for line, sign in zip(lines, signs, strict=True)]


def _with_sign(line: Line, sign: int) -> Line:
    operation = line.operation
    if not sign or operation.amount is None or LineDoubt.NO_SIGN not in operation.doubts:
        return line
    doubts = tuple(doubt for doubt in operation.doubts if doubt is not LineDoubt.NO_SIGN)
    operation = replace(operation, amount=abs(operation.amount) * sign, doubts=doubts)
    return replace(line, operation=operation)


def _finish(line: Line, proven: Set[LineDoubt], are_fees_sure: bool) -> FoundOperation:
    """L'opération, ses frais compris, sans les doutes que les soldes ont levés."""
    doubts = tuple(doubt for doubt in line.operation.doubts if doubt not in proven)
    if line.fee and not are_fees_sure and LineDoubt.TWO_READINGS not in doubts:
        doubts = (*doubts, LineDoubt.TWO_READINGS)
    if not line.fee and doubts == line.operation.doubts:
        return line.operation
    return replace(line.operation, amount=_amount(line), doubts=doubts)


def _in_order(operations: Sequence[FoundOperation]) -> Iterable[FoundOperation]:
    """Trie par jour. Une opération sans jour reste derrière la précédente."""
    days, last = [], date.min
    for operation in operations:
        last = operation.day or last
        days.append(last)
    return (operations[at] for at in sorted(range(len(days)), key=days.__getitem__))


def _both_ends(
    group: _Group, days: Sequence[date], is_newest_first: bool
) -> tuple[WrittenBalance | None, WrittenBalance | None]:
    """Soldes de départ et d'arrivée, parmi ceux que le relevé écrit à part."""
    ends: dict[LineKind, list[WrittenBalance]] = {LineKind.OPENING: [], LineKind.CLOSING: []}
    # Plusieurs mois l'un sous l'autre : sans date, le premier départ et la dernière arrivée.
    for balance, before in reversed(group.balances) if is_newest_first else group.balances:
        kind = balance.kind
        if kind is LineKind.BALANCE:
            kind = _end_of(balance, before, len(group.lines), days, is_newest_first)
        if kind in ends:
            ends[kind].append(balance)
    opening = min(ends[LineKind.OPENING], key=lambda found: found.day or date.max, default=None)
    ends[LineKind.CLOSING].reverse()
    closing = max(ends[LineKind.CLOSING], key=lambda found: found.day or date.min, default=None)
    return opening, closing


def _end_of(
    balance: WrittenBalance,
    before: int | None,
    count: int,
    days: Sequence[date],
    is_newest_first: bool,
) -> LineKind:
    """« Solde au 01/12/2026 » : de départ ou d'arrivée ? Sa date le dit, sinon sa place."""
    if balance.day and days:
        if balance.day >= max(days):
            return LineKind.CLOSING
        return LineKind.OPENING if balance.day <= min(days) else LineKind.BALANCE
    if before is None or 0 < before < count:
        return LineKind.CLOSING if before is None else LineKind.BALANCE
    return LineKind.OPENING if (before == 0) is not is_newest_first else LineKind.CLOSING
