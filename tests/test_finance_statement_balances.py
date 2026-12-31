"""Quel solde d'un relevé est celui du compte, et ce qu'il prouve.

Ce solde est montré en grand, puis enregistré : un « solde moyen » ou un « solde à venir » pris pour
lui serait un faux chiffre que rien ne contredit.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_statement import BalanceCheck, LineDoubt, StatementPart
from tests._finance import TODAY
from tests._statement_text import amounts, doubts, labels, only_part

_RIGHT, _WRONG, _IMPOSSIBLE = BalanceCheck.RIGHT, BalanceCheck.WRONG, BalanceCheck.IMPOSSIBLE
_OPERATIONS = "03/12/2026;SALAIRE;1850,00\n14/12/2026;LOYER;-650,00\n24/12/2026;CAFE;-4,10"
_TABLE = f"Date;Libellé;Montant\n{_OPERATIONS}"
_LABELS = ["SALAIRE", "LOYER", "CAFE"]


def _closing(part: StatementPart) -> tuple[str, str] | None:
    """Solde d'arrivée et son jour."""
    return None if part.closing is None else (str(part.closing), str(part.closing_day))


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        ("Počáteční stav účtu k 01.12.2026", "Koncový stav účtu k 28.12.2026"),
        ("Počiatočný zostatok", "Konečný zostatok"),
        ("Početno stanje", "Završno stanje"),
        ("Začetno stanje", "Končno stanje"),
        ("Sold inițial", "Sold final"),
        ("Açılış bakiyesi", "Kapanış bakiyesi"),
        ("Açılış bakiyesi", "Bakiye"),
        ("Saldo początkowe", "Saldo końcowe"),
        ("Nyitó egyenleg", "Záró egyenleg"),
    ],
)
def test_both_balances_are_known_in_many_languages(opening: str, closing: str) -> None:
    above = f"{opening}: 100,00\n{closing}: 1295,90\n\n{_TABLE}"
    lines = _OPERATIONS.replace("\n", ";\n")
    ends = (f"01/12/2026;{opening};;100,00", f"28/12/2026;{closing};;1295,90")
    inside = "\n".join(["Date;Libellé;Montant;Solde", ends[0], f"{lines};", ends[1]])
    for text in (above, inside):
        part = only_part(text)
        assert (labels(part), part.check, part.closing) == (_LABELS, _RIGHT, Decimal("1295.90"))


# ─── Un solde qui n'est pas celui du compte ───────────────────────────────────


@pytest.mark.parametrize(
    "other",
    [
        *("Solde moyen", "Solde minimum", "Solde maximum", "Solde disponible", "Solde autorisé"),
        *("Solde prévisionnel", "Solde prévu", "Solde à venir", "Solde moyen créditeur"),
        *("Average daily balance", "Minimum balance", "Available balance", "Projected balance"),
        *("Expected balance", "Forecast balance", "Mean balance"),
        *("Durchschnittlicher Saldo", "Verfügbarer Kontostand", "Voraussichtlicher Kontostand"),
        *("Saldo medio", "Saldo disponible", "Saldo previsto", "Saldo disponibile", "Saldo mínimo"),
        *("Saldo médio", "Saldo disponível", "Gemiddeld saldo", "Beschikbaar saldo"),
        *("Disponibelt saldo", "Disponibel saldo", "Tillgängligt saldo", "Käytettävissä saldo"),
        *("Dostępne saldo", "Vaba jääk", "Pieejamais atlikums"),
    ],
)
def test_another_balance_is_not_the_one_of_the_account(other: str) -> None:
    above = only_part(f"Solde;1195,90\n{other};6195,90\n\n{_TABLE}")
    assert above.closing == Decimal("1195.90")
    assert only_part(f"{other} : 6 195,90 €\n\n{_TABLE}").closing is None
    # Sous les opérations, sans jour : ni un solde, ni une opération.
    under = only_part(f"{_TABLE}\n;{other};6195,90\n;Solde;1195,90")
    assert (labels(under), under.closing) == (_LABELS, Decimal("1195.90"))


