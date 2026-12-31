"""Ce que dit chaque ligne d'un relevé : une opération, un solde, un total, ou rien de sûr.

Une ligne prise pour une autre fausse les totaux sans que rien ne le montre : elle porte alors un
doute, et la personne la vérifie avant de la garder.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_statement import BalanceCheck, LineDoubt
from modules.finance_tracker.use_cases.read_surroundings import LineKind, kind_of_line
from tests._statement_text import amounts, doubts, labels, only_part, read

_RIGHT = BalanceCheck.RIGHT
_MAYBE_BALANCE, _NO_SIGN = (LineDoubt.BALANCE,), (LineDoubt.NO_SIGN,)
_UNKNOWN_STATUS, _TOO_WIDE = (LineDoubt.STATUS,), (LineDoubt.TOO_WIDE,)

# ─── Le signe d'un montant ────────────────────────────────────────────────────


@pytest.mark.parametrize("payment", ["1.850,00 CR", "1.850,00Cr", "+1.850,00"])
def test_what_has_no_mark_goes_out_when_only_what_comes_in_has_one(payment: str) -> None:
    """Une carte anglaise n'écrit « CR » que sur son paiement : le reste, ce sont des achats."""
    statement = read(f"""
        Date;Description;Montant
        03/12/2026;PAIEMENT RECU;{payment}
        14/12/2026;LOYER;650,00
        24/12/2026;BOULANGERIE;4,10
    """)
    (part,) = statement.parts
    assert amounts(part) == ["1850.00", "-650.00", "-4.10"]
    assert not any(doubts(part)) and not statement.asks_if_card


def test_what_has_no_mark_comes_in_when_only_what_goes_out_has_one() -> None:
    statement = read("""
        Date;Description;Montant
        03/12/2026;SALAIRE;1.850,00
        14/12/2026;LOYER;650,00 DR
    """)
    assert amounts(statement.parts[0]) == ["1850.00", "-650.00"]
    assert not any(doubts(statement.parts[0])) and not statement.asks_if_card


def test_a_sum_without_mark_among_both_kinds_is_doubtful() -> None:
    part = only_part("""
        Date;Description;Montant
        03/12/2026;PAIEMENT RECU;1.850,00 CR
        14/12/2026;LOYER;650,00
        20/12/2026;ASSURANCE;-30,00
    """)
    assert (amounts(part), doubts(part)) == (["1850.00", "650.00", "-30.00"], [(), _NO_SIGN, ()])


@pytest.mark.parametrize("sign", ["-", "+"])
@pytest.mark.parametrize("words", ["Total;", "28/12/2026;TOTAL DEBITS", "28/12/2026;SOLDE FINAL"])
def test_a_total_does_not_say_how_operations_are_signed(sign: str, words: str) -> None:
    part = only_part(f"""
        Date;Description;Montant
        21/12/2026;LIBRAIRIE;813,89
        22/12/2026;TELEPHONE;81,06
        {words};{sign}894,95
    """)
    assert (amounts(part)[:2], doubts(part)[:2]) == (["813.89", "81.06"], [_NO_SIGN, _NO_SIGN])


@pytest.mark.parametrize("last", ["NOUVEAU SOLDE", "SOLDE"])
def test_a_balance_without_mark_is_not_money_that_goes_out(last: str) -> None:
    part = only_part(f"""
        Date;Description;Montant
        01/12/2026;ANCIEN SOLDE;100,00
        03/12/2026;SALAIRE;+1.850,00
        14/12/2026;LOYER;650,00
        28/12/2026;{last};1.300,00
    """)
    assert (part.check, amounts(part)) == (_RIGHT, ["1850.00", "-650.00"])
    assert part.closing == Decimal("1300.00")


@pytest.mark.parametrize(
    "line",
    [";Total novembre;1200,00", "28/12/2026;TOTAL CREDITS;1200,00", "28/12/2026;CHEQUE; 101;-15"],
)
def test_what_may_not_be_an_operation_does_not_make_it_a_card(line: str) -> None:
    """« Est-ce une carte ? » : la question ne se pose pas pour un total ou un numéro de chèque."""
    statement = read(f"""
        Date;Libellé;Montant
        03/12/2026;SALAIRE;1850,00
        14/12/2026;LOYER;-650,00
        24/12/2026;BOULANGERIE;-4,10
        {line}
    """)
    assert not statement.asks_if_card and len(statement.parts[0].operations) == 4


def test_a_date_that_cannot_be_read_does_not_hide_an_expense() -> None:
    """Sans la dépense du 30 février, la moitié des montants seraient positifs."""
    statement = read("""
        Date;Libellé;Montant
        28/02/2026;CAFE;-2,00
        30/02/2026;LOYER;-650,00
        01/03/2026;SALAIRE;1850,00
    """)
    assert not statement.asks_if_card


