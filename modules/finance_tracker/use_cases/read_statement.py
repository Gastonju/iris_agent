"""Retrouve les opérations du relevé de n'importe quelle banque, sans en connaître aucune.

Le tableau se reconnaît à ses intitulés, son contenu confirme le rôle de chaque colonne, et les
soldes, quand le relevé les donne, prouvent au centime que rien ne manque. Rien n'est enregistré
ici : la personne vérifie avant.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import chain, islice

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
from modules.finance_tracker.use_cases.account_titles import name_accounts, titles_in
from modules.finance_tracker.use_cases.card_details import with_card_details, without_their_total
from modules.finance_tracker.use_cases.check_balance import (
    Step,
    check_both_ends,
    check_each_line,
    count_links,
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
    may_be_purchases,
    owed_balance,
    seem_purchases,
    turn_around,
    with_owed_balance,
)
from modules.finance_tracker.use_cases.find_sides import choose_sides, side_said_in
from modules.finance_tracker.use_cases.find_tables import Table, find_tables
from modules.finance_tracker.use_cases.guess_columns import (
    guess_roles,
    ways_to_read_sums,
    with_hidden_balance,
)
from modules.finance_tracker.use_cases.operation_states import is_section_not_done
from modules.finance_tracker.use_cases.read_lines import (
    Line,
    Lines,
    asks_sign,
    read_lines,
    with_doubt,
    with_sign,
)
from modules.finance_tracker.use_cases.read_surroundings import (
    LineKind,
    Surroundings,
    WrittenBalance,
    read_surroundings,
)
from modules.finance_tracker.use_cases.statement_cells import read_text, tidy
from shared.table_cells import Cell, Habits, simple_text

_SAMPLES = 3
# Assez de libellés du même avis pour dire laquelle de deux colonnes est ce qui sort.
_LEAST_VOTES = 4
_MOST_VOTES = 0.85
_SUMS = (ColumnRole.AMOUNT, ColumnRole.DEBIT, ColumnRole.CREDIT, ColumnRole.BALANCE)
# Un trimestre sans aucune opération se peut. « Taux du 01/01 au 31/12 » parle d'autre chose.
_LONGEST_GAP = timedelta(days=100)
_NEXT_DAY = timedelta(days=1)
# Celles de « 1,234 », là où la virgule précède les décimales. Ailleurs, c'est mille fois plus.
_DECIMALS = 3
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
            dit l'inverse. Sans preuve du contraire dans le relevé, sa réponse l'emporte.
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
    if not is_sure and (proven := _proven_roles(tables, main, layout, today)):
        found, is_sure = proven, True
        layout = replace(layout, roles=found)
    if not (is_sure and is_understood(found)):
        return BankStatement(layout, _columns(main, found), ())
    alike = [table for table in tables if _plain_titles(table) == _plain_titles(main)]
    days, sums = _cells(alike, found, ColumnRole.DAY), _cells(alike, found, *_SUMS)
    month_first, asks = find_day_order(days, sums, today, layout.month_first, month_first)
    layout = replace(layout, month_first=month_first)
    read = _read_all(tables, main, layout, today)
    # Une disposition retenue ne prouve rien : son relevé n'avait peut-être ni frais, ni voyage.
    for role in _maybe_misread(read) if roles is None and ColumnRole.BALANCE in found else ():
        others = tuple(ColumnRole.IGNORED if each is role else each for each in found)
        without = _read_all(tables, main, replace(layout, roles=others), today)
        if _count_links(without) > _count_links(read):
            found, layout, read = others, replace(layout, roles=others), without
    read = with_card_details([(around, _with_proven_signs(lines)) for around, lines in read])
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
        _part_or_debt(key, group, today, are_fees_sure=roles is not None)
        for key, group in groups.items()
    )
    is_proven = all(part.check is BalanceCheck.RIGHT for part in parts)
    return BankStatement(
        layout,
        _columns(main, found),
        parts,
        asks_day_order=asks,
        asks_if_card=asks_if_card,
        is_card=is_card,
        may_be_card=not (asks_if_card or is_proven) and may_be_purchases(lines),
        # Des soldes justes le prouvent : aucune opération ne manque, l'image parle d'autre chose.
        unread_pages=() if is_proven else unread_pages,
    )


def _roles_of(table: Table) -> tuple[Roles, bool]:
    """Rôles d'un tableau, et faux s'il faut demander à la personne."""
    roles = find_roles(table.titles or ("",) * table.width, table.rows)
    is_sure = is_understood(roles)
    if not is_sure:
        roles, is_sure = guess_roles(table.rows, roles, has_titles=bool(table.titles))
    return with_hidden_balance(table.rows, roles), is_sure


def _proven_roles(
    tables: Sequence[Table], main: Table, layout: Layout, today: date
) -> Roles | None:
    """Rôles que les soldes prouvent, ou que presque tous les libellés disent, `None` sinon."""
    if ColumnRole.DAY not in layout.roles:
        return None
    guessed, others = layout.roles, [*ways_to_read_sums(main.rows, layout.roles)]
    ways = [
        (roles, _read_all(tables, main, replace(layout, roles=roles), today))
        for roles in dict.fromkeys((guessed, *others) if is_understood(guessed) else others)
    ]
    checks = [_checks(read, today) for _, read in ways]
    right = [
        roles
        for (roles, _), found in zip(ways, checks, strict=True)
        if found == {BalanceCheck.RIGHT}
    ]
    if len(right) == 1:
        return right[0]
    said = [
        roles
        for (roles, read), found in zip(ways, checks, strict=True)
        if not right
        and roles in others
        and BalanceCheck.WRONG not in found
        and _agrees_with_words(read)
    ]
    return said[0] if len(said) == 1 else None


def _checks(read: Iterable[tuple[Surroundings, Lines]], today: date) -> set[BalanceCheck]:
    """Ce que disent les soldes de tous les comptes."""
    return {
        _part_or_debt(key, group, today, are_fees_sure=False).check
        for key, group in _gather(read).items()
    }


def _agrees_with_words(read: Iterable[tuple[Surroundings, Lines]]) -> bool:
    """Vrai si le sens de presque chaque montant est celui que dit son libellé."""
    votes = [_vote_of(line) for _, lines in read for line in lines.lines]
    return votes.count(1) >= _LEAST_VOTES and votes.count(1) > _MOST_VOTES * (
        votes.count(1) + votes.count(-1)
    )


def _vote_of(line: Line) -> int:
    """1 si le libellé dit le même sens que le montant, -1 s'il dit l'inverse, 0 s'il se tait."""
    amount = line.operation.amount
    if not amount:
        return 0
    return side_said_in(line.operation.label) * (1 if amount > 0 else -1)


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