@pytest.mark.parametrize(
    "other", ["28/12/2026;SOLDE MOYEN;1523,40", "28/12/2026;SOLDE DISPONIBLE;;1523,40"]
)
def test_another_balance_with_a_day_is_not_an_operation_either(other: str) -> None:
    lines = "\n".join(f"{line};" for line in _TABLE.splitlines())
    part = only_part(f"{lines.replace('Montant;', 'Montant;Solde')}\n{other}")
    assert (labels(part), part.closing, any(doubts(part))) == (_LABELS, None, False)


def test_an_operation_may_speak_of_a_balance_and_of_what_was_planned() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;SALAIRE;1850,00
        14/12/2026;SOLDE TRAVAUX PREVUS;-650,00
        24/12/2026;CAFE;-4,10
    """)
    assert labels(part) == ["SALAIRE", "SOLDE TRAVAUX PREVUS", "CAFE"]


@pytest.mark.parametrize("is_last", [True, False])
@pytest.mark.parametrize("day", ["", " au 28/12/2026"])
def test_the_balance_of_another_account_does_not_replace_the_one_of_this_one(
    is_last: bool, day: str
) -> None:
    own, other = f"Solde compte courant{day};1195,90", f"Solde livret A{day};5000,00"
    written = f"{own}\n{other}" if is_last else f"{other}\n{own}"
    assert only_part(f"{written}\n\n{_TABLE}").closing == Decimal("1195.90")


@pytest.mark.parametrize("way", [1, -1])
def test_the_opening_balance_of_another_account_does_not_replace_it_either(way: int) -> None:
    written = ["Previous balance;0,00", "Previous balance livret A;5000,00"][::way]
    part = only_part("\n".join([*written, "New balance;1195,90", "", _TABLE]))
    assert (part.check, part.closing) == (_RIGHT, Decimal("1195.90"))


def test_a_balance_said_with_unknown_words_is_better_than_none() -> None:
    part = only_part(f"Ancien solde;0,00\nSolde de votre Eurocompte;1195,90\n\n{_TABLE}")
    assert (part.check, part.closing) == (_RIGHT, Decimal("1195.90"))


# ─── Un solde à venir ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("is_oldest_first", [True, False])
def test_a_balance_of_a_day_to_come_is_only_a_forecast(is_oldest_first: bool) -> None:
    lines = _OPERATIONS.splitlines()[:: 1 if is_oldest_first else -1]
    text = "\n".join(
        [
            "Solde au 28/12/2026 : 1 195,90 €",
            "Solde au 05/01/2027 : 545,90 €",
            "",
            "Date;Libellé;Montant",
            *lines,
        ]
    )
    assert _closing(only_part(text)) == ("1195.90", "2026-12-28")
    # Lu une semaine plus tard, ce n'en est plus une.
    assert _closing(only_part(text, today=date(2027, 1, 6))) == ("545.90", "2027-01-05")


def test_the_balance_of_the_end_of_the_month_may_be_read_before_it() -> None:
    """La personne demande tout décembre le 29 : sa banque écrit « au 31 »."""
    part = only_part(f"""
        Ancien solde au 30/11/2026;0,00
        Solde final au 31/12/2026;1165,90

        {_TABLE}
        31/12/2026;EAU;-30,00
    """)
    assert (part.check, _closing(part)) == (_RIGHT, ("1165.90", str(TODAY)))


def test_a_balance_does_not_count_an_operation_to_come() -> None:
    part = only_part(f"""
        Ancien solde au 30/11/2026;0,00
        Solde au 28/12/2026;1195,90

        {_TABLE}
        04/01/2027;EAU;-30,00
    """)
    assert (part.check, _closing(part)) == (_RIGHT, ("1195.90", "2026-12-28"))


def test_the_balance_of_an_operation_to_come_is_a_forecast_too() -> None:
    text = """
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;1850,00
        20/12/2026;CAFE;-4,10;1845,90
        24/12/2026;EAU;-30,00;1815,90
        04/01/2027;LOYER;-650,00;1165,90
    """
    part = only_part(text)
    assert (part.check, _closing(part)) == (_RIGHT, ("1815.90", "2026-12-24"))
    assert doubts(part) == [(), (), (), (LineDoubt.LATER,)]
    assert _closing(only_part(text, today=date(2027, 1, 6))) == ("1165.90", "2027-01-04")


# ─── Un découvert ─────────────────────────────────────────────────────────────


def test_an_overdraft_is_negative() -> None:
    part = only_part("""
        Date;Description;Amount;Balance
        03/12/2026;SALAIRE;100.00;800.00 OD
        14/12/2026;LOYER;-650.00;1450.00 OD
        24/12/2026;CAFE;-4.10;1454.10 O/D
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("-1454.10"))


