"""Trouve à quoi sert chaque colonne d'un relevé : son intitulé le dit, son contenu le confirme.

« Valuta » est une devise à Amsterdam et une date à Milan, « Details » un libellé ici et un sens
ailleurs : un intitulé seul ne suffit pas.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from itertools import product

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.column_contents import (
    DAYS,
    MONEY,
    SUMS,
    Contents,
    Row,
    contents_of,
)
from modules.finance_tracker.use_cases.column_titles import (
    A_CURRENCY,
    AN_ACCOUNT,
    CATEGORY,
    DETAILS,
    FOREIGN,
    MAYBE_A_SIDE,
    NOT_MONEY,
    NOT_THE_BALANCE,
    OPENING_TITLE,
    OTHER_PARTY,
    RATE_OR_FEE,
    TITLES,
    VALUE_DAY,
)
from shared.table_cells import simple_text

Roles = tuple[ColumnRole, ...]

_TEXTS = (ColumnRole.LABEL, ColumnRole.DETAIL)
# Un intitulé qui contient seulement l'un de leurs mots ne suffit pas pour ces rôles-là.
_EXACT_ONLY = frozenset({ColumnRole.SIDE, ColumnRole.STATUS, ColumnRole.REFERENCE})
_DEBIT, _CREDIT = (frozenset(TITLES[role]) for role in (ColumnRole.DEBIT, ColumnRole.CREDIT))
_LAST_NUMBER = re.compile(r" ?\d+$")


def find_roles(titles: Row, rows: Sequence[Row]) -> Roles:
    """Rôle de chaque colonne, d'après son intitulé et son contenu.

    Args:
        titles: Les intitulés.
        rows: Les lignes en dessous. Vides, seuls les intitulés comptent.
    """
    # « Description 1 », « Description 2 » : le numéro ne dit rien de plus.
    plain = [_LAST_NUMBER.sub("", simple_text(str(title))) for title in titles]
    contents = contents_of(len(titles), rows)
    found: dict[int, ColumnRole] = {}
    # À côté de la somme d'origine, celle qui est dans la devise du compte passe avant toute autre.
    of_the_account = [title if _in_account_currency(title) else "" for title in plain]
    for role in (ColumnRole.AMOUNT, ColumnRole.CURRENCY):
        index = _column_of(role, TITLES[role], of_the_account, contents, found, is_exact=False)
        if index is not None:
            found[index] = role
    for is_exact in (True, False):
        for role, words in TITLES.items():
            if role in found.values() or (role in _EXACT_ONLY and not is_exact):
                continue
            index = _column_of(role, words, plain, contents, found, is_exact)
            if index is not None:
                found[index] = role
    _add_sums_left(found, plain, contents)
    _add_other_day(found, plain, contents)
    _keep_one_way_to_read_sums(found, plain, contents)
    _drop_the_currency_of_purchases(found, plain, contents)
    _add_texts_left(found, plain, contents)
    return tuple(found.get(index, ColumnRole.IGNORED) for index in range(len(titles)))


def is_understood(roles: Sequence[ColumnRole]) -> bool:
    """Vrai si ces colonnes suffisent pour lire des opérations.

    Args:
        roles: Leurs rôles.
    """
    return ColumnRole.DAY in roles and any(role in roles for role in MONEY)


def signature_of(titles: Row, rows: Sequence[Row]) -> str:
    """Empreinte d'une disposition : la même pour deux relevés de la même banque.

    Args:
        titles: Ses intitulés, vides si le relevé n'en a pas : la nature de ses colonnes les
            remplace.
        rows: Ses lignes.

    Returns:
        Une suite de lettres et de chiffres d'où rien ne se retrouve.
    """
    # Une date ou un numéro dans un intitulé change d'un relevé à l'autre.
    words = [re.sub(r"\d+", "0", " ".join(str(title).casefold().split())) for title in titles]
    if not any(words):
        width = max((len(row) for row in rows), default=0)
        words = ["sans intitulé", *(_kind_of(column) for column in contents_of(width, rows))]
    while words and not words[-1]:
        words.pop()
    return hashlib.sha256("|".join(words).encode()).hexdigest()[:32]


def _kind_of(column: Contents) -> str:
    if not column.cells:
        return ""
    if column.has_days:
        return "jour"
    return "somme" if column.has_sums else "texte"


def _column_of(
    role: ColumnRole,
    words: Sequence[str],
    titles: Sequence[str],
    contents: Sequence[Contents],
    taken: Mapping[int, ColumnRole],
    is_exact: bool,
) -> int | None:
    """Première colonne libre dont l'intitulé est, ou contient, le mot le plus précis."""
    free = [
        (index, title)
        for index, title in enumerate(titles)
        if title and index not in taken and _may_be(role, title)
    ]
    if role is ColumnRole.SIDE and is_exact:
        # « Deebet/Kreedit », « Af Bij », « Débit ou crédit » : les deux sens dans un intitulé.
        words = [*words, *(title for _, title in free if _names_both_sides(title))]
        words += [title for _, title in free if title in MAYBE_A_SIDE]
    groups = [free]
    if role is ColumnRole.LABEL:
        # Le nom du titulaire ou du compte, répété partout, ne sert qu'à défaut d'autre chose.
        groups.insert(
            0, [column for column in free if not contents[column[0]].always_says_the_same]
        )
    for columns, word in product(groups, words):
        for index, title in columns:
            is_named = title == word if is_exact else f" {word} " in f" {title} "
            if is_named and contents[index].suit(role, title):
                return index
    return None