def test_the_sign_of_a_total_does_not_answer_for_a_card() -> None:
    statement = read("""
        Date;Description;Montant
        05/12/2026;EPICERIE;82,13
        10/12/2026;PRELEVEMENT MERCI;-300,00
        24/12/2026;CINEMA;15,49
        Total;;+97,62
    """)
    assert statement.asks_if_card


def test_a_side_that_contradicts_the_only_sign_stays_doubtful() -> None:
    part = only_part("""
        Date;Libellé;Montant;Sens
        04/12/2026;CAFE;-4,10;Débit
        05/12/2026;LOYER;-20,00;Débit
        06/12/2026;REMBOURSEMENT;-5,00;Crédit
    """)
    assert doubts(part) == [(), (), _NO_SIGN]


# ─── Un solde ou un total qui a un jour ───────────────────────────────────────

_MONTH = """
03/12/2026;SALAIRE;;1850,00
14/12/2026;LOYER;650,00;
24/12/2026;BOULANGERIE;4,10;
""".strip()
_OPERATIONS = ["SALAIRE", "LOYER", "BOULANGERIE"]


@pytest.mark.parametrize(
    "line",
    [
        *("28/12/2026;TOTAL DEBITS;654,10;", "28/12/2026;TOTAL CREDITS;;1850,00"),
        *("28/12/2026;Razem obciążenia;654,10;", "28/12/2026;Totaal uitgaven;654,10;"),
        # Seul, c'est aussi une station-service : la première et la dernière ligne se vérifient.
        "28/12/2026;Total;;1195,90",
    ],
)
def test_a_total_with_a_day_is_never_counted_in_silence(line: str) -> None:
    part = only_part(f"Date;Libellé;Débit;Crédit\n{_MONTH}\n{line}")
    assert doubts(part) == [(), (), (), _MAYBE_BALANCE]


@pytest.mark.parametrize("label", ["REPORT", "Übertrag", "RIPORTO", "VORTRAG"])
def test_a_sum_brought_from_the_page_before_is_never_counted_in_silence(label: str) -> None:
    part = only_part(f"Date;Libellé;Débit;Crédit\n01/12/2026;{label};;1000,00\n{_MONTH}")
    assert doubts(part) == [_MAYBE_BALANCE, (), (), ()]
    # Le solde écrit à côté de chaque opération prouve que c'est celui de départ.
    proven = only_part(f"""
        Date;Libellé;Débit;Crédit;Solde
        01/12/2026;{label};;1000,00;1000,00
        03/12/2026;SALAIRE;;1850,00;2850,00
        14/12/2026;LOYER;650,00;;2200,00
        24/12/2026;BOULANGERIE;4,10;;2195,90
    """)
    assert (labels(proven), proven.check) == (_OPERATIONS, _RIGHT)


def test_totals_with_a_day_are_left_out_when_the_balances_prove_it() -> None:
    part = only_part(f"""
        Ancien solde;100,00

        Date;Libellé;Débit;Crédit
        {_MONTH}
        28/12/2026;TOTAL DEBITS;654,10;
        28/12/2026;TOTAL CREDITS;;1850,00
        ;Nouveau solde;;1295,90
    """)
    assert (labels(part), part.check) == (_OPERATIONS, _RIGHT)


def test_lines_that_make_up_for_each_other_are_still_operations() -> None:
    part = only_part("""
        Ancien solde;100,00
        Nouveau solde;80,00

        Date;Libellé;Montant
        03/12/2026;REGULARISATION SOLDE;-30,00
        04/12/2026;CAFE;-20,00
        24/12/2026;REGULARISATION SOLDE;30,00
    """)
    assert (part.check, len(part.operations)) == (_RIGHT, 3)


def test_a_french_opening_balance_may_not_say_that_it_is_one() -> None:
    part = only_part(f"""
        Date;Libellé;Débit;Crédit
        01/12/2026;REPORT A NOUVEAU;;1000,00
        {_MONTH}
        28/12/2026;NOUVEAU SOLDE;;2195,90
    """)
    assert (labels(part), part.check) == (_OPERATIONS, _RIGHT)
    assert kind_of_line("REPORT DU NOUVEAU SOLDE", is_dated=False) is LineKind.CLOSING


