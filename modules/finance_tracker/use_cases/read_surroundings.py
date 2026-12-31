"""Lit ce qui est écrit autour du tableau d'un relevé : ses soldes, son compte et sa devise."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from itertools import pairwise

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.column_titles import NOT_THE_BALANCE, TITLES
from modules.finance_tracker.use_cases.statement_cells import (
    has_letters,
    read_day,
    read_sum,
    read_text,
)
from modules.finance_tracker.use_cases.statement_currency import currency_in_sentence
from shared.table_cells import Cell, Habits, month_number, simple_text

Row = Sequence[Cell]


class LineKind(Enum):
    """Une ligne d'un tableau qui n'est pas une opération."""

    OPENING = auto()
    CLOSING = auto()
    # Un solde, sans dire s'il est de départ ou d'arrivée.
    BALANCE = auto()
    # Un solde ou un total, ou une opération qui porte ce nom.
    MAYBE_BALANCE = auto()
    # Un total, ou un solde qui n'est pas celui du compte : rien à en retenir.
    TOTAL = auto()


_BALANCES = frozenset(
    """
    solde soldes balance balances saldo saldos kontostand jaak atlikums atlikumas likutis bestand
    zustatek zostatok stav egyenleg stanje sold bakiye bakiyesi
    """.split()
)
# « Algsaldo », « Beginsaldo » : le solde et son moment en un seul mot.
_OPENING_BALANCES = frozenset(
    """
    algsaldo algjaak alkusaldo beginsaldo anfangssaldo anfangsbestand startsaldo ingangssaldo
    saldovortrag vortrag
    """.split()
)
# Celui du soir, ou du bas de la page, en fait partie : le dernier est le solde d'arrivée.
_CLOSING_BALANCES = frozenset(
    """
    loppsaldo loppjaak loppusaldo eindsaldo endsaldo schlusssaldo schlussaldo endbestand slutsaldo
    tagessaldo tagesendsaldo dagsaldo zwischensaldo
    """.split()
)
_ANY_BALANCE = _BALANCES | _OPENING_BALANCES | _CLOSING_BALANCES
_OPENING = frozenset(
    """
    ancien ancienne initial initiale precedent anterieur depart debut opening beginning starting
    start previous prior old brought alter alten inicial anterior iniziale precedente vorig vorige
    oud alg sakuma pradinis ingaende inngaende ouverture vorheriger last poczatkowe pocatecni nyito
    pociatocny pocetno zacetno acilis
    """.split()
)
_CLOSING = frozenset(
    """
    nouveau nouvel final finale arrivee fin closing ending end new current actuel actual attuale
    neuer neuen letzter letzten aktueller nieuw nieuwe huidig laatste lopp beigu galutinis utgaende
    carried next cloture fermeture koncowe konecny koncovy zaro zavrsno koncno kapanis
    jour journee journalier daily day dia diario giorno giornaliero dag dagens
    """.split()
)
_LINKS = frozenset(
    """
    au du le la les de des en a as of on at the and et y e per vom am zum al del il alla op
    euros euro eur date datum data fecha compte comptable contable contabile account courant votre
    your crediteur debiteur reporte report reporter forward d l votre notre faveur mois periode
    extrait releve statement from to auszug nr um uhr dein ihr ihren zu gunsten lasten su favor
    vostro nostro credit debit credito debito em contabilistico afschrift der do da van for conta
    cuenta conto uctu k
    """.split()
)
# « Solde débiteur », « zu Ihren Lasten » : la personne doit cet argent, sans signe moins.
_OWED = frozenset("debiteur debito lasten".split())
# Seuls à côté d'une date, ces mots sont un solde, un magasin ou un virement entre amis.
_ALSO_AN_OPERATION = _BALANCES | frozenset("new du de le compte account vortrag".split())
# « Report », « Übertrag » : une page de relevé reprend la somme de la précédente.
_TOTALS = frozenset(
    """
    total totaux totals totale totali totaal totalt summe gesamt gesamtsumme insgesamt suma kokku
    subtotal razem lacznie ogolem celkem spolu osszesen yhteensa sammanlagt toplam viso kopa
    report reporter riporto riportare ubertrag
    """.split()
)
_AROUND_TOTALS = frozenset(
    """
    sous sub general generale operations operation mouvements transactions debit debits credit
    credits periode period mois month montant montants amount number nombre is closing ending final
    sigue anterior
    """.split()
)
# « Total deposits and additions » : seulement derrière le mot « total », car « Carte Total » est un
# achat.
_SUMMED = frozenset(
    """
    additions atm card cartes checks cheques electronic emis end fees fin in interest other page
    paiements payments prelevements purchases received recus sent statement subtractions transfers
    virements
    afgeschreven auf ausgange bijgeschreven blatt eingange movimenti movimentos movimientos umsatze
    von
    """.split()
) | {
    word
    for role in (ColumnRole.DEBIT, ColumnRole.CREDIT)
    for title in TITLES[role]
    for word in title.split()
}
_MOVEMENTS = frozenset(
    "mouvements movements operations transactions movimenti movimentos movimientos umsatze".split()
)
# Des banques datent la ligne qui additionne les mouvements : elle n'est pas une opération.
_TURNOVERS = frozenset("kaive turnover apgrozijums apyvarta".split())
# « B/F BALANCE », « BALANCE C/F » : reportée de la page d'avant, ou à la suivante.
_SHORT_FORMS = (
    (re.compile(r"\bb f\b"), "brought forward"),
    (re.compile(r"\bc f\b"), "carried forward"),
)
# « S A L D O » : une banque brésilienne espace les lettres de sa dernière ligne.
_SPACED_OUT = re.compile(r"\b(?:[a-z] ){3,}[a-z]\b")
_IN_A_TOTAL = _TOTALS | _AROUND_TOTALS | _LINKS
_IN_A_BALANCE = _ANY_BALANCE | _OPENING | _CLOSING | _LINKS
_ACCOUNT = re.compile(
    r"\b(?:compte|account|cuenta|conto|conta|rekening\w*|livret|iban)\b|konto(?!stand|auszug)"
)
# « Relevé de compte n° 202612 » : ce numéro change chaque mois.
_NOT_THE_ACCOUNT = re.compile(r"\b(?:releve\w*|statement\w*|extracto|estratto|afschrift\w*)\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
_NUMBER_OF_ACCOUNT = re.compile(r"(?:[\dXx*•]{2,}[ .-]?){2,}")
_PART_OF_A_NUMBER = re.compile(r"[A-Z*•-]*\d[A-Z\d*•-]*|[*•]+")
_LEAST_DIGITS_OF_ACCOUNT = 4
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
# « 5150,00 », « 1 645,90 » : pas des numéros. « 123.456.789 » et « 230-123456.01 » en sont.
_SUM = re.compile(r"(?<!\d)(?<!\d-)(?:\d{1,3}(?:[\s'’.,]\d{3}){1,4}|\d{1,12})[.,]\d{2}(?![\d.,])")
# « - 1 234 567,89 euros » tient dedans. Au-delà, un texte absurde prendrait des secondes.
_LONGEST_SUM = 40
_A_MONTH = r"([^\W\d_]{3,10})\.?"
_ORDINAL = r"(?:er|st|nd|rd|th)"
# « 30/11/2026 », « 2026-11-30 », « 1er décembre 2026 », « December 1, 2026 ».
_DATE = re.compile(
    r"\b(?:\d{1,2}([./-])\d{1,2}\1(?:\d{4}|\d{2})|\d{4}([./-])\d{1,2}\2\d{1,2}"
    rf"|\d{{1,2}}(?:{_ORDINAL}|\.)?\s?(?:de\s)?{_A_MONTH}\s?(?:de\s)?\d{{4}}"
    rf"|{_A_MONTH}\s\d{{1,2}}{_ORDINAL}?,?\s\d{{4}})\b",
    re.IGNORECASE,
)
_NOT_IN_A_DAY = re.compile(rf"(?<=\d){_ORDINAL}\b|\bde\b", re.IGNORECASE)
# Un nombre à la fin d'une phrase n'est une somme qu'avec des décimales ou une devise.
_SUM_AT_THE_END = re.compile(
    r"([-−+(]?\s*\d[\d\s.,'’]*[.,]\d{2,3}\)?\s*(?:€|£|\$|[A-Z]{3}|euros?|[CD]R|O/?D)?"
    r"|[-−+(]?\s*\d[\d\s.,'’]*\s*(?:€|£|\$|[A-Z]{3}|euros?))\s*-?\s*$"
)


@dataclass(frozen=True)
class WrittenBalance:
    """Un solde écrit en toutes lettres.

    Attributes:
        kind: De départ, d'arrivée, ou sans le dire.
        amount: Son montant.
        day: Son jour, `None` s'il n'est pas écrit.
        is_plain: Faux s'il est dit avec d'autres mots : « Solde livret A » n'est peut-être pas
            celui de ce compte.
    """

    kind: LineKind
    amount: Decimal = field(repr=False)
    day: date | None
    is_plain: bool = True


@dataclass(frozen=True)
class Surroundings:
    """Ce que dit le texte autour d'un tableau.

    Attributes:
        name: Nom ou numéro du compte, vide s'il n'y est pas.
        currency: Sa devise, `None` si rien ne la dit, ou s'il y en a plusieurs.
        balances: Les soldes, dans l'ordre où ils sont écrits.
        periods: Les périodes écrites sur une ligne, comme « Du 01/12/2026 au 31/12/2026 » : son
            premier et son dernier jour.
    """

    name: str = field(repr=False)
    currency: str | None
    balances: tuple[WrittenBalance, ...]
    periods: tuple[tuple[date, date], ...]


def read_surroundings(rows: Iterable[Row], habits: Habits) -> Surroundings:
    """Lit les lignes écrites avant ou après un tableau.

    Args:
        rows: Ces lignes.
        habits: Comment le relevé écrit ses nombres et ses dates.
    """
    lines = [[cell for cell in row if read_text(cell)] for row in rows]
    lines += [pair for titles, line in pairwise(lines) for pair in _under_titles(titles, line)]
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
        periods=tuple(period for line in lines if (period := _period_in(line, habits))),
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
    without_date = without_dates(text)
    named = [word for word in _words_of(without_date) if not word.isdigit()]
    words = set(named)
    if words & _TURNOVERS and words <= _TURNOVERS | _IN_A_TOTAL:
        return LineKind.TOTAL
    if words & _TOTALS and words <= (_IN_A_TOTAL | _SUMMED if named[0] in _TOTALS else _IN_A_TOTAL):
        if not is_dated or words & _MOVEMENTS:
            return LineKind.TOTAL
        return None if is_a_lone_total(text) else LineKind.MAYBE_BALANCE
    others = set(filter(NOT_THE_BALANCE.search, words))
    if others and words & _ANY_BALANCE and words - others <= _IN_A_BALANCE:
        return LineKind.TOTAL
    if is_dated and words & _ANY_BALANCE and words <= _ALSO_AN_OPERATION and without_date == text:
        return LineKind.MAYBE_BALANCE
    return _kind_of_balance(words) if words <= _IN_A_BALANCE else None


def is_a_lone_total(label: str) -> bool:
    """Vrai pour « Total » et rien d'autre : une station-service, ou la fin du relevé.

    Args:
        label: Le libellé. Le numéro d'une station ne compte pas.
    """
    return _said_in(label) == "total"


def balance_said_in(label: str) -> str:
    """Les mots d'un libellé qui parle d'un solde, même s'il en a qu'Iris ne connaît pas.

    Args:
        label: « Solde intermédiaire à fin novembre 2026 »… « Solde de tout compte » est un salaire.

    Returns:
        Ses mots sans ses nombres, vides s'il ne parle pas d'un solde.
    """
    said = _said_in(label)
    words = set(said.split())
    return "" if words.isdisjoint(_ANY_BALANCE) or words >= {"tout", "compte"} else said


def _said_in(label: str) -> str:
    return " ".join(word for word in _words_of(label) if not word.isdigit())


def _words_of(text: str) -> list[str]:
    plain = simple_text(text)
    for short, whole in _SHORT_FORMS:
        plain = short.sub(whole, plain)
    return _SPACED_OUT.sub(lambda found: found[0].replace(" ", ""), plain).split()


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
            if read_day(candidate, habits) is None and has_a_number(candidate):
                return candidate.strip(" :;")
    if balance_by_a_number(line, habits) is None:
        return ""
    return next(filter(_is_a_number_of_account, map(read_text, line)), "")


def has_a_number(name: str) -> bool:
    """Vrai si le nom d'un compte a son numéro. « Compte courant 2026 » n'en a pas.

    Ni un jour, ni une année, ni une somme n'en est un.

    Args:
        name: « Compte n° 00012345678 », un IBAN, « Livret A »…
    """
    others = _YEAR.sub(" ", _SUM.sub(" ", _DATE.sub(" ", name)))
    number = _IBAN.search(name) or _NUMBER_OF_ACCOUNT.search(others)
    return number is not None and sum(map(str.isdigit, number[0])) >= _LEAST_DIGITS_OF_ACCOUNT


def without_dates(text: str) -> str:
    """Un texte sans ses dates. « 12 factures 2026 » n'en est pas une.

    Args:
        text: « Solde au 1er décembre 2026 »…
    """
    return _DATE.sub(lambda found: " " if _is_a_date(found) else found[0], text)


def _is_a_date(found: re.Match[str]) -> bool:
    name = found[3] or found[4]
    return name is None or month_number(simple_text(name)) is not None


def _days_in(cell: Cell, habits: Habits) -> list[date]:
    """Jours écrits dans une cellule, ou dans une phrase : « Solde au 1er décembre 2026 »."""
    dates = (_NOT_IN_A_DAY.sub("", found[0]) for found in _DATE.finditer(read_text(cell)))
    days = [day for text in dates if (day := read_day(text, habits)) is not None]
    # Une date à elle seule s'écrit de bien plus de façons, comme « 01-DEC-2026 ».
    whole = None if days else read_day(cell, habits)
    return days if whole is None else [whole]


def _period_in(line: Row, habits: Habits) -> tuple[date, date] | None:
    """Période écrite dans une ligne, `None` si elle n'a pas exactement deux jours."""
    days = [day for cell in line for day in _days_in(cell, habits)]
    return (days[0], days[1]) if len(days) == 2 and days[0] < days[1] else None


