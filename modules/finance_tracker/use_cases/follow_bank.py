"""Une banque connectée : quand la relire, et ce que ses réponses changent dans le livre."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

from modules.finance_tracker.entities.bank_link import (
    BankLink,
    BankProblem,
    BankToClose,
    ShownLine,
)
from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
    Known,
    Layout,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.use_cases.known_days import OVERLAP
from modules.finance_tracker.use_cases.save_statement import (
    add_part,
    add_statement,
    compare,
    linked_account,
)
from shared.bookkeeping import PartChoice

_DAY_S = 24 * 3600
_EVERY_S = 12 * 3600
# Ce que beaucoup de banques acceptent par jour quand la personne n'est pas là.
_MOST_READS = 4
# Le service demande six heures quand cette limite est atteinte.
_PAUSES_S = {BankProblem.TOO_MANY: 6 * 3600, BankProblem.BANK_DOWN: 4 * 3600}
_NEXT_DAY = timedelta(days=1)
# Une banque choisit peut-être ses opérations d'après une autre date que celle qu'elle écrit : les
# premiers jours relus n'en ont pas toujours toutes les opérations.
_UNSURE_START = timedelta(days=3)
_ANSWERED = (Known.SAVED, Known.REFUSED)


@dataclass(frozen=True)
class Reading:
    """Ce qu'une banque a donné.

    Attributes:
        parts: Les comptes lus, un par devise. Le même deux fois si la banque le donne ainsi.
        problem: Ce qui a empêché d'en lire un, `None` si tout est là.
    """

    parts: tuple[StatementPart, ...]
    problem: BankProblem | None = None


# ─── Quand la relire ──────────────────────────────────────────────────────────


def next_read(link: BankLink, now: int) -> int:
    """Heure où la banque acceptera une lecture, 0 si elle l'accepte déjà.

    Args:
        link: La banque.
        now: Heure, en secondes depuis 1970.
    """
    # Une heure à venir vient d'une horloge remise à l'heure : elle bloquerait tout.
    recent = [at for at in link.reads if now - _DAY_S < at <= now]
    free = recent[-_MOST_READS] + _DAY_S if len(recent) >= _MOST_READS else 0
    pause = link.paused_until if link.paused_until <= now + max(_PAUSES_S.values()) else 0
    later = max(free, pause)
    return later if later > now else 0


def is_due(link: BankLink, now: int, *, has_forgotten: bool) -> bool:
    """Vrai si Iris doit relire cette banque d'elle-même.

    Args:
        link: La banque.
        now: Heure, en secondes depuis 1970.
        has_forgotten: Vrai si Iris a redémarré depuis la dernière lecture. S'il en restait à
            vérifier, il faut les relire pour les montrer.
    """
    if next_read(link, now) or link.until <= _day(now):
        return False
    last = max((at for at in link.reads if at <= now), default=0)
    return now - last >= _EVERY_S or (has_forgotten and link.settled < last)


def first_day(account: Account, today: date) -> date | None:
    """Premier jour à demander pour un compte, `None` pour tout ce que la banque donne.

    Dix jours avant le dernier qu'elle a donné sans que rien n'y attende. Un relevé plus récent n'y
    change rien : il ne dit pas ce qu'elle a ajouté depuis, et une question attend peut-être
    derrière lui.

    Args:
        account: Le compte.
        today: Date du jour.
    """
    # Un jour à venir vient d'une horloge remise à l'heure depuis.
    return min(account.bank_day, today) - OVERLAP if account.bank_day else None


def _day(moment: int) -> date:
    return datetime.fromtimestamp(moment, UTC).date()


# ─── La connexion ─────────────────────────────────────────────────────────────


def add_link(ledger: Ledger, link: BankLink) -> Ledger:
    """Retient une connexion. Celle d'une banque déjà connectée la remplace, et garde sa suite.

    L'ancienne reste à fermer. Les comptes que la personne avait laissés de côté se rangent à
    nouveau : c'est le moment de les reprendre.

    Args:
        ledger: Le livre.
        link: La nouvelle connexion.
    """
    old = same_bank(ledger, link.bank, link.country)
    if old is None:
        return replace(ledger, links=(*ledger.links, link))
    # L'ancienne pause aussi : la limite est celle de la banque, pas de la connexion.
    link = replace(
        old,
        session=link.session,
        until=link.until,
        skipped=(),
        offered_again=tuple(dict.fromkeys((*old.offered_again, *old.skipped))),
    )
    links = tuple(link if known is old else known for known in ledger.links)
    return leave(replace(ledger, links=links), {old.session: old.until})


def same_bank(ledger: Ledger, bank: str, country: str) -> BankLink | None:
    """Connexion à cette banque, `None` s'il n'y en a pas."""
    return next(
        (link for link in ledger.links if (link.bank, link.country) == (bank, country)), None
    )


def leave(ledger: Ledger, leaving: Mapping[str, date]) -> Ledger:
    """Ne suit plus des connexions, et retient qu'il faut les fermer.

    Args:
        ledger: Le livre.
        leaving: Leurs numéros, et le jour où finit l'accord de chacune.
    """
    to_close = [BankToClose(session, until) for session, until in leaving.items()]
    ledger = remove_links(ledger, leaving)
    return replace(ledger, to_close=(*ledger.to_close, *to_close))


def remove_links(ledger: Ledger, sessions: Collection[str]) -> Ledger:
    """Oublie des connexions, suivies ou à fermer. Les comptes et leurs opérations restent.

    Args:
        ledger: Le livre.
        sessions: Leurs numéros.
    """
    return replace(
        ledger,
        links=tuple(link for link in ledger.links if link.session not in sessions),
        to_close=tuple(known for known in ledger.to_close if known.session not in sessions),
    )


def list_over(ledger: Ledger, now: int) -> list[str]:
    """Connexions à fermer dont l'accord est fini : il n'y a plus rien à demander.

    Args:
        ledger: Le livre.
        now: Heure, en secondes depuis 1970.
    """
    return [known.session for known in ledger.to_close if known.until < _day(now)]


def count_reading(ledger: Ledger, session: str, now: int) -> Ledger:
    """Compte une lecture qui va partir : la banque la comptera, même si Iris s'arrête au milieu.

    Args:
        ledger: Le livre.
        session: Numéro de la connexion.
        now: Heure, en secondes depuis 1970.

    Raises:
        ValueError: Cette connexion n'existe plus.
    """
    link = _link(ledger, session)
    return _with(ledger, replace(link, reads=(*link.reads, now)[-_MOST_READS:]))


def note_failure(
    ledger: Ledger, session: str, problem: BankProblem, now: int, *, has_left: bool
) -> Ledger:
    """Retient que la dernière lecture n'a rien donné.

    Args:
        ledger: Le livre.
        session: Numéro de la connexion.
        problem: Pourquoi.
        now: Heure, en secondes depuis 1970.
        has_left: Faux si rien n'a pu être demandé : la banque n'a rien compté.

    Raises:
        ValueError: Cette connexion n'existe plus.
    """
    link = _link(ledger, session)
    if has_left:
        return _with(ledger, _paused(link, problem, now))
    return _with(ledger, replace(link, reads=link.reads[:-1]))


def _paused(link: BankLink, problem: BankProblem | None, now: int) -> BankLink:
    return replace(link, paused_until=now + _PAUSES_S[problem]) if problem in _PAUSES_S else link


# ─── Une lecture ──────────────────────────────────────────────────────────────


def add_reading(
    ledger: Ledger,
    session: str,
    reading: Reading,
    now: int,
    before: BankStatement | None = None,
) -> tuple[Ledger, BankStatement]:
    """Range ce que la banque vient de donner.

    Les opérations sûres des comptes déjà suivis s'ajoutent seules. Attendent la personne : un
    compte à ranger, une opération qui ressemble à une autre, à qui il manque quelque chose, ou que
    la banque ne donne plus. Les jours d'un compte où quelque chose attend ne deviennent connus
    qu'avec sa réponse : d'ici là, chaque lecture les redemande.

    Args:
        ledger: Le livre.
        session: Numéro de la connexion.
        reading: Ce qu'elle a donné.
        now: Heure, en secondes depuis 1970.
        before: Ce qui attendait déjà la personne.

    Returns:
        Le livre, et ce que la personne doit vérifier : aucun compte s'il ne reste rien.

    Raises:
        ValueError: Cette connexion n'existe plus.
    """
    link = _link(ledger, session)
    old = before.parts if before else ()
    shown, followed, waiting = list(link.shown), list(link.accounts), []
    given = _one_of_each(reading.parts)
    seen = [_as_it_waited(ledger, part, old) for part in given]
    for part, known in zip(given, seen, strict=True):
        part = _with_older(part, known)
        account = linked_account(ledger, part)
        if account is not None:
            followed.append(account.key)
            part = _since(part, first_day(account, _day(now)))
            part = _with_gone(ledger, part, account)
            ledger, is_settled = _add_sure(ledger, part, account, shown)
        else:
            is_settled = _is_among(link.skipped, part)
        if not is_settled:
            waiting.append(part)
    # Un compte que la banque n'a pas donné cette fois-ci : ce qui y attendait attend toujours.
    absent = [known for known in old if known not in seen]
    left = BankStatement(Layout("", ()), (), tuple(absent), session=session, read_at=now)
    waiting += (part for part, _, _ in _waiting_in(ledger, left))
    link = replace(
        _paused(link, reading.problem, now),
        read_at=now,
        settled=link.settled if waiting else now,
        accounts=tuple(dict.fromkeys(followed)),
    )
    return _with(ledger, link), replace(left, parts=tuple(waiting))


def add_answer(ledger: Ledger, statement: BankStatement, choices: Sequence[PartChoice]) -> Ledger:
    """Range ce que la personne a gardé d'une lecture.

    Une ligne refusée ne reviendra pas ; un compte refusé, pas avant un nouvel accord.

    Args:
        ledger: Le livre.
        statement: Ce qu'elle a vérifié (voir `left_to_check`).
        choices: Une par compte, dans le même ordre.

    Raises:
        ValueError: Un choix ne va pas (voir `add_statement`), ou cette connexion n'existe plus.
    """
    link = _link(ledger, statement.session)
    ledger = add_statement(ledger, statement, choices)
    followed, skipped, shown = list(link.accounts), list(link.skipped), list(link.shown)
    for part, choice in zip(statement.parts, choices, strict=True):
        account = linked_account(ledger, replace(part, currency=part.currency or choice.currency))
        if account is None:
            # Nommé, il existerait, même sans aucune ligne : la personne n'en a pas voulu.
            skipped.append((part.bank_ids[0], part.currency or ""))
            continue
        followed.append(account.key)
        shown += (ShownLine(account.key, line) for line in part.operations if not line.is_complete)
    link = replace(
        link,
        settled=max(link.settled, statement.read_at),
        accounts=tuple(dict.fromkeys(followed)),
        skipped=tuple(skipped),
        shown=tuple(shown),
    )
    return _with(ledger, link)


def count_waiting(ledger: Ledger, statement: BankStatement) -> tuple[int, int]:
    """Ce qui reste à vérifier : combien de comptes à ranger, puis d'opérations dans les autres.

    Args:
        ledger: Le livre d'aujourd'hui : un relevé a pu apporter ces opérations depuis.
        statement: Ce que `add_reading` a laissé.
    """
    waiting = list(_waiting_in(ledger, statement))
    accounts = sum(account is None for _, account, _ in waiting)
    return accounts, sum(known is not Known.SAVED for _, _, lines in waiting for _, known in lines)


def left_to_check(ledger: Ledger, statement: BankStatement) -> BankStatement:
    """Ce qu'il faut montrer à la personne : ce qui attend encore, sans ce qu'elle a déjà écarté.

    Args:
        ledger: Le livre d'aujourd'hui.
        statement: Ce que `add_reading` a laissé.
    """
    link, parts = _link(ledger, statement.session), []
    for part, account, lines in _waiting_in(ledger, statement):
        if account is None:
            part = replace(part, was_left_out=_is_among(link.offered_again, part))
        else:
            lighter = replace(part, operations=tuple(line for line, _ in lines))
            # Deux cafés pareils, dont un seul écarté : sans lui, l'autre passerait pour lui.
            if _compared(ledger, lighter, account) == lines:
                part = lighter
        parts.append(part)
    return replace(statement, parts=tuple(parts))


def _link(ledger: Ledger, session: str) -> BankLink:
    link = next((link for link in ledger.links if link.session == session), None)
    if link is None:
        raise ValueError("banque déconnectée")
    return link


def _with(ledger: Ledger, link: BankLink) -> Ledger:
    links = tuple(link if known.session == link.session else known for known in ledger.links)
    return replace(ledger, links=links)


def _one_of_each(parts: Iterable[StatementPart]) -> list[StatementPart]:
    """Un seul compte par numéro et par devise, là où la banque en donne deux."""
    same: defaultdict[tuple[str, str | None], list[StatementPart]] = defaultdict(list)
    for part in parts:
        same[_identity(part)].append(part)
    return [_together(each) for each in same.values()]


def _together(parts: Sequence[StatementPart]) -> StatementPart:
    """Le même compte, donné plusieurs fois."""
    if len(parts) == 1:
        return parts[0]
    lines: Counter[FoundOperation] = Counter()
    for part in parts:
        # Une ligne que chacun donne n'a eu lieu qu'une fois.
        lines |= Counter(part.operations)
    balances = {(part.closing, part.closing_day) for part in parts if part.closing is not None}
    # Deux soldes différents : rien ne dit lequel est celui du compte.
    closing, closing_day = balances.pop() if len(balances) == 1 else (None, None)
    return replace(
        parts[0],
        operations=_by_day(lines.elements()),
        closing=closing,
        closing_day=closing_day,
        first_day=min((part.first_day for part in parts if part.first_day), default=None),
        skipped=max(part.skipped for part in parts),
    )


def _by_day(lines: Iterable[FoundOperation]) -> tuple[FoundOperation, ...]:
    """De la plus ancienne à la plus récente, sans date à la fin."""
    return tuple(sorted(lines, key=lambda line: line.day or date.max))


def _identity(part: StatementPart) -> tuple[str, str | None]:
    """Ce qui distingue un compte de la banque d'un autre : sa première empreinte et sa devise."""
    return part.bank_ids[0], part.currency