def _may_be(role: ColumnRole, title: str) -> bool:
    """Faux si un mot de l'intitulé écarte ce rôle."""
    if role in DAYS:
        return not VALUE_DAY.search(title)
    if role is ColumnRole.BALANCE and (
        NOT_THE_BALANCE.search(title) or OPENING_TITLE.search(title)
    ):
        return False
    if role in (ColumnRole.DEBIT, ColumnRole.CREDIT):
        if _names_both_sides(title) or (title not in _DEBIT | _CREDIT and NOT_MONEY.search(title)):
            return False
    if role in SUMS or role is ColumnRole.CURRENCY:
        return _in_account_currency(title) or not FOREIGN.search(title)
    return role is not ColumnRole.ACCOUNT or not OTHER_PARTY.search(title)


def _in_account_currency(title: str) -> bool:
    return bool(A_CURRENCY.search(title) and AN_ACCOUNT.search(title))


def _names_both_sides(title: str) -> bool:
    words = set(title.split())
    return bool(words & _DEBIT) and bool(words & _CREDIT)


def _add_sums_left(
    found: dict[int, ColumnRole], titles: Sequence[str], contents: Sequence[Contents]
) -> None:
    """Ajoute la date de valeur s'il n'y en a pas d'autre, et ce qui dit le montant autrement."""
    free = [index for index, title in enumerate(titles) if title and index not in found]
    if ColumnRole.DAY not in found.values():
        of_value = [at for at in free if VALUE_DAY.search(titles[at])]
        of_value = [at for at in of_value if contents[at].suit(ColumnRole.DAY, titles[at])]
        # « Bu-Tag », puis « Wert » : la seule autre colonne de jours est celle de l'opération. S'il
        # y en a deux, la personne choisit.
        others = [at for at in free if at not in of_value and contents[at].has_days]
        if len(others) < 2 and (days := others or of_value):
            found[days[0]] = ColumnRole.DAY
    if not any(role in found.values() for role in MONEY):
        # « Débit/Crédit », ou « Sens » sous lequel est écrit « 45,00 D » : un seul montant, avec
        # son signe.
        both = (
            at
            for at in free
            if (_names_both_sides(titles[at]) or titles[at] in TITLES[ColumnRole.SIDE])
            and contents[at].cells
            and contents[at].has_sums
        )
        if (amount := next(both, None)) is not None:
            found[amount] = ColumnRole.AMOUNT
    amount = next((at for at, role in found.items() if role is ColumnRole.AMOUNT), None)
    has_side = ColumnRole.SIDE in found.values()
    if amount is not None and not has_side and not contents[amount].has_a_negative_sum:
        # Des banques n'écrivent que « S » ou « H » près du montant, sans aucun intitulé.
        sides = (
            at for at, column in enumerate(contents) if at not in found and column.has_only_sides
        )
        if (side := next(sides, None)) is not None:
            found[side] = ColumnRole.SIDE


