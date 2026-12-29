"""Dit si un montant positif est de l'argent reçu, ou un achat écrit sans signe moins.

Des relevés de carte écrivent « 25,00 » pour un achat, et « -300,00 » quand la carte est payée. Lus
comme les autres, ils feraient de chaque achat une rentrée d'argent. Rien ne les distingue d'un
livret où l'argent entre plus souvent qu'il ne sort : la personne le dit, une fois.

Le solde d'une carte est souvent ce que la personne doit : il monte à chaque achat.
"""

from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import replace
from itertools import chain

from modules.finance_tracker.entities.bank_statement import LineDoubt
from modules.finance_tracker.use_cases.read_lines import Line, Lines
from modules.finance_tracker.use_cases.read_surroundings import Surroundings, WrittenBalance

# Un solde, un total ou un montant mal lu n'est pas un achat, et il est presque toujours positif.
_MAYBE_NOT_AN_OPERATION = {LineDoubt.NO_DAY, LineDoubt.BALANCE, LineDoubt.TOO_WIDE}


def seem_purchases(tables: Sequence[Lines], besides: Set[LineDoubt] = frozenset()) -> bool:
    """Vrai si la moitié au moins des montants sont positifs, sans que rien ne dise qu'ils entrent.

    Args:
        tables: Les tableaux du relevé.
        besides: Doutes des lignes positives à laisser de côté, en plus de celles qui ne sont
            peut-être pas une opération.
    """
    lines = [table.lines for table in tables if not table.says_what_comes_in]
    operations = [line.operation for line in chain.from_iterable(lines) if line.operation.amount]
    are_positive = [
        (operation.amount or 0) > 0
        for operation in operations
        if (operation.amount or 0) < 0
        or (_MAYBE_NOT_AN_OPERATION | besides).isdisjoint(operation.doubts)
    ]
    return bool(are_positive) and 2 * sum(are_positive) >= len(are_positive)


def ask_if_card(
    tables: Sequence[Lines], known: bool | None, answer: bool | None
) -> tuple[bool, bool | None]:
    """Dit s'il faut demander à la personne si un montant positif est un achat.

    Args:
        tables: Les tableaux du relevé, où les soldes ont déjà dit ce qu'ils savent.
        known: Ce qu'elle a répondu la fois d'avant, `None` si elle ne l'a jamais dit. Deux banques
            ont parfois les mêmes intitulés : ce relevé peut dire le contraire.
        answer: Ce qu'elle vient de répondre, `None` si elle ne l'a pas encore fait.

    Returns:
        Vrai si la question se pose, puis sa réponse, `None` s'il faut l'attendre.
    """
    if all(table.says_what_comes_in for table in tables):
        return False, None
    # Une ligne dont rien ne dit le sens pose déjà la question.
    if not known and not seem_purchases(tables, besides={LineDoubt.NO_SIGN}):
        return False, None
    return True, known if answer is None and seem_purchases(tables) else answer


def turn_around(around: Surroundings, lines: Lines) -> tuple[Surroundings, Lines]:
    """Un tableau où un achat est écrit en positif : tout y change de signe, les soldes aussi.

    Args:
        around: Ce que dit le texte autour de lui.
        lines: Ce qu'il contient.
    """
    on_lines = tuple(
        (name, currency, owed_balance(balance), before)
        for name, currency, balance, before in lines.balances
    )
    # Là où les soldes ont dit le sens des autres, une ligne sans signe est peut-être un paiement.
    are_all_purchases = all(_asks_sign(line) for line in lines.lines)
    turned = tuple(_turned(line, are_all_purchases) for line in lines.lines)
    balances = tuple(map(owed_balance, around.balances))
    return replace(around, balances=balances), replace(lines, lines=turned, balances=on_lines)


def owed_balance(balance: WrittenBalance) -> WrittenBalance:
    """Le même solde, qui est ce que la personne doit."""
    return replace(balance, amount=-balance.amount)


def with_owed_balance(line: Line) -> Line:
    """La même opération, dont le solde est ce que la personne doit."""
    return line if line.balance is None else replace(line, balance=-line.balance)


def _turned(line: Line, is_purchase: bool) -> Line:
    operation = line.operation
    if is_purchase:
        doubts = tuple(doubt for doubt in operation.doubts if doubt is not LineDoubt.NO_SIGN)
        operation = replace(operation, doubts=doubts)
    if operation.amount is not None:
        operation = replace(operation, amount=-operation.amount)
    return with_owed_balance(replace(line, operation=operation))


def _asks_sign(line: Line) -> bool:
    return LineDoubt.NO_SIGN in line.operation.doubts