def _cells(tables: Iterable[Table], roles: Roles, *wanted: ColumnRole) -> list[Cell]:
    columns = [at for at, role in enumerate(roles) if role in wanted]
    rows = chain.from_iterable(table.rows for table in tables)
    return [row[at] for row in rows for at in columns if at < len(row)]


def _plain_titles(table: Table) -> list[str]:
    return [simple_text(str(title)) for title in table.titles]


def _read_all(
    tables: Sequence[Table], main: Table, layout: Layout, today: date
) -> list[tuple[Surroundings, Lines]]:
    """Lit tous les tableaux, avec les colonnes du principal si leurs intitulés sont les mêmes."""
    read, month_first = [], bool(layout.month_first)
    main_titles = _plain_titles(main)
    texts = [read_surroundings(table.before, Habits(month_first=month_first)) for table in tables]
    names = name_accounts(
        [around.name for around in texts], [titles_in(table.before) for table in tables]
    )
    for table, text, name in zip(tables, texts, names, strict=True):
        is_alike = _plain_titles(table) == main_titles
        roles = layout.roles if is_alike else find_roles(table.titles, table.rows)
        if is_understood(roles):
            around = replace(text, name=name)
            lines = read_lines(table, roles, month_first, around, layout.currency, today)
            if table is not main and is_section_not_done(table.heading):
                # « Reverted from May 1 », « Opérations à venir » : elles n'ont pas eu lieu.
                skipped = Counter((line.account, line.currency) for line in lines.lines)
                lines = replace(lines, lines=(), balances=(), skipped=skipped)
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


def _maybe_misread(read: Iterable[tuple[Surroundings, Lines]]) -> Iterator[ColumnRole]:
    """Les frais, peut-être déjà dans les montants, et la devise, peut-être celle des achats.

    Les soldes le diront : sans cette colonne, ils se suivent.
    """
    lines = [line for _, lines in read for line in lines.lines]
    if any(line.fee for line in lines):
        yield ColumnRole.FEE
    if len({line.currency for line in lines}) > 1:
        yield ColumnRole.CURRENCY