def _kind_of_balance(words: set[str]) -> LineKind | None:
    # « Brought forward », « Report à nouveau » : le mot « solde » est parfois sous-entendu.
    is_brought = words >= {"brought", "forward"} or (
        words >= {"report", "nouveau"} and not words & _BALANCES
    )
    if words & _OPENING_BALANCES or is_brought:
        return LineKind.OPENING
    if words & _CLOSING_BALANCES or words >= {"carried", "forward"}:
        return LineKind.CLOSING
    if not words & _BALANCES or NOT_THE_BALANCE.search(" ".join(words)):
        return None
    if words & _OPENING:
        return LineKind.OPENING
    return LineKind.CLOSING if words & _CLOSING else LineKind.BALANCE


def _under_titles(titles: Row, line: Row) -> Iterable[list[Cell]]:
    """Chaque titre et sa somme : « Solde initial ; Solde final », puis deux montants dessous."""
    if len(titles) == len(line) > 1 and all(has_letters(read_text(title)) for title in titles):
        yield from map(list, zip(titles, line, strict=True))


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
    return all(map(_PART_OF_A_NUMBER.fullmatch, text.split())) and has_a_number(text)


def balance_in(line: Row, habits: Habits, usual_day: date | None) -> WrittenBalance | None:
    """Solde écrit dans une ligne de texte, `None` s'il n'y en a pas.

    Args:
        line: Ses cellules remplies.
        habits: Comment le relevé écrit ses nombres et ses dates.
        usual_day: Son jour, quand la ligne ne le dit pas.
    """
    for at, cell in enumerate(line):
        text = read_text(cell)
        words = set(_words_of(text))
        kind = _kind_of_balance(words)
        if kind is None or "francs" in words:
            continue
        after = line[at + 1 :]
        written = _SUM_AT_THE_END.search(without_dates(text)[-_LONGEST_SUM:])
        amounts = [read_sum(cell, habits) for cell in after if read_day(cell, habits) is None]
        amount = read_sum(written[0], habits) if written else None
        amount = next((found for found in (amount, *amounts) if found is not None), None)
        if amount is None:
            continue
        days = (*_days_in(text, habits), *(read_day(cell, habits) for cell in after))
        day = next((day for day in days if day), usual_day)
        is_owed = words & _OWED or words >= {"notre", "faveur"}
        is_plain = {word for word in words if not word[0].isdigit()} <= _IN_A_BALANCE
        return WrittenBalance(kind, -abs(amount) if is_owed else amount, day, is_plain)
    return None