def _add_other_day(
    found: dict[int, ColumnRole], titles: Sequence[str], contents: Sequence[Contents]
) -> None:
    """Ajoute l'autre date si la banque en écrit deux, « Date d'opération » et « Date comptable ».

    Jamais la date de valeur : pour une carte à débit différé, tous les achats du mois ont la même.
    """
    if ColumnRole.DAY not in found.values():
        return
    role, words = ColumnRole.OTHER_DAY, TITLES[ColumnRole.DAY]
    for is_exact in (True, False):
        index = _column_of(role, words, titles, contents, found, is_exact)
        if index is not None:
            found[index] = role
            return


def _keep_one_way_to_read_sums(
    found: dict[int, ColumnRole], titles: Sequence[str], contents: Sequence[Contents]
) -> None:
    """Des banques écrivent chaque somme deux fois : signée, puis au débit ou au crédit.

    Un débit sans crédit à côté d'un montant n'est pas de l'argent : c'est le montant qui compte.
    """
    by_role = {role: index for index, role in found.items()}
    signed = by_role.get(ColumnRole.AMOUNT)
    if signed is None:
        return
    if ColumnRole.FEE in by_role and "net" in titles[signed].split():
        # « Commission », puis « Net » : les frais sont déjà dans le montant.
        found[by_role[ColumnRole.FEE]] = ColumnRole.IGNORED
    split = [by_role[role] for role in MONEY[1:] if role in by_role]
    if not split:
        return
    has_sign = ColumnRole.SIDE in by_role or contents[signed].has_a_negative_sum
    for index in split if has_sign or len(split) == 1 else [signed]:
        found[index] = ColumnRole.IGNORED


def _drop_the_currency_of_purchases(
    found: dict[int, ColumnRole], titles: Sequence[str], contents: Sequence[Contents]
) -> None:
    """Oublie la devise de chaque achat, écrite à côté de sa somme d'origine.

    « SEK ; 0,00 ; -52,40 », puis « USD ; 5,20 ; -54,10 » : les couronnes ont payé les deux.
    """
    at = next((at for at, role in found.items() if role is ColumnRole.CURRENCY), None)
    if at is None or _in_account_currency(titles[at]):
        return
    foreign = [
        contents[other]
        for other, title in enumerate(titles)
        if FOREIGN.search(title)
        and not (_in_account_currency(title) or RATE_OR_FEE.search(title))
        and contents[other].cells
    ]
    if any(column.has_currencies for column in foreign):
        # « Devise d'origine » est à côté : celle-ci est donc celle du compte.
        return
    codes = contents[at].cells
    for column in foreign:
        if column.has_sums and (len(set(codes)) > 1 or len(column.cells) == len(codes)):
            found[at] = ColumnRole.IGNORED


def _worth_as_a_label(title: str, column: Contents) -> tuple[bool, tuple[int, int]]:
    """Ce qui change le plus d'une ligne à l'autre, et le classement de la banque en dernier."""
    return not CATEGORY.search(title), column.variety


def _add_texts_left(
    found: dict[int, ColumnRole], titles: Sequence[str], contents: Sequence[Contents]
) -> None:
    """Ajoute la suite du libellé, et le libellé lui-même si aucun intitulé ne le nomme."""
    free = [index for index, title in enumerate(titles) if title and index not in found]
    names = frozenset(TITLES[ColumnRole.LABEL])
    if ColumnRole.LABEL not in found.values():
        texts = [at for at in free if contents[at].may_be_a_label]
        # Un livret n'écrit parfois que « Dépôt » et « Retrait ».
        texts = texts or [at for at in free if titles[at] in DETAILS and contents[at].cells]
        if texts:
            found[max(texts, key=lambda at: _worth_as_a_label(titles[at], contents[at]))] = (
                ColumnRole.LABEL
            )
    for index in free:
        column, title = contents[index], titles[index]
        is_text = not (column.has_days or column.has_sides)
        is_known = title in DETAILS or (title in names and not column.always_says_the_same)
        if index not in found and is_text and is_known:
            found[index] = ColumnRole.DETAIL
    for index in range(1, len(titles)):
        # Un libellé déborde parfois sur les colonnes suivantes, qui n'ont pas d'intitulé.
        goes_on = found.get(index - 1) in _TEXTS and contents[index].may_be_a_label
        if index not in found and not titles[index] and goes_on:
            found[index] = ColumnRole.DETAIL
