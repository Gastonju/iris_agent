"""Une banque connectée : quand la relire, et ce que ses réponses changent dans le livre."""

from __future__ import annotations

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
from modules.finance_tracker.entities.operation import Account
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
    return replace(ledger, links=links)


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
        part, sure = _sort(ledger, part, account, since)
        choice = PartChoice(account.key, "", account.currency, sure)
        ledger = add_part(ledger, part, choice, is_answer=False)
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
    left_out = [part for part in statement.parts if linked_account(ledger, part) is None]
    link = replace(
        link,
        settled=max(link.settled, statement.read_at),
        skipped=(*link.skipped, *(part.bank_ids[0] for part in left_out)),
    )
    return _with(ledger, link)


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


def _sort(
    ledger: Ledger, part: StatementPart, account: Account, since: date | None
) -> tuple[StatementPart, dict[int, Decimal]]:
    """Laisse de côté les lignes trop anciennes ou déjà refusées, et trouve les sûres.

    Args:
        ledger: Le livre.
        part: Ce que la banque a donné de ce compte.
        account: Le compte.
        since: Premier jour demandé, `None` à la première lecture : la personne vérifie alors tout.

    Returns:
        Ce compte sans ces lignes, puis le rang et le montant de celles qui sont sûrement nouvelles.
    """
    left: list[FoundOperation] = []
    sure: dict[int, Decimal] = {}
    for line, match in zip(part.operations, compare(ledger, part, account.key), strict=True):
        is_old = since is not None and line.day is not None and line.day < since
        if is_old or match.known is Known.REFUSED:
            continue
        is_sure = since and match.known is Known.NEW and line.day and not line.doubts
        if is_sure and line.amount is not None:
            sure[len(left)] = line.amount
        left.append(line)
    return replace(part, operations=tuple(left)), sure


def _unsaved(ledger: Ledger, part: StatementPart, account: Account) -> list[FoundOperation]:
    """Lignes de ce compte qui ne sont pas encore dans le livre, et que rien n'a refusées."""
    matches = compare(ledger, part, account.key)
    return [
        line
        for line, match in zip(part.operations, matches, strict=True)
        if match.known not in (Known.SAVED, Known.REFUSED)
    ]