def _count_links(read: Iterable[tuple[Surroundings, Lines]]) -> int:
    """Nombre de soldes qui découlent du précédent, compte par compte."""
    return sum(count_links(_steps(_with_signs(group.lines))) for group in _gather(read).values())


def _amount(line: Line) -> Decimal | None:
    amount = line.operation.amount
    return None if amount is None else amount - line.fee


def _steps(lines: Sequence[Line]) -> Sequence[Step]:
    return [Step(_amount(line), line.balance, line.operation.day) for line in lines]


def _seems_newest_first(lines: Sequence[Line]) -> bool:
    days = [line.operation.day for line in lines if line.operation.day]
    return bool(days) and days[0] > days[-1]


def _part_or_debt(key: _Key, group: _Group, today: date, are_fees_sure: bool) -> StatementPart:
    """Un compte du relevé, ou une carte, dont le solde monte à chaque achat : c'est une dette."""
    part = _part(key, group, today, are_fees_sure)
    goes_out = [(line.operation.amount or 0) < 0 for line in group.lines]
    # Dans la comptabilité d'une entreprise, c'est l'inverse : le débit de sa banque y entre.
    if part.check is not BalanceCheck.WRONG or 2 * sum(goes_out) <= len(goes_out):
        return part
    lines = list(map(with_owed_balance, group.lines))
    balances = [(owed_balance(balance), before) for balance, before in group.balances]
    debt = _part(key, replace(group, lines=lines, balances=balances), today, are_fees_sure)
    return debt if debt.check is BalanceCheck.RIGHT else part


def _part(key: _Key, group: _Group, today: date, are_fees_sure: bool) -> StatementPart:
    """Un compte du relevé, dont chaque ligne qui parle d'un solde en est un, ou une opération."""
    group = replace(group, lines=without_their_total(group.lines))
    part = _read_part(key, group, today, are_fees_sure)
    if any(LineDoubt.NO_SIGN in operation.doubts for operation in part.operations):
        said = replace(group, lines=without_their_total(_with_said_sides(group.lines, part)))
        other = _read_part(key, said, today, are_fees_sure)
        if part.check is not BalanceCheck.RIGHT or other.check is BalanceCheck.RIGHT:
            group, part = said, other
    lines: list[Line] = []
    found: list[tuple[WrittenBalance, int | None]] = []
    for line in group.lines:
        day, amount = line.operation.day, line.operation.amount
        if amount is None or LineDoubt.BALANCE not in line.operation.doubts:
            lines.append(line)
        else:
            found.append((WrittenBalance(LineKind.BALANCE, amount, day), len(lines)))
    if part.check is BalanceCheck.WRONG:
        # « Total des frais : 1,08 », sous le solde final : sans jour, ce n'est pas une opération.
        dated = [line for line in group.lines if line.operation.day is not None]
        other = _read_part(key, replace(group, lines=dated), today, are_fees_sure)
        if other.check is BalanceCheck.RIGHT:
            return other
    # Un solde dit où le compte commence ou finit. Un total ne dit rien : il s'oublie.
    for balances in ([*group.balances, *found], group.balances) if found else ():
        without = replace(group, lines=lines, balances=balances)
        other = _read_part(key, without, today, are_fees_sure)
        if other.check is BalanceCheck.RIGHT and (
            # Faux au centime près avec ces lignes, juste sans elles.
            part.check is BalanceCheck.WRONG
            or _are_both_ends(other, {abs(balance.amount) for balance, _ in found})
        ):
            return other
    return part


def _with_said_sides(lines: Sequence[Line], part: StatementPart) -> list[Line]:
    """Donne leur sens aux montants sans signe : les mots le disent, les soldes le prouvent.

    Sans cette preuve, la personne vérifie ce que disent les mots.

    Args:
        lines: Les lignes d'un compte.
        part: Ce qui en a été lu sans connaître ces sens.
    """
    unsaid = [line for line in lines if asks_sign(line)]
    amounts = [abs(line.operation.amount or Decimal(0)) for line in unsaid]
    known = [line for line in lines if not asks_sign(line)]
    # Une dette vue par la banque : les soldes y prouvent l'inverse de ce que disent les mots.
    votes = [_vote_of(line) for line in known]
    are_words_right = sum(votes) >= 0
    said = [
        side_said_in(line.operation.label) if are_words_right and not line.contradicts_itself else 0
        for line in unsaid
    ]
    sides: Sequence[int] = ()
    if part.opening is not None and part.closing is not None and not part.uncounted:
        moved = part.closing - part.opening - _total(map(_amount, known))
        sides = choose_sides(amounts, said, moved)
    # Le solde écrit à côté de chaque opération ne dit rien de la plus ancienne. Si les mots ont
    # raison partout ailleurs, ils ont raison pour elle.
    is_proven = part.check is BalanceCheck.RIGHT and -1 not in votes
    are_trusted = is_proven and votes.count(1) >= _LEAST_VOTES
    found = iter(zip(said, sides or [0] * len(said), strict=True))
    signed = []
    for line in lines:
        if asks_sign(line):
            word, side = next(found)
            line = with_sign(line, side or word)
            if not (side or are_trusted or asks_sign(line)):
                line = with_doubt(line, LineDoubt.ONLY_WORDS)
        signed.append(line)
    return signed