def _as_it_waited(
    ledger: Ledger, part: StatementPart, old: Sequence[StatementPart]
) -> StatementPart | None:
    """Ce compte tel qu'il attendait déjà, `None` s'il n'attendait pas.

    Sous une nouvelle empreinte, l'ancienne ne suffit pas à le prouver : une carte porte aussi celle
    du compte qu'elle débite (voir `linked_account`). Il faut encore que le compte soit déjà suivi
    sous l'ancienne, ou que les deux lectures se ressemblent.
    """
    for known in old:
        if _identity(known) == _identity(part):
            return known
    account = linked_account(ledger, part)
    for known in old:
        if known.currency != part.currency or known.bank_ids[0] not in part.bank_ids:
            continue
        is_followed = account is not None and account.bank_id == known.bank_ids[0]
        if is_followed or _is_alike(known, part):
            return known
    return None


def _is_alike(before: StatementPart, part: StatementPart) -> bool:
    """Vrai si deux lectures ont le même solde, ou la plupart de leurs opérations en commun."""
    # Un solde nul ne prouverait rien.
    if part.closing and part.closing == before.closing:
        return True
    given = {(line.day, line.amount) for line in part.operations}
    first = part.first_day or date.max
    again = [
        (line.day, line.amount) in given
        for line in before.operations
        if line.day and line.day >= first
    ]
    return sum(again) * 2 > len(again)