@pytest.mark.parametrize(
    "sentence",
    ["Closing balance;1454.10 OD", "Closing balance: 1,454.10 OD", "Closing balance 1,454.10 DR"],
)
def test_an_overdraft_is_negative_in_a_sentence_too(sentence: str) -> None:
    assert only_part(f"{sentence}\n\n{_TABLE}").closing == Decimal("-1454.10")


# ─── Une opération que le solde ne compte pas encore ──────────────────────────

_PENDING = """
28/12/2026;HOTEL;-120,00;
24/12/2026;ELECTRICITE;-60,00;1228,00
20/12/2026;CAFE;-12,00;1288,00
14/12/2026;LOYER;-650,00;1300,00
03/12/2026;SALAIRE;1850,00;1950,00
01/12/2026;EAU;-30,00;100,00
"""


@pytest.mark.parametrize("is_oldest_first", [True, False])
def test_a_recent_operation_without_balance_is_not_a_gap(is_oldest_first: bool) -> None:
    lines = _PENDING.split()[:: -1 if is_oldest_first else 1]
    part = only_part("\n".join(["Date;Libellé;Montant;Solde", *lines]))
    assert (part.check, part.gap, len(part.operations)) == (_RIGHT, None, 6)
    assert _closing(part) == ("1228.00", "2026-12-24")
    assert part.uncounted == Decimal("-120.00")
    assert not any(doubts(part))