def _are_both_ends(part: StatementPart, sums: Set[Decimal]) -> bool:
    """Vrai si ces sommes ne sont que le solde de départ ou d'arrivée d'un compte."""
    closing = part.closing or Decimal(0)
    moved = _total(line.amount for line in part.operations) - part.uncounted
    return sums <= {abs(closing), abs(closing - moved)}


def _total(amounts: Iterable[Decimal | None]) -> Decimal:
    return sum((amount for amount in amounts if amount is not None), Decimal(0))


def _read_part(key: _Key, group: _Group, today: date, are_fees_sure: bool) -> StatementPart:
    """Range les opérations d'un compte de la plus ancienne à la plus récente, et les contrôle."""
    # Le solde d'un jour à venir n'est qu'une prévision.
    lines = [
        replace(line, balance=None) if _is_later(line.operation.day, today) else line
        for line in _with_signs(group.lines)
    ]
    verdict = check_each_line(_steps(lines), _seems_newest_first(lines))
    is_newest_first = verdict.is_newest_first
    if is_newest_first is None:
        is_newest_first = _seems_newest_first(lines)
    lines = lines[::-1] if is_newest_first else lines
    # Rang des opérations que le solde d'arrivée compte : jamais celles des jours à venir.
    counted = [at for at, line in enumerate(lines) if not _is_later(line.operation.day, today)]
    days = [day for at in counted if (day := lines[at].operation.day)]
    opening, closing = _both_ends(group, days, is_newest_first, today)
    # Sans toutes les pages, le solde de la dernière ligne lue n'est peut-être pas le dernier.
    arrival = verdict.closing if group.is_whole else None
    with_balance = [at for at in counted if lines[at].balance is not None]
    if arrival is None and closing is not None:
        arrival = closing.amount
        if _is_later(closing.day, today):
            # « Solde final au 31/12 », lu le 29 : la banque y compte tout ce qu'elle a écrit.
            counted = list(range(len(lines)))
    elif with_balance:
        # Les plus récentes n'y sont pas encore comptées : leur banque n'a pas écrit leur solde.
        counted = [at for at in counted if at <= with_balance[-1]]
        if arrival is None and group.is_whole:
            arrival = lines[with_balance[-1]].balance
    amounts = [_amount(lines[at]) for at in counted]
    whole = check_both_ends(amounts, opening.amount if opening else None, arrival)
    is_sure = closing is not None and closing.amount == arrival
    # Écrit juste au-dessus de la première opération, le solde de départ suffit.
    is_sure |= any(found is opening and before is not None for found, before in group.balances)
    # Seule sa place, en bas du tableau, dit qu'un « Solde » sans jour est celui de départ.
    is_sure &= opening is not None and (opening.kind is LineKind.OPENING or opening.day is not None)
    if (
        verdict.check is BalanceCheck.IMPOSSIBLE
        or not group.is_whole
        or (is_sure and whole.check is BalanceCheck.WRONG)
    ):
        verdict = whole
    closing_day = max((day for at in counted if (day := lines[at].operation.day)), default=None)
    if closing is not None and closing.day and closing.amount == verdict.closing:
        closing_day = min(closing.day, today)
    first_day, last_day = _known_days(days, opening, closing, group.periods, today)
    if not group.is_whole and verdict.check is not BalanceCheck.RIGHT:
        first_day = last_day = None
    # Écrits à côté des opérations, les soldes ne disent rien de la première : on demande.
    proven = {LineDoubt.NO_SIGN} if whole.check is BalanceCheck.RIGHT else set()
    if verdict.check is BalanceCheck.RIGHT:
        proven |= {LineDoubt.BALANCE, LineDoubt.STATUS, LineDoubt.TOO_WIDE}
        proven.add(LineDoubt.TWO_READINGS)
        are_fees_sure = True
    return StatementPart(
        name=key[0],
        currency=key[1],
        operations=tuple(
            _in_order(
                [
                    _finish(line, proven if at in counted else set(), are_fees_sure)
                    for at, line in enumerate(lines)
                ]
            )
        ),
        check=verdict.check,
        gap=verdict.gap,
        closing=verdict.closing,
        closing_day=None if verdict.closing is None else closing_day,
        first_day=first_day,
        last_day=last_day,
        skipped=group.skipped,
        uncounted=_total(map(_amount, lines)) - _total(amounts),
        opening=opening.amount if opening else None,
    )


