"""Range un relevé vérifié par la personne dans le bon compte, et sait le retirer."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    FoundOperation,
    Known,
    LineDoubt,
    Match,
    StatementPart,
)
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account, Operation, Period
from modules.finance_tracker.use_cases.edit_ledger import (
    LONGEST_NAME,
    is_currency,
    is_possible,
)
from modules.finance_tracker.use_cases.known_days import add_known_days, forget_unsure_days
from modules.finance_tracker.use_cases.match_operations import match_operations
from modules.finance_tracker.use_cases.read_surroundings import has_a_number
from shared.bookkeeping import PartChoice
from shared.clean_text import one_line
from shared.typed_json import LONGEST_TEXT, require

_IN_LEDGER = (Known.SAVED, Known.GONE)


def add_statement(
    ledger: Ledger, statement: BankStatement, choices: Sequence[PartChoice]
) -> Ledger:
    """Le livre avec les lignes gardées, et la disposition de ce relevé retenue.

    Une ligne déjà enregistrée ne l'est jamais deux fois, même si elle est gardée. Une ligne dont la
    personne n'a pas voulu ne reviendra pas d'elle-même.

    Args:
        ledger: Le livre.
        statement: Le relevé.
        choices: Une par compte du relevé, dans le même ordre.

    Raises:
        ValueError: Un choix ne va pas avec ce relevé : compte inconnu, autre devise, ligne sans
            jour, montant différent…
    """
    is_answered = len(choices) == len(statement.parts) > 0 and not statement.is_waiting
    require(is_answered, "il manque une réponse")
    before, chosen = ledger, set()
    for part, choice in zip(statement.parts, choices, strict=True):
        ledger = add_part(ledger, part, choice, before)
        if part.currency is None and choice.currency:
            chosen.add(choice.currency)
    if not statement.columns:
        # La banque a donné elle-même ces opérations : il n'y a pas de colonnes à retenir.
        return ledger
    # Retenue seulement si elle est la même partout : sinon, il faudra la redemander.
    currency = chosen.pop() if len(chosen) == 1 else ""
    layout = replace(statement.layout, currency=currency)
    others = tuple(known for known in ledger.layouts if known.signature != layout.signature)
    return replace(ledger, layouts=(*others, layout))


def add_part(
    ledger: Ledger,
    part: StatementPart,
    choice: PartChoice,
    before: Ledger | None = None,
    *,
    is_answer: bool = True,
) -> Ledger:
    """Le livre avec un seul compte du relevé.

    Un compte d'un fichier dont aucune ligne n'est gardée n'est pas créé, sauf s'il n'en a aucune,
    comme un livret où rien n'a bougé : il a quand même un solde. Celui d'une banque connectée l'est
    dès qu'il est nommé : ses prochaines opérations y arriveront.

    Args:
        ledger: Le livre.
        part: Ce compte.
        choice: Ce que la personne en garde.
        before: Le livre d'avant ce relevé, si d'autres de ses comptes y sont déjà ajoutés : deux
            cartes rangées dans un même compte ont peut-être payé le même café.
        is_answer: Vrai si la personne a vu toutes ses lignes : elle n'a pas voulu des autres.

    Raises:
        ValueError: Voir `add_statement`.
    """
    is_named = choice.name and (part.bank_ids or not part.operations)
    if not (choice.account or choice.kept or is_named):
        return ledger
    matches = compare(before or ledger, part, choice.account)
    ledger, account = _open_account(ledger, part, choice)
    ledger = _add_lines(ledger, part, account, choice.kept, matches)
    if not is_answer:
        return ledger
    ledger = _refuse_others(ledger, part, account, choice.kept, matches)
    return _settle(ledger, choice.kept, matches) if part.bank_ids else ledger


def remove_added(ledger: Ledger, before: Ledger, added: frozenset[str]) -> Ledger:
    """Retire ce qu'un relevé a ajouté, et ce qu'il a appris à Iris sur sa disposition.

    Ce qui a changé depuis, comme une catégorie, reste.

    Args:
        ledger: Le livre d'aujourd'hui.
        before: Le livre d'avant ce relevé.
        added: Numéros des opérations ajoutées, et de celles retenues comme refusées.
    """
    lines = tuple(line for line in ledger.operations if line.key not in added)
    used = {line.account for line in lines}
    accounts = []
    for account in ledger.accounts:
        old = before.account(account.key)
        if old is not None:
            accounts.append(_with_balance_of(old, account))
        elif account.key in used:
            accounts.append(account)
    kept = {account.key for account in accounts}
    # Une opération refusée avant ce relevé, puis reprise grâce à lui, est à nouveau refusée.
    refused = {line.key: line for line in (*before.refused, *ledger.refused)}
    return replace(
        ledger,
        accounts=tuple(accounts),
        operations=lines,
        refused=tuple(
            line for line in refused.values() if line.key not in added and line.account in kept
        ),
        # Une mauvaise réponse sur ses dates se corrige ainsi : la question est posée à nouveau.
        layouts=before.layouts,
    )


def compare(ledger: Ledger, part: StatementPart, account: str) -> tuple[Match, ...]:
    """Dit, ligne par ligne, ce que ce compte contient déjà.

    Une ligne écartée ne répond que pour sa source. Un relevé et la banque ne datent pas toujours
    pareil : le repas de lundi, écarté du relevé où il porte la date de mardi, ne doit pas cacher
    celui de mardi.

    Args:
        ledger: Le livre.
        part: Un compte du relevé.
        account: Numéro du compte où l'enregistrer, vide pour un nouveau.
    """
    saved = [line for line in ledger.operations if line.account == account]
    refused = [line for line in ledger.refused if line.account == account]
    elsewhere = {line.key for line in refused if line.is_from_bank is not bool(part.bank_ids)}
    # Celles de sa source d'abord : une fois la question répondue, elle ne se pose plus.
    refused.sort(key=lambda line: line.key in elsewhere)
    expected = {line.key for line in saved if line.is_from_bank}
    matches = []
    for line, match in zip(
        part.operations, match_operations(saved, part.operations, refused), strict=True
    ):
        known = match.known
        if LineDoubt.GONE in line.doubts:
            # Effacée depuis, ou gardée quand même : il n'y a plus rien à demander.
            is_asked = known is Known.SAVED and match.operation in expected
            known = Known.GONE if is_asked else Known.SAVED
        elif known is Known.REFUSED and match.operation in elsewhere:
            known = Known.LEFT_OUT
        matches.append(replace(match, known=known))
    return tuple(matches)


def linked_accounts(accounts: Iterable[Account], bank_id: str) -> dict[str, Account]:
    """Comptes reliés à cette empreinte : un par devise.

    Args:
        accounts: Ceux du livre.
        bank_id: La première d'un compte de la banque : la seule qui soit sûrement la sienne.
    """
    return {account.currency: account for account in accounts if account.bank_id == bank_id}


def linked_account(ledger: Ledger, part: StatementPart) -> Account | None:
    """Compte déjà relié à celui que la banque a donné, `None` sans lui.

    Le service change parfois d'empreinte, et donne alors l'ancienne derrière la nouvelle. Mais une
    carte porte aussi celle du compte qu'elle débite : il faut donc une autre preuve, le même solde
    ou les mêmes opérations.

    Args:
        ledger: Le livre.
        part: Un compte lu chez la banque.
    """
    for rank, mark in enumerate(part.bank_ids):
        account = linked_accounts(ledger.accounts, mark).get(part.currency or "")
        if account is None:
            continue
        # Un solde nul ne prouverait rien.
        has_not_moved = bool(part.closing) and part.closing == account.balance
        if rank == 0 or has_not_moved or _knows_most_of(ledger, part, account.key):
            return account
    return None


def find_account(ledger: Ledger, part: StatementPart) -> str:
    """Compte d'où vient ce relevé, vide si rien ne le prouve.

    Deux comptes d'une même banque donnent des fichiers semblables : les confondre mélangerait
    l'épargne et le compte courant. Il faut donc une preuve : le numéro écrit dans le relevé, des
    opérations déjà enregistrées, ou un solde de départ qui est exactement le dernier connu.

    Args:
        ledger: Le livre.
        part: Un compte du relevé.
    """
    if linked := linked_account(ledger, part):
        return linked.key
    possible = [account for account in ledger.accounts if part.currency in (None, account.currency)]
    if part.bank_ids:
        # Son nom vient de la banque, pas d'un relevé : seuls les comptes déjà reliés s'excluent.
        possible = [account for account in possible if account.bank_id in ("", *part.bank_ids)]
    elif part.name:
        named = [account.key for account in possible if account.statement_name == part.name]
        # Deux banques ont chacune un « Livret A » : sans numéro, un nom ne prouve rien.
        if len(named) == 1 and has_a_number(part.name):
            return named[0]
        possible = [account for account in possible if _may_be(account.statement_name, part.name)]
    known = [account.key for account in possible if _knows_most_of(ledger, part, account.key)]
    if known:
        return known[0] if len(known) == 1 else ""
    opening = _opening(part)
    following = [
        account.key
        for account in possible
        # Un solde nul ne prouverait rien.
        if opening
        and 0 != opening[0] == account.balance
        and _is_before(account.balance_day, opening[1])
    ]
    return following[0] if len(following) == 1 else ""


def _may_be(written: str, name: str) -> bool:
    """Faux si deux relevés nomment deux comptes. Un numéro et un nom ne se comparent pas."""
    return written in ("", name) or has_a_number(written) is not has_a_number(name)


def _knows_most_of(ledger: Ledger, part: StatementPart, account: str) -> bool:
    """Vrai si ce compte contient déjà la plupart des lignes des jours qu'ils ont en commun.

    Une seule ressemblance ne suffit pas : un même virement automatique part vers deux livrets.
    """
    days = [line.day for line in ledger.operations if line.account == account]
    if not days:
        return False
    first, last = min(days), max(days)
    matches = compare(ledger, part, account)
    common = [
        match.known in (Known.SAVED, Known.REFUSED, Known.LEFT_OUT)
        for match, line in zip(matches, part.operations, strict=True)
        if line.day is not None and first <= line.day <= last
    ]
    return sum(common) * 2 > len(common)


def _opening(part: StatementPart) -> tuple[Decimal, date] | None:
    """Solde avant la première opération, et son jour."""
    amounts = [line.amount for line in part.operations if line.amount is not None]
    days = [line.day for line in part.operations if line.day is not None]
    is_whole = len(amounts) == len(part.operations) and part.check is not BalanceCheck.WRONG
    if part.closing is None or not days or not is_whole:
        return None
    return part.closing - sum(amounts, Decimal(0)) + part.uncounted, days[0]


def _as_said(part: StatementPart, kept: Mapping[int, Decimal]) -> StatementPart:
    """Le même compte, avec les montants que la personne a gardés pour ses lignes douteuses.

    Celle qu'elle a laissée de côté n'en a plus : rien ne dit si la banque l'a comptée. Une ligne à
    venir ne l'est jamais, et n'y change rien.
    """
    lines = tuple(
        replace(line, amount=kept.get(rank)) if {*line.doubts} - {LineDoubt.LATER} else line
        for rank, line in enumerate(part.operations)
    )
    # Ce que le solde ne compte pas encore a été additionné avec les montants lus.
    is_lost = part.uncounted and lines != part.operations
    return replace(part, operations=lines, closing=None if is_lost else part.closing)


def _is_before(day: date | None, other: date) -> bool:
    return day is not None and day <= other


def _open_account(
    ledger: Ledger, part: StatementPart, choice: PartChoice
) -> tuple[Ledger, Account]:
    """Retrouve ou crée le compte, et met à jour ce que ce relevé en dit."""
    account = ledger.account(choice.account)
    is_new = account is None
    if account is None:
        name = one_line(choice.name, LONGEST_NAME)
        currency = part.currency or choice.currency
        require(not choice.account, "compte absent")
        require(bool(name) and is_currency(currency), "nom ou devise impossible")
        account = Account(uuid.uuid4().hex, name, currency)
    require(part.currency in (None, account.currency), "autre devise")
    if part.bank_ids:
        # Un pour un : deux comptes de la banque dans un seul, ou l'inverse, se mélangeraient.
        linked = linked_account(ledger, part)
        require(linked is None or linked.key == account.key, "compte déjà relié ailleurs")
        require(account.bank_id in ("", *part.bank_ids), "compte relié à un autre")
        account = replace(account, bank_id=part.bank_ids[0])
    elif part.name and (has_a_number(part.name) or not has_a_number(account.statement_name)):
        # Un nom prouve moins qu'un numéro : il ne prend jamais sa place.
        account = replace(account, statement_name=one_line(part.name, LONGEST_TEXT))
    day = part.closing_day or max((line.day for line in part.operations if line.day), default=None)
    # Un vieux relevé lu après coup ne remplace pas un solde plus récent.
    if part.closing is not None and day and _is_before(account.balance_day or day, day):
        account = replace(account, balance=part.closing, balance_day=day)
    if part.first_day and part.last_day and not part.is_partial:
        period = Period(part.first_day, part.last_day)
        if part.bank_ids:
            account = replace(forget_unsure_days(account, period), bank_day=part.last_day)
        else:
            # Rien ne dit quelles opérations compte le solde d'une banque : il ne prouverait rien.
            opening, _day = _opening(_as_said(part, choice.kept)) or (None, None)
            # S'il en reste à compter, ce n'est pas le solde du dernier jour.
            closing = None if part.uncounted else part.closing
            period = replace(period, opening=opening, closing=closing)
        account = add_known_days(account, period)
    if is_new:
        return replace(ledger, accounts=(*ledger.accounts, account)), account
    accounts = tuple(account if known.key == account.key else known for known in ledger.accounts)
    return replace(ledger, accounts=accounts), account


def _add_lines(
    ledger: Ledger,
    part: StatementPart,
    account: Account,
    kept: Mapping[int, Decimal],
    matches: Sequence[Match],
) -> Ledger:
    require(all(0 <= rank < len(part.operations) for rank in kept), "ligne absente")
    added = []
    for rank, amount in sorted(kept.items()):
        found = part.operations[rank]
        line = _operation(part, found, account)
        # La personne peut corriger le sens, ou choisir l'autre lecture : jamais une autre somme.
        is_read = abs(amount) in map(abs, found.amounts)
        require(is_possible(amount) and is_read, "montant différent")
        if matches[rank].known not in _IN_LEDGER:
            added.append(replace(line, amount=amount))
    # Une ligne déjà refusée, puis gardée cette fois, ne l'est plus.
    taken_back = {matches[rank].operation for rank in kept}
    refused = tuple(line for line in ledger.refused if line.key not in taken_back)
    return replace(ledger, operations=(*ledger.operations, *added), refused=refused)


def _refuse_others(
    ledger: Ledger,
    part: StatementPart,
    account: Account,
    kept: Collection[int],
    matches: Sequence[Match],
) -> Ledger:
    """Retient les lignes dont la personne n'a pas voulu : elles ne reviendront pas cochées."""
    refused = [
        _operation(part, found, account)
        for rank, (found, match) in enumerate(zip(part.operations, matches, strict=True))
        if rank not in kept
        and match.known not in (*_IN_LEDGER, Known.REFUSED)
        and found.is_complete
        and is_possible(found.amount or Decimal(0))
    ]
    return replace(ledger, refused=(*ledger.refused, *refused))


