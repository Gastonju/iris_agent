"""Lit ce qui est écrit autour du tableau d'un relevé : ses soldes, son compte et sa devise."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from modules.finance_tracker.use_cases.column_titles import NOT_THE_BALANCE
from modules.finance_tracker.use_cases.statement_cells import read_day, read_sum, read_text
from modules.finance_tracker.use_cases.statement_currency import currency_in_sentence
from shared.table_cells import Cell, Habits, simple_text

Row = Sequence[Cell]


class LineKind(Enum):
    """Une ligne d'un tableau qui n'est pas une opération."""

    OPENING = auto()
    CLOSING = auto()
    # Un solde, sans dire s'il est de départ ou d'arrivée.
    BALANCE = auto()
    TOTAL = auto()


_BALANCES = frozenset(
    """
    solde soldes balance balances saldo saldos kontostand jaak atlikums atlikumas likutis bestand
    zustatek egyenleg
    """.split()
)
# « Algsaldo », « Beginsaldo » : le solde et son moment en un seul mot.
_OPENING_BALANCES = frozenset(
    "algsaldo algjaak beginsaldo anfangssaldo anfangsbestand startsaldo ingangssaldo".split()
)
_CLOSING_BALANCES = frozenset(
    "loppsaldo loppjaak eindsaldo endsaldo schlusssaldo schlussaldo endbestand slutsaldo".split()
)
_OPENING = frozenset(
    """
    ancien ancienne initial initiale precedent anterieur depart debut opening beginning starting
    start previous prior old brought alter alten inicial anterior iniziale precedente vorig vorige
    oud alg sakuma pradinis ingaende inngaende
    """.split()
)
_CLOSING = frozenset(
    """
    nouveau nouvel final finale arrivee fin closing ending end new current actuel actual attuale
    neuer neuen letzter letzten aktueller nieuw nieuwe huidig laatste lopp beigu galutinis utgaende
    carried
    """.split()
)
_LINKS = frozenset(
    """
    au du le la les de des en a as of on at the and et y e per vom am zum al del il alla op
    euros euro eur date datum data fecha compte comptable contable contabile account courant votre
    your crediteur debiteur reporte report reporter forward
    """.split()
)
# « Report », « Übertrag » : une page de relevé reprend la somme de la précédente.
_TOTALS = frozenset(
    """
    total totaux totals totale totali totaal summe gesamt gesamtsumme suma kokku subtotal report
    reporter ubertrag
    """.split()
)
_AROUND_TOTALS = frozenset(
    """
    sous sub general generale operations operation mouvements transactions debit debits credit
    credits periode period mois month montant montants amount number nombre
    """.split()
)
# Des banques datent la ligne qui additionne les mouvements : elle n'est pas une opération.
_TURNOVERS = frozenset("kaive turnover apgrozijums apyvarta".split())
# « New Balance » : un solde sous un tableau, une marque de chaussures à côté d'une date.
_ALSO_A_SHOP = frozenset({"new", "balance"})
_IN_A_TOTAL = _TOTALS | _AROUND_TOTALS | _LINKS
_IN_A_BALANCE = _BALANCES | _OPENING_BALANCES | _CLOSING_BALANCES | _OPENING | _CLOSING | _LINKS
_ACCOUNT = re.compile(
    r"\b(?:compte|account|cuenta|conto|conta|rekening\w*|livret|iban)\b|konto(?!stand|auszug)"
)
# « Relevé de compte n° 202612 » : ce numéro change chaque mois.
_NOT_THE_ACCOUNT = re.compile(r"\b(?:releve\w*|statement\w*|extracto|estratto|afschrift\w*)\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
_NUMBER_OF_ACCOUNT = re.compile(r"(?:[\dXx*•]{2,}[ .-]?){2,}")
_PART_OF_A_NUMBER = re.compile(r"[A-Z*•-]*\d[A-Z\d*•-]*|[*•]+")
_LEAST_DIGITS_OF_ACCOUNT = 4
# « - 1 234 567,89 euros » tient dedans. Au-delà, un texte absurde prendrait des secondes.
_LONGEST_SUM = 40
_DATE = re.compile(r"\b(?:\d{1,2}([./-])\d{1,2}\1(?:\d{4}|\d{2})|\d{4}([./-])\d{1,2}\2\d{1,2})\b")
# Un nombre à la fin d'une phrase n'est une somme qu'avec des décimales ou une devise.
_SUM_AT_THE_END = re.compile(
    r"([-−+(]?\s*\d[\d\s.,'’]*[.,]\d{2,3}\)?\s*(?:€|£|\$|[A-Z]{3}|euros?)?"
    r"|[-−+(]?\s*\d[\d\s.,'’]*\s*(?:€|£|\$|[A-Z]{3}|euros?))\s*-?\s*$"
)


@dataclass(frozen=True)
class WrittenBalance:
    """Un solde écrit en toutes lettres.

    Attributes:
        kind: De départ, d'arrivée, ou sans le dire.
        amount: Son montant.
        day: Son jour, `None` s'il n'est pas écrit.
    """

    kind: LineKind
    amount: Decimal = field(repr=False)
    day: date | None


@dataclass(frozen=True)
class Surroundings:
    """Ce que dit le texte autour d'un tableau.

    Attributes:
        name: Nom ou numéro du compte, vide s'il n'y est pas.
        currency: Sa devise, `None` si rien ne la dit, ou s'il y en a plusieurs.
        balances: Les soldes, dans l'ordre où ils sont écrits.
    """

    name: str = field(repr=False)
    currency: str | None
    balances: tuple[WrittenBalance, ...]


def read_surroundings(rows: Iterable[Row], habits: Habits) -> Surroundings:
    """Lit les lignes écrites avant ou après un tableau.

    Args:
        rows: Ces lignes.
        habits: Comment le relevé écrit ses nombres et ses dates.
    """
    lines = [[cell for cell in row if read_text(cell)] for row in rows]
    found = {code for line in lines for cell in line if (code := currency_in_sentence(cell))}
    day = next((day for line in lines if (day := _day_alone(line, habits))), None)
    return Surroundings(
        name=next((name for line in lines if (name := name_in(line, habits))), ""),
        currency=found.pop() if len(found) == 1 else None,
        balances=tuple(
            balance
            for line in lines
            if (balance := balance_in(line, habits, day) or balance_by_a_number(line, habits))
        ),
    )


def kind_of_line(text: str, is_dated: bool) -> LineKind | None:
    """Ce que dit un texte qui n'est pas celui d'une opération.

    Args:
        text: « Solde au 28/12/2026 », « Total »… Un seul mot de plus, comme dans « Solde de tout
            compte », et c'est une opération.
        is_dated: Vrai si la ligne a un jour. « Total » n'est alors plus une addition, mais une
            station-service.

    Returns:
        `None` pour une opération.
    """
    words = {word for word in simple_text(_DATE.sub(" ", text)).split() if not word.isdigit()}
    if words & _TURNOVERS and words <= _TURNOVERS | _IN_A_TOTAL:
        return LineKind.TOTAL
    if is_dated and words == _ALSO_A_SHOP:
        return None
    if not is_dated and words & _TOTALS and words <= _IN_A_TOTAL:
        return LineKind.TOTAL
    return _kind_of_balance(words) if words <= _IN_A_BALANCE else None


def name_in(line: Row, habits: Habits) -> str:
    """Nom ou numéro du compte écrit dans une ligne, vide s'il n'y est pas.

    Args:
        line: Ses cellules remplies.
        habits: Comment le relevé écrit ses dates.
    """
    for at, cell in enumerate(line):
        text = read_text(cell)
        plain = simple_text(text)
        if not _ACCOUNT.search(plain) or _NOT_THE_ACCOUNT.search(plain):
            continue
        if _kind_of_balance(set(plain.split())) is not None:
            continue
        # « Compte de dépôt n° 12345678901 », ou « Numéro de compte » puis « 1234567X020 ».
        for candidate in (text, *map(read_text, line[at + 1 : at + 2])):
            if read_day(candidate, habits) is None and _has_a_number(candidate):
                return candidate.strip(" :;")
    if balance_by_a_number(line, habits) is None:
        return ""
    return next(filter(_is_a_number_of_account, map(read_text, line)), "")


def _has_a_number(text: str) -> bool:
    number = _IBAN.search(text) or _NUMBER_OF_ACCOUNT.search(_DATE.sub(" ", text))
    return number is not None and sum(map(str.isdigit, number[0])) >= _LEAST_DIGITS_OF_ACCOUNT


def _kind_of_balance(words: set[str]) -> LineKind | None:
    if words & _OPENING_BALANCES:
        return LineKind.OPENING
    if words & _CLOSING_BALANCES:
        return LineKind.CLOSING
    if not words & _BALANCES or NOT_THE_BALANCE.search(" ".join(words)):
        return None
    if words & _OPENING:
        return LineKind.OPENING
    return LineKind.CLOSING if words & _CLOSING else LineKind.BALANCE


def _day_alone(line: Row, habits: Habits) -> date | None:
    """Jour d'une ligne « Date ; 28/12/2026 », qui vaut pour le solde écrit à côté."""
    if len(line) != 2 or simple_text(str(line[0])) not in ("date", "datum", "fecha", "data"):
        return None
    return read_day(line[1], habits)