def test_a_total_that_only_has_the_day_that_it_adds_up_is_not_an_operation() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;CAFE;-20,00
        03/12/2026;KIOSQUE;-4,10
        Total 03/12/2026;;-24,10
        24/12/2026;MARCHE;-12,00
        Total 24/12/2026;;-12,00
    """)
    assert labels(part) == ["CAFE", "KIOSQUE", "MARCHE"]


@pytest.mark.parametrize(
    "label",
    [
        *("Tagessaldo", "SOLDE EN FIN DE JOURNEE", "Solde du jour", "SALDO DO DIA", "Dagsaldo"),
        *("Daily balance", "Saldo giornaliero", "Zwischensaldo"),
    ],
)
def test_the_balance_of_every_day_is_not_an_operation(label: str) -> None:
    part = only_part(f"""
        Date;Libellé;Montant
        03/12/2026;SALAIRE;1850,00
        03/12/2026;{label};1950,00
        14/12/2026;LOYER;-650,00
        14/12/2026;{label};1300,00
        24/12/2026;BOULANGERIE;-4,10
        24/12/2026;{label};1295,90
    """)
    assert (labels(part), part.closing) == (_OPERATIONS, Decimal("1295.90"))
    assert not any(doubts(part))


def test_a_balance_of_every_day_in_unknown_words_is_doubtful_everywhere() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;SALAIRE;1850,00
        03/12/2026;SALDO XYZZY 1;1950,00
        14/12/2026;LOYER;-650,00
        14/12/2026;SALDO XYZZY 2;1300,00
        24/12/2026;BOULANGERIE;-4,10
    """)
    assert doubts(part) == [(), _MAYBE_BALANCE, (), _MAYBE_BALANCE, ()]


def test_the_names_of_shops_and_a_last_salary_are_not_balances() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;SOLDE DE TOUT COMPTE EXEMPLE SAS;1850,00
        04/12/2026;BALANCE GYM CLUB;-29,90
        05/12/2026;TOTAL 4021;-40,00
        11/12/2026;BALANCE GYM CLUB;-29,90
        12/12/2026;TOTAL ACCESS;-41,00
        18/12/2026;TOTAL 4021;-42,00
        19/12/2026;RECARGA SALDO MOVIL;-10,00
        20/12/2026;RECARGA SALDO MOVIL;-15,00
        24/12/2026;BOULANGERIE;-4,10
    """)
    assert len(part.operations) == 9 and not any(doubts(part))


def test_a_last_salary_that_opens_an_account_is_not_its_first_balance() -> None:
    part = only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SOLDE DE TOUT COMPTE;1000,00;1000,00
        24/12/2026;BOULANGERIE;-4,10;995,90
    """)
    assert (labels(part), part.check) == (["SOLDE DE TOUT COMPTE", "BOULANGERIE"], _RIGHT)
    assert not any(doubts(part))


@pytest.mark.parametrize(
    "text",
    (
        "Razem obciążenia|Łącznie|Ogółem|Celkem|Spolu|Összesen|Yhteensä|Sammanlagt|Totalt|Toplam"
        "|Insgesamt|Iš viso|Kopā|Riporto|Totaal uitgaven|Sous-total 2026"
    ).split("|"),
)
def test_a_total_is_understood_in_many_languages(text: str) -> None:
    assert kind_of_line(text, is_dated=False) is LineKind.TOTAL


def test_the_name_of_a_shop_is_not_a_total_even_without_a_day() -> None:
    assert {kind_of_line(text, is_dated=False) for text in ("TOTAL ENERGIES", "Total Access")} == {
        None
    }


# ─── L'état d'une opération ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "status",
    [
        *("Blocked", "Reserved", "In progress", "Voided", "Returned", "Not completed", "Unposted"),
        *("Bloqué", "Réservé", "Non exécuté", "En traitement", "Reserviert", "Nicht gebucht"),
        *("Retenido", "No contabilizado", "In behandeling", "Niet uitgevoerd", "Gereserveerd"),
        *("Afventer", "Cativo", "Em processamento", "In elaborazione", "Blokada", "Odottaa"),
    ],
)
def test_more_ways_to_say_that_it_did_not_happen(status: str) -> None:
    part = only_part(f"""
        Date;Libellé;Montant;Statut
        27/12/2026;HOTEL;-120,00;{status}
        24/12/2026;CAFE;-4,10;Terminé
    """)
    assert (labels(part), part.skipped) == (["CAFE"], 1)


@pytest.mark.parametrize(
    ("usual", "other"),
    [
        # À côté d'un état connu, ou parmi des lignes qui disent toutes autre chose.
        *(("Terminé", "Xyzzy"), ("Completed", "Partially Refunded")),
        *(("Xyzzy", "Plugh"), ("", "P")),
    ],
)
def test_an_unknown_state_is_doubtful(usual: str, other: str) -> None:
    part = only_part(f"""
        Date;Libellé;Montant;Statut
        27/12/2026;HOTEL;-120,00;{other}
        24/12/2026;CAFE;-4,10;{usual}
        23/12/2026;CAFE;-4,20;{usual}
    """)
    assert doubts(part) == [(), (), _UNKNOWN_STATUS]


