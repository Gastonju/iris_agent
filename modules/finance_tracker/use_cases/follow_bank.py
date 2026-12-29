"""Une banque connectée : quand la relire, et ce que ses réponses changent dans le livre."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from modules.finance_tracker.entities.bank_link import BankLink, BankProblem
from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
    Known,
    Layout,
    StatementPart,
)
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.use_cases.match_operations import match_operations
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
# La banque ajoute ou corrige parfois une opération quelques jours après.
_OVERLAP = timedelta(days=10)


@dataclass(frozen=True)
class Reading:
    """Ce qu'une banque a donné.

    Attributes:
        parts: Les comptes lus, un par devise.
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


def first_day(link: BankLink) -> date | None:
    """Premier jour à demander, `None` pour tout ce que la banque donne."""
    return _day(link.settled) - _OVERLAP if link.settled else None


def _day(moment: int) -> date:
    return datetime.fromtimestamp(moment, UTC).date()


# ─── La connexion ─────────────────────────────────────────────────────────────


def add_link(ledger: Ledger, link: BankLink) -> Ledger:
    """Retient une connexion. Celle d'une banque déjà connectée la remplace, et garde sa suite.

    Args:
        ledger: Le livre.
        link: La nouvelle connexion.
    """
    old = same_bank(ledger, link.bank, link.country)
    if old is None:
        return replace(ledger, links=(*ledger.links, link))
    # L'ancienne pause aussi : la limite est celle de la banque, pas de la connexion.
    link = replace(old, session=link.session, until=link.until)
    return replace(ledger, links=tuple(link if known is old else known for known in ledger.links))


def same_bank(ledger: Ledger, bank: str, country: str) -> BankLink | None:
    """Connexion à cette banque, `None` s'il n'y en a pas."""
    return next(
        (link for link in ledger.links if (link.bank, link.country) == (bank, country)), None
    )


def remove_links(ledger: Ledger, sessions: Sequence[str]) -> Ledger:
    """Oublie des connexions. Les comptes et leurs opérations restent.

    Args:
        ledger: Le livre.
        sessions: Leurs numéros.
    """
    links = tuple(link for link in ledger.links if link.session not in sessions)
    return replace(ledger, links=links, refused=ledger.refused if links else ())


def note_problem(ledger: Ledger, session: str, problem: BankProblem, now: int) -> Ledger:
    """Retient une lecture qui n'a rien donné, pour ne pas trop en demander.

    Args:
        ledger: Le livre.
        session: Numéro de la connexion.
        problem: Pourquoi.
        now: Heure, en secondes depuis 1970.
    """
    if problem in (BankProblem.UNREACHABLE, BankProblem.NOT_ALLOWED):
        # La demande n'est pas arrivée jusqu'à la banque.
        return ledger
    return _with(ledger, _counted(_link(ledger, session), now, problem))


def _counted(link: BankLink, now: int, problem: BankProblem | None) -> BankLink:
    pause = now + _PAUSES_S[problem] if problem in _PAUSES_S else link.paused_until
    return replace(link, reads=(*link.reads, now)[-_MOST_READS:], paused_until=pause)


# ─── Une lecture ──────────────────────────────────────────────────────────────


def add_reading(
    ledger: Ledger, session: str, reading: Reading, now: int
) -> tuple[Ledger, BankStatement]:
    """Range ce que la banque vient de donner.

    Les opérations sûres des comptes déjà suivis s'ajoutent seules. Attendent la personne : toutes
    celles d'une première lecture, un compte inconnu, une opération qui ressemble à une autre, ou à
    qui il manque quelque chose.

    Args:
        ledger: Le livre.
        session: Numéro de la connexion.
        reading: Ce qu'elle a donné.
        now: Heure, en secondes depuis 1970.

    Returns:
        Le livre, et ce que la personne doit vérifier : aucun compte s'il ne reste rien.

    Raises:
        ValueError: Cette connexion n'existe plus.
    """
    link = _link(ledger, session)
    since, waiting = first_day(link), []
    for part in reading.parts:
        account = linked_account(ledger, part)
        if account is None:
            if not set(link.skipped) & set(part.bank_ids):
                waiting.append(part)
            continue
        if since:
            ledger, part = _from(ledger, part, account, since)
        part, sure = _sort(ledger, part, account)
        kept = sure if since else {}
        ledger = add_part(ledger, part, PartChoice(account.key, "", account.currency, kept))
        if _unsaved(ledger, part, account):
            waiting.append(part)
    # Des jours trop anciens pour la banque ne reviendront pas en insistant.
    is_whole = reading.problem in (None, BankProblem.PERIOD)
    is_settled = is_whole and not waiting
    link = _counted(link, now, reading.problem)
    link = replace(link, read_at=now, settled=now if is_settled else link.settled)
    left = BankStatement(
        Layout("", ()), (), tuple(waiting), session=session, read_at=now if is_whole else 0
    )
    return _with(ledger, link), left


