"""Reconnaît le nom d'un compte écrit sans son numéro : « Compte courant », « Livret A ».

Deux tableaux sous deux noms sont deux comptes. Sous le même nom, ou sans nom, c'est le même : des
banques répètent leurs intitulés à chaque page, ou à chaque mois.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from modules.finance_tracker.use_cases.read_surroundings import (
    Row,
    balance_said_in,
    without_dates,
)
from modules.finance_tracker.use_cases.statement_cells import read_sum, read_text
from shared.table_cells import Habits, month_number, simple_text

# « Compte » seul ne dit pas lequel : « Opérations du compte » est aussi écrit au-dessus du même.
_KIND = re.compile(
    r"\b(?:livret\w*|epargne|ldds?|pel|cel|checking|chequing|savings?|saver|isa|sparbuch"
    r"|tagesgeld\w*|festgeld\w*|ahorros?|risparmio|poupanca|opsparing|oszczednosc\w*"
    r"|compte (?:courant|joint|commun|perso\w*|pro\w*|titres|(?:de )?cheques?|(?:de |a )?depots?)"
    r"|(?:current|joint|deposit|everyday|personal|business) account"
    r"|cuenta (?:corriente|nomina)|conto (?:corrente|deposito)|conta (?:corrente|a ordem)"
    r"|\w{3,}konto|\w{3,}rekening|\w{3,}tili)\b"
)
# Les onglets d'un classeur que la personne tient elle-même.
_ALONE = frozenset("courant joint commun perso personnel pro giro current personal".split())
# « Compte ; Livret A », « Account name ; Savings » : le nom est à côté.
_BESIDE = re.compile(
    r"(?:(?:nom|intitule|libelle) du )?compte|account(?: name)?|konto(?:name)?|cuenta|conto|conta"
    r"|rekening"
)
# Au-delà, c'est une phrase, comme une publicité pour un livret.
_MOST_WORDS = 6
# « Livret A : 5 150,00 », « Livret jeune à 3 % », « Ouvrez un livret A ! ».
_NOT_A_TITLE = re.compile(r"\d[.,]\d|[€$£%!?]")
_YEAR = re.compile(r"(?:19|20)\d{2}")
# « Livret A du 01/12/2026 au 31/12/2026 », sans ses dates.
_BEFORE_DATES = frozenset(("", *"du au de le from to vom bis zum del al dal".split()))
_HABITS = Habits()


def title_in(line: Row) -> str:
    """Nom du compte écrit dans une ligne, sans son mois ni son année, vide s'il n'y en a pas.

    Args:
        line: Ses cellules remplies. « Virement livret A ; 200,00 » est une opération : un nom n'a
            jamais de somme à côté de lui.
    """
    if not 0 < len(line) <= 2 or any(read_sum(cell, _HABITS) is not None for cell in line):
        return ""
    first, *others = (without_dates(read_text(cell)) for cell in line)
    if others and _BESIDE.fullmatch(simple_text(first)):
        return _without_period(others[0])
    title = _without_period(first)
    plain = simple_text(title)
    is_long = len(plain.split()) > _MOST_WORDS
    if is_long or _NOT_A_TITLE.search(first) or balance_said_in(title):
        return ""
    return title if plain in _ALONE or _KIND.search(plain) else ""


def titles_in(rows: Iterable[Row]) -> list[str]:
    """Noms de comptes écrits au-dessus d'un tableau, dans l'ordre.

    Args:
        rows: Les lignes écrites avant lui.
    """
    lines = ([cell for cell in row if cell != ""] for row in rows)
    return [title for line in lines if (title := title_in(line))]


def name_accounts(numbers: Sequence[str], titles: Sequence[Sequence[str]]) -> list[str]:
    """Nom du compte de chaque tableau, vide si un seul compte est nommé, et sans son numéro.

    Args:
        numbers: Numéro du compte écrit au-dessus de chaque tableau, vide s'il n'y est pas.
        titles: Noms sans numéro écrits au-dessus de chaque tableau. Le dernier est le plus proche.
    """
    names, name, title = [], "", ""
    # « COMPTE COURANT » est « Compte courant ».
    spelled: dict[str, str] = {}
    for number, written in zip(numbers, titles, strict=True):
        own = spelled.setdefault(simple_text(written[-1]), written[-1]) if written else title
        if number or own != title:
            name = number or own
        title = own
        names.append(name)
    is_needed = any(numbers) or len({*names} - {""}) > 1
    return names if is_needed else [""] * len(names)


def _without_period(text: str) -> str:
    """« Compte courant décembre 2026 » : le même compte que celui de novembre."""
    kept = [word for word in text.split() if not (_YEAR.fullmatch(word) or _is_a_month(word))]
    while kept and simple_text(kept[-1]) in _BEFORE_DATES:
        kept.pop()
    return " ".join(kept).strip(" :;-–—")


def _is_a_month(word: str) -> bool:
    return month_number(simple_text(word)) is not None