def test_an_unknown_state_written_almost_everywhere_is_doubtful_next_to_a_known_one() -> None:
    part = only_part("""
        Date;Libellé;Montant;Statut
        22/12/2026;HOTEL;-120,00;Xyzzy
        23/12/2026;CAFE;-4,10;Xyzzy
        24/12/2026;CAFE;-4,20;Terminé
    """)
    assert doubts(part) == [_UNKNOWN_STATUS, _UNKNOWN_STATUS, ()]


def test_states_that_say_the_same_thing_everywhere_are_not_doubtful() -> None:
    done = "Terminé|Exécutée|COMPLETED|Booked|Verbucht|Paid|Issued|Contabilizado|Zaksięgowano"
    rows = [f"{day + 10}/12/2026;CAFE;-4,10;{text}" for day, text in enumerate(done.split("|"))]
    part = only_part("\n".join(["Date;Libellé;Montant;Statut", *rows]))
    assert len(part.operations) == len(rows) and not any(doubts(part))
    # Un seul mot, inconnu mais écrit partout.
    part = only_part(
        "Date;Libellé;Montant;Statut\n24/12/2026;CAFE;-4,10;Xyzzy\n23/12/2026;CAFE;-4,20;Xyzzy"
    )
    assert not any(doubts(part))


@pytest.mark.parametrize(
    ("title", "notes"),
    [("Etat", ("avec Paul", "aller simple", "deux places")), ("Info", ("", "", "avec Paul"))],
)
def test_free_words_are_not_states(title: str, notes: tuple[str, str, str]) -> None:
    part = only_part(f"""
        Date;Libellé;Montant;{title}
        22/12/2026;CAFE;-4,10;{notes[0]}
        23/12/2026;TRAIN;-60,00;{notes[1]}
        24/12/2026;CINEMA;-12,00;{notes[2]}
    """)
    assert len(part.operations) == 3 and not any(doubts(part))


def test_a_german_bank_calls_its_states_info() -> None:
    part = only_part("""
        Buchungstag;Verwendungszweck;Betrag;Info
        27.12.2026;HOTEL;-120,00;Umsatz vorgemerkt
        24.12.2026;KAFFEE;-4,10;Umsatz gebucht
        23.12.2026;BROT;-3,10;Umsatz gebucht
        22.12.2026;KINO;-9,00;Umsatz xyzzy
    """)
    assert (labels(part), part.skipped) == (["KINO", "BROT", "KAFFEE"], 1)
    assert doubts(part) == [_UNKNOWN_STATUS, (), ()]


# ─── Une ligne plus large que les intitulés ───────────────────────────────────


@pytest.mark.parametrize(
    ("line", "amount"),
    [
        # Le libellé, puis le montant, contiennent le séparateur du fichier.
        ("24/12/2026;UBER TRIP; 12345;-15,00", "12345"),
        ("24/12/2026;BOULANGERIE;-4;10", "-4"),
    ],
)
def test_a_line_wider_than_its_titles_is_doubtful(line: str, amount: str) -> None:
    part = only_part(f"Date;Libellé;Montant\n03/12/2026;LOYER;-650,00\n{line}")
    assert (amounts(part), doubts(part)) == (["-650.00", amount], [(), _TOO_WIDE])


def test_what_the_balances_prove_is_not_doubtful() -> None:
    """Une remarque sans intitulé, un état inconnu : les soldes disent que tout est juste."""
    part = only_part("""
        Date;Libellé;Montant;Solde;Statut
        03/12/2026;SALAIRE;100,00;100,00;Terminé
        14/12/2026;CAFE;-4,10;95,90;Terminé;à revoir
        24/12/2026;TRAIN;-60,00;35,90;Xyzzy
    """)
    assert part.check is _RIGHT and not any(doubts(part))


# ─── La devise retenue ────────────────────────────────────────────────────────


def test_a_currency_chosen_before_is_proposed_again_not_supposed() -> None:
    """Le relevé d'une autre banque a parfois les mêmes intitulés, et pas la même devise."""
    text = "Date;Libellé;Montant\n24/12/2026;CAFE;-1,234"
    silent = read(text)
    assert (amounts(silent.parts[0]), doubts(silent.parts[0])) == (
        ["-1234"],
        [(LineDoubt.TWO_READINGS,)],
    )
    known = read(text, layouts=(replace(silent.layout, currency="TND"),))
    assert (known.parts[0].currency, known.layout.currency) == (None, "TND")
    # Elle aide seulement à lire les nombres : le dinar tunisien a trois décimales.
    assert amounts(known.parts[0]) == ["-1.234"]


def test_what_is_written_wins_over_the_currency_chosen_before() -> None:
    text = "Date;Libellé;Montant\n24/12/2026;CAFE;-4,10 €"
    known = read(text, layouts=(replace(read(text).layout, currency="CAD"),))
    assert known.parts[0].currency == "EUR"
    assert known.parts[0].last_day == date(2026, 12, 24)
