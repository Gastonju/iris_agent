"""Dit si un montant positif est de l'argent reçu, ou un achat écrit sans signe moins.

Des relevés de carte écrivent « 25,00 » pour un achat, et « -300,00 » quand la carte est payée. Lus
comme les autres, ils feraient de chaque achat une rentrée d'argent. Rien ne les distingue d'un
livret où l'argent entre plus souvent qu'il ne sort : la personne le dit, une fois.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from itertools import chain

from modules.finance_tracker.entities.bank_statement import LineDoubt
from modules.finance_tracker.use_cases.read_lines import Line, Lines
from modules.finance_tracker.use_cases.read_surroundings import Surroundings, WrittenBalance

# Un solde, un total ou un montant mal lu n'est pas un achat, et il est presque toujours positif.
_MAYBE_NOT_AN_OPERATION = {LineDoubt.NO_DAY, LineDoubt.BALANCE, LineDoubt.TOO_WIDE}


def seem_purchases(tables: Sequence[Lines]) -> bool:
    """Vrai si la moitié au moins des montants sont positifs, sans que rien ne dise qu'ils entrent.

    Args:
        tables: Les tableaux du relevé.
    """
    lines = [table.lines for table in tables if not table.says_what_comes_in]
    operations = [line.operation for line in chain.from_iterable(lines) if line.operation.amount]
    are_positive = [
        (operation.amount or 0) > 0
        for operation in operations
        if (operation.amount or 0) < 0 or _MAYBE_NOT_AN_OPERATION.isdisjoint(operation.doubts)
    ]
    return bool(are_positive) and 2 * sum(are_positive) >= len(are_positive)


def ask_if_card(
    tables: Sequence[Lines], known: bool | None, answer: bool | None
) -> tuple[bool, bool | None]:
    """Dit s'il faut demander à la personne si un montant positif est un achat.

    Args:
        tables: Les tableaux du relevé.
        known: Ce qu'elle a répondu la fois d'avant, `None` si elle ne l'a jamais dit. Deux banques
            ont parfois les mêmes intitulés : ce relevé peut dire le contraire.
        answer: Ce qu'elle vient de répondre, `None` si elle ne l'a pas encore fait.

    Returns:
        Vrai si la question se pose, puis sa réponse, `None` s'il faut l'attendre.
    """
    if all(table.says_what_comes_in for table in tables):
        return False, None
    # Sans aucun signe, chaque ligne pose déjà la question.
    is_asked_by_line = any(
        LineDoubt.NO_SIGN in line.operation.doubts for table in tables for line in table.lines
    )
    is_likely = seem_purchases(tables)
    if not known and (is_asked_by_line or not is_likely):
        return False, None
    return True, known if answer is None and is_likely else answer


def turn_around(around: Surroundings, lines: Lines) -> tuple[Surroundings, Lines]:
    """Un tableau où un achat est écrit en positif : tout y change de signe, les soldes aussi.

    Args:
        around: Ce que dit le texte autour de lui. Le solde d'une carte est ce que la personne doit.
        lines: Ce qu'il contient.
    """
    balances = tuple(map(_turned_balance, around.balances))
    on_lines = tuple(
        (name, currency, _turned_balance(balance), before)
        for name, currency, balance, before in lines.balances
    )
    turned = replace(lines, lines=tuple(map(_turned, lines.lines)), balances=on_lines)
    return replace(around, balances=balances), turned


def _turned(line: Line) -> Line:
    operation = line.operation
    doubts = tuple(doubt for doubt in operation.doubts if doubt is not LineDoubt.NO_SIGN)
    amount = None if operation.amount is None else -operation.amount
    balance = None if line.balance is None else -line.balance
    return replace(
        line, operation=replace(operation, amount=amount, doubts=doubts), balance=balance
    )


def _turned_balance(balance: WrittenBalance) -> WrittenBalance:
    return replace(balance, amount=-balance.amount)