def balance_by_a_number(line: Row, habits: Habits) -> WrittenBalance | None:
    """Solde d'une ligne qui ne dit qu'un compte, un jour et une somme, `None` pour toute autre.

    Args:
        line: Ses cellules remplies : « Compte de chèques », « ****0123 », « 28/12/2026 » et
            « 1 234,56 ».
        habits: Comment le relevé écrit ses nombres et ses dates.
    """
    days, amounts, has_number = [], [], False
    for cell in line:
        text = read_text(cell)
        if (day := read_day(cell, habits)) is not None:
            days.append(day)
        elif _is_a_number_of_account(text):
            has_number = True
        elif (amount := read_sum(cell, habits)) is not None:
            amounts.append(amount)
        elif not _ACCOUNT.search(simple_text(text)):
            return None
    if not (days and amounts and has_number):
        return None
    return WrittenBalance(LineKind.BALANCE, amounts[-1], days[-1])


def _is_a_number_of_account(text: str) -> bool:
    """Vrai pour « 0001234X020 », « ****0123 » ou un IBAN, faux pour « 1 234,56 »."""
    return all(map(_PART_OF_A_NUMBER.fullmatch, text.split())) and _has_a_number(text)


def balance_in(line: Row, habits: Habits, usual_day: date | None) -> WrittenBalance | None:
    """Solde écrit dans une ligne de texte, `None` s'il n'y en a pas.

    Args:
        line: Ses cellules remplies.
        habits: Comment le relevé écrit ses nombres et ses dates.
        usual_day: Son jour, quand la ligne ne le dit pas.
    """
    for at, cell in enumerate(line):
        text = read_text(cell)
        words = set(simple_text(text).split())
        kind = _kind_of_balance(words)
        if kind is None or "francs" in words:
            continue
        after = line[at + 1 :]
        written = _SUM_AT_THE_END.search(_DATE.sub(" ", text)[-_LONGEST_SUM:])
        amounts = [read_sum(cell, habits) for cell in after if read_day(cell, habits) is None]
        amount = read_sum(written[0], habits) if written else None
        amount = next((found for found in (amount, *amounts) if found is not None), None)
        if amount is None:
            continue
        in_text = _DATE.search(text)
        days = (read_day(cell, habits) for cell in (in_text[0] if in_text else "", *after))
        day = next((day for day in days if day), usual_day)
        return WrittenBalance(kind, -abs(amount) if "debiteur" in words else amount, day)
    return None