def _is_among(accounts: Collection[tuple[str, str]], part: StatementPart) -> bool:
    """Vrai si c'est l'un de ces comptes : une empreinte et une devise pour chacun."""
    return any((mark, part.currency or "") in accounts for mark in part.bank_ids)


def _with_older(part: StatementPart, old: StatementPart | None) -> StatementPart:
    """Ce compte, et les lignes plus anciennes qui y attendaient déjà.

    La banque donne tout l'historique pendant une heure, puis seulement les derniers mois.
    """
    if old is None or old.first_day is None or old.last_day is None or part.first_day is None:
        return part
    first, given = part.first_day, set(part.operations)
    older = (
        line for line in old.operations if (line.day < first if line.day else line not in given)
    )
    lines = _by_day((*older, *part.operations))
    if old.last_day >= first - _NEXT_DAY:
        first = min(first, old.first_day)
    return replace(part, operations=lines, first_day=first)


def _since(part: StatementPart, day: date | None) -> StatementPart:
    """Ce compte à partir de ce jour : avant, Iris connaît déjà tout."""
    if day is None:
        return part
    lines = tuple(line for line in part.operations if line.day is None or line.day >= day)
    return replace(part, operations=lines, first_day=max(day, part.first_day or day))


def _with_gone(ledger: Ledger, part: StatementPart, account: Account) -> StatementPart:
    """Ce compte, et les opérations d'Iris que la banque ne donne plus : corrigées, ou annulées.

    Elle choisit peut-être ce qu'elle redonne d'après la date d'achat, et non celle du débit. Un
    achat plus ancien que les jours relus ne manque donc que si elle en redonne un aussi ancien.
    S'il en manque plus qu'elle n'en redonne, c'est sans doute sa réponse qui n'est pas entière.
    """
    if part.is_partial or part.first_day is None or part.last_day is None:
        return part
    matches = compare(ledger, part, account.key)
    given = {match.operation for match in matches}
    start = part.first_day + _UNSURE_START
    oldest = min([start, *(_purchase_day(line) for line in part.operations)])
    gone = [
        FoundOperation(
            *(line.day, line.label, line.amount, (LineDoubt.GONE,), line.reference),
            other_day=line.other_day,
        )
        for line in ledger.operations
        if line.account == account.key
        and line.is_from_bank
        and line.key not in given
        and start <= line.day <= part.last_day
        and oldest <= _purchase_day(line)
    ]
    if len(gone) > max(1, sum(match.known is Known.SAVED for match in matches)):
        return part
    return replace(part, operations=_by_day((*part.operations, *gone)))