def add_answer(ledger: Ledger, statement: BankStatement, choices: Sequence[PartChoice]) -> Ledger:
    """Range ce que la personne a gardé d'une lecture. Ce qu'elle a refusé ne reviendra pas.

    Args:
        ledger: Le livre.
        statement: Ce qu'elle a vérifié (voir `add_reading`).
        choices: Une par compte, dans le même ordre.

    Raises:
        ValueError: Un choix ne va pas (voir `add_statement`), ou cette connexion n'existe plus.
    """
    link = _link(ledger, statement.session)
    ledger = add_statement(ledger, statement, choices)
    refused: list[Operation] = []
    skipped: list[str] = []
    for part in statement.parts:
        account = linked_account(ledger, part)
        if account is None:
            skipped.append(part.bank_ids[0])
        else:
            lines = _unsaved(ledger, part, account)
            refused += filter(None, (_operation(line, account) for line in lines))
    link = replace(
        link,
        settled=max(link.settled, statement.read_at),
        skipped=(*link.skipped, *skipped),
    )
    return _with(replace(ledger, refused=(*ledger.refused, *refused)), link)


def count_waiting(ledger: Ledger, statement: BankStatement) -> tuple[int, int]:
    """Ce qui reste à vérifier : combien de comptes à ranger, puis d'opérations dans les autres.

    Args:
        ledger: Le livre d'aujourd'hui : un relevé a pu apporter ces opérations depuis.
        statement: Ce que `add_reading` a laissé.
    """
    accounts = lines = 0
    for part in statement.parts:
        account = linked_account(ledger, part)
        if account is None:
            accounts += 1
        else:
            lines += len(_unsaved(ledger, part, account))
    return accounts, lines


def _link(ledger: Ledger, session: str) -> BankLink:
    link = next((link for link in ledger.links if link.session == session), None)
    if link is None:
        raise ValueError("banque déconnectée")
    return link


def _with(ledger: Ledger, link: BankLink) -> Ledger:
    links = tuple(link if known.session == link.session else known for known in ledger.links)
    return replace(ledger, links=links)


def _from(
    ledger: Ledger, part: StatementPart, account: Account, since: date
) -> tuple[Ledger, StatementPart]:
    """Oublie ce qui est d'avant ce jour : les opérations relues, et celles déjà refusées."""
    lines = tuple(line for line in part.operations if line.day is None or line.day >= since)
    refused = tuple(
        line for line in ledger.refused if line.account != account.key or line.day >= since
    )
    return replace(ledger, refused=refused), replace(part, operations=lines)


def _sort(
    ledger: Ledger, part: StatementPart, account: Account
) -> tuple[StatementPart, dict[int, Decimal]]:
    """Retire les lignes déjà refusées, et trouve celles qui sont sûrement nouvelles."""
    saved = [line for line in ledger.operations if line.account == account.key]
    refused = {line.key: line for line in ledger.refused if line.account == account.key}
    matches = match_operations([*saved, *refused.values()], part.operations)
    left: list[FoundOperation] = []
    sure: dict[int, Decimal] = {}
    for line, match in zip(part.operations, matches, strict=True):
        if match.known is Known.SAVED and match.operation in refused:
            continue
        if match.known is Known.NEW and line.day and line.amount is not None and not line.doubts:
            sure[len(left)] = line.amount
        left.append(line)
    return replace(part, operations=tuple(left)), sure


def _unsaved(ledger: Ledger, part: StatementPart, account: Account) -> list[FoundOperation]:
    """Lignes de ce compte qui ne sont pas encore dans le livre."""
    matches = compare(ledger, part, account.key)
    return [
        line
        for line, match in zip(part.operations, matches, strict=True)
        if match.known is not Known.SAVED
    ]


def _operation(line: FoundOperation, account: Account) -> Operation | None:
    if line.day is None or line.amount is None:
        return None
    key, reference = uuid.uuid4().hex, line.reference
    return Operation(key, account.key, line.day, line.label, line.amount, reference=reference)