def test_a_recent_operation_without_balance_leaves_a_mixed_up_day_right() -> None:
    """Des banques n'écrivent pas les opérations d'un même jour dans l'ordre."""
    part = only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;1950,00
        14/12/2026;CAFE;-12,00;1228,00
        14/12/2026;ELECTRICITE;-60,00;1240,00
        14/12/2026;LOYER;-650,00;1300,00
        28/12/2026;HOTEL;-120,00;
    """)
    assert (part.check, _closing(part)) == (_RIGHT, ("1228.00", "2026-12-14"))


def test_a_mistake_before_the_last_balance_is_still_seen() -> None:
    part = only_part(f"Date;Libellé;Montant;Solde{_PENDING.replace('-12,00', '-13,00')}")
    assert (part.check, part.gap, part.closing) == (_WRONG, Decimal("1.00"), Decimal("1228.00"))


def test_the_balance_proves_nothing_of_what_it_does_not_count() -> None:
    part = only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;1950,00
        14/12/2026;LOYER;650,00;1300,00
        20/12/2026;CAFE;12,00;1288,00
        24/12/2026;ELECTRICITE;60,00;1228,00
        28/12/2026;MARTIN;120,00;
    """)
    assert (part.check, amounts(part)[-1]) == (_RIGHT, "120.00")
    assert doubts(part)[1:] == [(), (), (), (LineDoubt.NO_SIGN,)]
    balance = only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;1950,00
        14/12/2026;SOLDE LOYER;-650,00;1300,00
        20/12/2026;CAFE;-12,00;1288,00
        28/12/2026;SOLDE LOYER;-120,00;
    """)
    assert (balance.check, doubts(balance)) == (_RIGHT, [(), (), (), (LineDoubt.BALANCE,)])


def test_the_opening_balance_is_recognised_before_a_recent_operation_too() -> None:
    part = only_part("""
        Date;Libellé;Montant;Solde
        30/11/2026;SOLDE REPRIS;150,00;150,00
        03/12/2026;SALAIRE;100,00;250,00
        24/12/2026;CAFE;-4,10;245,90
        28/12/2026;HOTEL;-20,00;
    """)
    assert (part.check, labels(part)) == (_RIGHT, ["SALAIRE", "CAFE", "HOTEL"])


def test_balances_that_only_count_a_few_operations_prove_nothing() -> None:
    lines = """
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;1950,00
        14/12/2026;LOYER;-650,00;1300,00
        20/12/2026;CAFE;-12,00;
        24/12/2026;ELECTRICITE;-60,00;
        28/12/2026;HOTEL;-120,00;
    """
    part = only_part(lines)
    # Le dernier solde écrit reste vrai, à son jour.
    assert (part.check, _closing(part)) == (_IMPOSSIBLE, ("1300.00", "2026-12-14"))
    # Écrit à part, celui du jour vaut mieux.
    later = only_part(f"Solde au 28/12/2026;1108,00\n\n{lines}")
    assert (later.check, _closing(later)) == (_IMPOSSIBLE, ("1108.00", "2026-12-28"))


# ─── Deux soldes écrits, et une opération qui manque ──────────────────────────


def _with_ends(opening: str, closing: str) -> str:
    return f"""
        {opening}
        {closing}

        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;1850,00;2800,00
        14/12/2026;LOYER;-650,00;2150,00
        24/12/2026;CAFE;-4,10;2145,90
    """


def test_the_first_operation_is_missing_when_the_written_balances_say_so() -> None:
    """Chaque solde suit le précédent, mais 1000,00 et 1850,00 ne font pas 2800,00."""
    closing = "Nouveau solde au 28/12/2026;2145,90"
    part = only_part(_with_ends("Ancien solde au 30/11/2026;1000,00", closing))
    assert (part.check, part.gap, part.closing) == (_WRONG, Decimal("50.00"), Decimal("2145.90"))
    right = only_part(_with_ends("Ancien solde au 30/11/2026;950,00", closing))
    assert (right.check, right.gap) == (_RIGHT, None)


def test_the_balance_of_the_line_above_the_first_operation_counts_too() -> None:
    text = """
        Date;Libellé;Montant;Solde
        30/11/2026;ANCIEN SOLDE;;{}
        03/12/2026;SALAIRE;1850,00;2800,00
        14/12/2026;LOYER;-650,00;2150,00
        24/12/2026;CAFE;-4,10;2145,90
    """
    part = only_part(text.format("1000,00"))
    assert (part.check, part.gap, labels(part)) == (_WRONG, Decimal("50.00"), _LABELS)
    assert only_part(text.format("950,00")).check is _RIGHT


def test_a_balance_repeated_at_the_bottom_is_not_the_opening_one() -> None:
    """Une banque portugaise écrit son dernier solde sous l'opération la plus ancienne."""
    part = only_part("""
        Date;Libellé;Montant;Solde
        24/12/2026;CAFE;-4,10;1195,90
        14/12/2026;LOYER;-650,00;1200,00
        03/12/2026;SALAIRE;1850,00;1850,00
        ;;Solde comptable;1195,90
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("1195.90"))


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        # Le solde de départ d'un autre compte, ou d'un autre mois : les lignes, elles, se suivent.
        ("Ancien solde;5000,00", ""),
        ("Ancien solde au 31/10/2026;5000,00", "Nouveau solde au 30/11/2026;950,00"),
    ],
)
def test_a_written_balance_that_does_not_match_the_lines_proves_nothing(
    opening: str, closing: str
) -> None:
    part = only_part(_with_ends(opening, closing))
    assert (part.check, part.closing) == (_RIGHT, Decimal("2145.90"))