def _purchase_day(line: FoundOperation | Operation) -> date:
    """Jour de l'achat, ou celui du débit si la banque ne dit que lui."""
    return min(line.day or date.max, line.other_day or date.max)


def _add_sure(
    ledger: Ledger, part: StatementPart, account: Account, shown: list[ShownLine]
) -> tuple[Ledger, bool]:
    """Ajoute à un compte suivi ce qui est sûrement nouveau.

    Args:
        ledger: Le livre.
        part: Ce que la banque a donné de ce compte.
        account: Le compte.
        shown: Lignes que la personne a déjà vues. Celles de ce compte en sont retirées.

    Returns:
        Le livre, et vrai si rien n'y attend la personne : ces jours sont alors connus.
    """
    sure, is_settled = {}, True
    for rank, (line, known) in enumerate(_compared(ledger, part, account)):
        if known in _ANSWERED or _was_shown(line, account, shown):
            continue
        if known is Known.NEW and line.day and line.amount is not None and not line.doubts:
            sure[rank] = line.amount
        else:
            is_settled = False
    choice = PartChoice(account.key, "", account.currency, sure)
    dated = part if is_settled else replace(part, first_day=None)
    return add_part(ledger, dated, choice, is_answer=False), is_settled


def _waiting_in(
    ledger: Ledger, statement: BankStatement
) -> Iterator[tuple[StatementPart, Account | None, list[tuple[FoundOperation, Known]]]]:
    """Les comptes où quelque chose attend encore.

    Args:
        ledger: Le livre d'aujourd'hui.
        statement: Ce que `add_reading` a laissé.

    Yields:
        Un compte de la banque, celui d'Iris (`None` s'il faut le ranger), et ses lignes sans celles
        que la personne a déjà écartées ou vues.
    """
    link = _link(ledger, statement.session)
    shown = list(link.shown)
    for part in statement.parts:
        account = linked_account(ledger, part)
        if account is None:
            if not _is_among(link.skipped, part):
                yield part, None, []
            continue
        lines: list[tuple[FoundOperation, Known]] = [
            (line, known)
            for line, known in _compared(ledger, part, account)
            if known is not Known.REFUSED and not _was_shown(line, account, shown)
        ]
        if any(known is not Known.SAVED for _, known in lines):
            yield part, account, lines


def _compared(
    ledger: Ledger, part: StatementPart, account: Account
) -> list[tuple[FoundOperation, Known]]:
    """Chaque ligne de ce compte, et ce qu'Iris en sait."""
    matches = compare(ledger, part, account.key)
    return [(line, match.known) for line, match in zip(part.operations, matches, strict=True)]


def _was_shown(line: FoundOperation, account: Account, shown: list[ShownLine]) -> bool:
    """Vrai si la personne a déjà vu cette ligne, qui ne peut pas être gardée.

    Elle est alors retirée de `shown` : une deuxième ligne pareille est nouvelle.
    """
    if line.is_complete or (seen := ShownLine(account.key, line)) not in shown:
        return False
    shown.remove(seen)
    return True