def _is_later(day: date | None, today: date) -> bool:
    return day is not None and day > today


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


def _with_proven_signs(lines: Lines) -> Lines:
    """Le même tableau, où les soldes ont dit le sens de l'argent, compte par compte."""
    ranks: defaultdict[_Key, list[int]] = defaultdict(list)
    for at, line in enumerate(lines.lines):
        ranks[line.account, line.currency].append(at)
    found = list(lines.lines)
    for account in ranks.values():
        for at, line in zip(account, _with_signs([found[at] for at in account]), strict=True):
            found[at] = line
    return replace(lines, lines=tuple(found))


def _with_signs(lines: Sequence[Line]) -> Sequence[Line]:
    """Donne leur sens aux montants sans signe, là où le solde écrit à côté le prouve."""
    if not any(LineDoubt.NO_SIGN in line.operation.doubts for line in lines):
        return lines
    steps = [Step(line.operation.amount, line.balance) for line in lines]
    signs = find_signs(steps, _seems_newest_first(lines))
    return [with_sign(line, sign) for line, sign in zip(lines, signs, strict=True)]


def _finish(line: Line, proven: Set[LineDoubt], are_fees_sure: bool) -> FoundOperation:
    """L'opération, ses frais compris, sans les doutes que les soldes ont levés."""
    read, other = line.operation.amount, None
    doubts = tuple(doubt for doubt in line.operation.doubts if doubt not in proven)
    if read is not None and LineDoubt.TWO_READINGS in doubts:
        is_small = read.as_tuple().exponent == -_DECIMALS
        other = read.scaleb(_DECIMALS if is_small else -_DECIMALS) - line.fee
    elif read is not None and line.fee and not are_fees_sure:
        doubts, other = (*doubts, LineDoubt.FEES), read
    if not line.fee and other is None and doubts == line.operation.doubts:
        return line.operation
    return replace(line.operation, amount=_amount(line), doubts=doubts, other=other)


def _in_order(operations: Sequence[FoundOperation]) -> Iterable[FoundOperation]:
    """Trie par jour. Une opération sans jour reste derrière la précédente."""
    days, last = [], date.min
    for operation in operations:
        last = operation.day or last
        days.append(last)
    return (operations[at] for at in sorted(range(len(days)), key=days.__getitem__))


def _both_ends(
    group: _Group, days: Sequence[date], is_newest_first: bool, today: date
) -> tuple[WrittenBalance | None, WrittenBalance | None]:
    """Soldes de départ et d'arrivée, parmi ceux que le relevé écrit à part.

    Celui d'un jour à venir est sans doute une prévision, et un solde dit avec des mots inconnus
    celui d'un autre compte : les autres passent avant.
    """
    ends: dict[LineKind, list[WrittenBalance]] = {LineKind.OPENING: [], LineKind.CLOSING: []}
    # Plusieurs mois l'un sous l'autre : sans date, le premier départ et la dernière arrivée.
    for balance, before in reversed(group.balances) if is_newest_first else group.balances:
        kind = balance.kind
        if kind is LineKind.BALANCE:
            kind = _end_of(balance, before, len(group.lines), days, is_newest_first)
        if kind in ends:
            ends[kind].append(balance)
    ends[LineKind.CLOSING].reverse()

    def doubt(found: WrittenBalance) -> tuple[bool, bool]:
        return _is_later(found.day, today), not found.is_plain

    opening = min(
        ends[LineKind.OPENING],
        key=lambda found: (doubt(found), found.day or date.max),
        default=None,
    )
    closing = min(
        ends[LineKind.CLOSING],
        key=lambda found: (doubt(found), date.max - (found.day or date.min)),
        default=None,
    )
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