def _settle(ledger: Ledger, kept: Collection[int], matches: Sequence[Match]) -> Ledger:
    """Efface ce que la banque ne donne plus, si la personne ne l'a pas gardé.

    Une opération qu'elle garde quand même n'est plus attendue de la banque. Celle dont une ligne
    écartée est la nouvelle forme non plus. Sinon, la même question reviendrait à chaque lecture.
    """
    erased: set[str] = set()
    settled: set[str] = set()
    for rank, match in enumerate(matches):
        if match.known is Known.GONE:
            (settled if rank in kept else erased).add(match.operation)
        elif match.known in (Known.MAYBE, Known.CHANGED) and rank not in kept:
            settled.add(match.operation)
    operations = tuple(
        replace(line, is_from_bank=False) if line.key in settled else line
        for line in ledger.operations
        if line.key not in erased
    )
    return replace(ledger, operations=operations)


def _operation(part: StatementPart, found: FoundOperation, account: Account) -> Operation:
    if found.day is None or found.amount is None:
        raise ValueError("ligne incomplète")
    return Operation(
        uuid.uuid4().hex,
        account.key,
        found.day,
        found.label,
        found.amount,
        reference=found.reference,
        other_day=found.other_day,
        is_from_bank=bool(part.bank_ids),
    )


def _with_balance_of(old: Account, account: Account) -> Account:
    return replace(
        account,
        balance=old.balance,
        balance_day=old.balance_day,
        statement_name=old.statement_name,
        bank_day=old.bank_day,
        known=old.known,
    )
