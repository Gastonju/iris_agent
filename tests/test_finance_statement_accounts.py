"""Plusieurs comptes dans un même fichier, quand la banque écrit leur nom sans leur numéro.

Réunis, l'épargne et le compte courant donneraient un solde faux et des virements comptés deux fois.
Séparés à tort, deux mois d'un même compte feraient deux comptes.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    StatementPart,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from modules.finance_tracker.use_cases.read_surroundings import has_a_number
from modules.finance_tracker.use_cases.save_statement import add_statement, find_account
from shared.bookkeeping import PartChoice
from shared.table_file import read_table_file
from tests._finance import MAIN, SAVINGS, TODAY, found, ledger, operation
from tests._finance import statement as read_before
from tests._statement_text import amounts, labels, read

_HEAD = "Date;Libellé;Montant"
_CURRENT = "24/12/2026;CAFE;-4,10\n14/12/2026;VIR VERS LIVRET A;-200,00\n03/12/2026;SALAIRE;1850,00"
_SAVED = "14/12/2026;VIR DEPUIS COMPTE COURANT;200,00\n05/12/2026;RETRAIT;-50,00"
_CURRENT_AMOUNTS = ["1850.00", "-200.00", "-4.10"]
_SAVED_AMOUNTS = ["-50.00", "200.00"]


def _named(statement: BankStatement) -> dict[str, list[str]]:
    """Les montants de chaque compte, sous son nom."""
    return {part.name: amounts(part) for part in statement.parts}


def _two(first: str, second: str, between: str = "\n") -> BankStatement:
    """Deux tableaux, sous ce qui est écrit au-dessus de chacun."""
    return read(f"{first}\n{_HEAD}\n{_CURRENT}\n{between}{second}\n{_HEAD}\n{_SAVED}")


# ─── Deux comptes ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("between", ["\n", ""])
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Compte courant", "Livret A"),
        ("Compte chèques", "Compte sur livret"),
        ("Compte joint", "LDDS"),
        ("Compte de dépôt", "Plan d'épargne logement"),
        ("Perso", "Commun"),
        ("Current account", "Savings account"),
        ("Checking", "Savings"),
        ("Everyday account", "Cash ISA"),
        ("Umsätze Girokonto", "Umsätze Tagesgeld PLUS-Konto"),
        ("Gemeinschaftskonto", "Sparkonto"),
        ("Cuenta corriente", "Cuenta de ahorro"),
        ("Conto corrente", "Conto deposito"),
        ("Conta à ordem", "Conta poupança"),
        ("Betaalrekening", "Spaarrekening"),
        ("Brukskonto", "Sparekonto"),
        ("Käyttötili", "Säästötili"),
    ],
)
def test_two_accounts_named_without_number_are_two(first: str, second: str, between: str) -> None:
    statement = _two(first, second, between)
    assert _named(statement) == {first: _CURRENT_AMOUNTS, second: _SAVED_AMOUNTS}


def test_the_period_is_no_part_of_the_name() -> None:
    period = "Livret A du 01.12.2026 au 31.12.2026"
    assert set(_named(_two("Compte courant décembre 2026", period))) == {
        "Compte courant",
        "Livret A",
    }


def test_the_name_may_be_written_above_any_column() -> None:
    assert set(_named(_two(";Compte courant;", ";Livret A;"))) == {"Compte courant", "Livret A"}


def test_each_account_keeps_its_own_balance() -> None:
    statement = _two(
        "Compte courant\nSolde au 28/12/2026;1645,90", "Livret A\nSolde au 28/12/2026;5150,00"
    )
    assert [(part.name, part.closing) for part in statement.parts] == [
        ("Compte courant", Decimal("1645.90")),
        ("Livret A", Decimal("5150.00")),
    ]


def test_a_german_bank_writes_each_account_with_both_its_balances() -> None:
    statement = read("""
        ;
        Umsätze Girokonto;Zeitraum: 30 Tage;
        Neuer Kontostand;1.195,90 EUR;

        Buchungstag;Vorgang;Buchungstext;Umsatz in EUR
        24.12.2026;Kartenverfügung;BÄCKEREI;-4,10
        14.12.2026;Überweisung;EIGENES TAGESGELD;-650,00
        03.12.2026;Überweisung;GEHALT;1.850,00

        Alter Kontostand;0,00 EUR;

        Umsätze Tagesgeld PLUS-Konto;Zeitraum: 30 Tage;
        Neuer Kontostand;5.650,00 EUR;

        Buchungstag;Vorgang;Buchungstext;Umsatz in EUR
        14.12.2026;Überweisung;EIGENES GIROKONTO;650,00

        Alter Kontostand;5.000,00 EUR;
    """)
    assert [(part.name, part.check, part.closing) for part in statement.parts] == [
        ("Umsätze Girokonto", BalanceCheck.RIGHT, Decimal("1195.90")),
        ("Umsätze Tagesgeld PLUS-Konto", BalanceCheck.RIGHT, Decimal("5650.00")),
    ]


@pytest.mark.parametrize("title", ["Compte", "Compte :", "Intitulé du compte", "Account name"])
def test_the_name_of_the_account_may_follow_its_title(title: str) -> None:
    statement = _two(f"{title};Compte courant", f"{title};Livret A")
    assert _named(statement) == {"Compte courant": _CURRENT_AMOUNTS, "Livret A": _SAVED_AMOUNTS}


def test_what_is_written_above_every_table_names_no_account() -> None:
    above = "Compte courant et épargne\n{}\nTitulaire du compte;M. Exemple"
    statement = _two(above.format("Livret A"), above.format("LDDS"))
    assert set(_named(statement)) == {"Livret A", "LDDS"}


def test_a_table_without_title_goes_on_with_the_account_above() -> None:
    more = f"\n\nPage 2\n{_HEAD}\n02/12/2026;PAIN;-1,10"
    first = f"Compte courant\n{_HEAD}\n{_CURRENT}{more}"
    statement = read(f"{first}\n\nLivret A\n{_HEAD}\n{_SAVED}")
    assert _named(statement) == {
        "Compte courant": ["-1.10", *_CURRENT_AMOUNTS],
        "Livret A": _SAVED_AMOUNTS,
    }


def test_a_number_is_a_better_name() -> None:
    statement = _two("Compte courant\nCompte n° 00012345678", "Livret A")
    assert set(_named(statement)) == {"Compte n° 00012345678", "Livret A"}


def test_a_page_without_the_number_goes_on_with_the_account_above() -> None:
    statement = _two("Compte n° 00012345678", "Page 2")
    assert [part.name for part in statement.parts] == ["Compte n° 00012345678"]


def test_the_sheets_of_a_workbook_are_accounts(tmp_path: Path) -> None:
    from tests.test_table_file import _row, _workbook

    head = _row("Date", "Libellé", "Montant")
    sheets = [
        ("Compte courant", head + _row("03/12/2026", "SALAIRE", "1850,00")),
        ("Livret A", head + _row("14/12/2026", "INTERETS", "20,00")),
    ]
    path = _workbook(tmp_path / "comptes.xlsx", sheets)
    statement = read_statement(read_table_file(path, TODAY), TODAY)
    assert _named(statement) == {"Compte courant": ["1850.00"], "Livret A": ["20.00"]}


# ─── Un seul compte ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Compte courant", "Compte courant"),
        ("Compte courant novembre 2026", "Compte courant décembre 2026"),
        ("Compte courant 2025", "Compte courant 2026"),
        ("Compte courant du 01/11/2026 au 30/11/2026", "Compte courant"),
        ("Compte Courant", "COMPTE COURANT"),
        ("Compte;Livret A 2025", "Compte;Livret A 2026"),
        ("Novembre", "Décembre"),
        ("Feuil1", "Feuil2"),
        # Un seul est nommé : l'autre est peut-être le même.
        ("Compte courant", "Opérations du mois"),
        ("Opérations", "Compte courant"),
        ("Account summary", "Account activity (continued)"),
        ("Opérations du compte", "Chèques émis"),
        ("Solde du livret A;5150,00", "Solde du LDDS;300,00"),
        ("Livret A;5150,00", "LDDS;300,00"),
        ("Compte courant 5150,00", "Compte courant 1.645,90 EUR"),
        ("Solde compte courant;Solde livret A\n1645,90;5150,00", "Compte courant"),
        ("Compte courant", "Livret A;LDDS;Compte courant"),
        ("Livret A : 5 150,00", "Livret A : 5 200,00 €"),
        ("Compte courant", "Livret jeune à 3 %"),
        ("Compte courant", "Ouvrez un livret A !"),
        (
            "Découvrez notre livret jeune, à ouvrir dans toutes nos agences",
            "Compte courant : ce qui change en janvier pour tous nos clients",
        ),
    ],
)
def test_the_same_account_written_twice_is_one(first: str, second: str) -> None:
    (part,) = _two(first, second).parts
    assert (part.name, len(part.operations)) == ("", 5)


@pytest.mark.parametrize(
    ("title", "is_done"),
    [
        ("Opérations à venir", False),
        ("Paiements par carte en cours", False),
        ("Reverted from May 1, 2026 to May 31, 2026", False),
        ("Vorgemerkte Umsätze", False),
        ("Découvert autorisé : 200,00 €", True),
        ("Authorized user transactions", True),
        ("Returned checks", True),
        ("Compte tenu en euros", True),
    ],
)
def test_a_table_of_operations_that_did_not_happen(title: str, is_done: bool) -> None:
    """Laissées de côté, mais comptées : la personne le voit."""
    (part,) = _two("Compte courant", title).parts
    assert (len(part.operations), part.skipped) == ((5, 0) if is_done else (3, 2))


def test_an_account_alone_has_no_need_for_a_name() -> None:
    (part,) = read(f"Compte courant\n{_HEAD}\n{_CURRENT}").parts
    assert (part.name, amounts(part)) == ("", _CURRENT_AMOUNTS)


def test_the_second_line_of_a_label_is_not_another_account() -> None:
    first = f"Compte courant\n{_HEAD}\n14/12/2026;VIREMENT VERS;-200,00\n;LIVRET A;"
    statement = read(f"{first}\n\nCompte courant\n{_HEAD}\n03/12/2026;SALAIRE;1850,00")
    (part,) = statement.parts
    assert labels(part) == ["SALAIRE", "VIREMENT VERS LIVRET A"]


@pytest.mark.parametrize("between", ["\n", ""])
def test_what_is_under_the_name_of_an_account_is_about_the_next_table(between: str) -> None:
    statement = _two("Compte courant\nDevise : EUR", "Compte courant\nDevise : USD", between)
    assert [(part.currency, amounts(part)) for part in statement.parts] == [
        ("EUR", _CURRENT_AMOUNTS),
        ("USD", _SAVED_AMOUNTS),
    ]


def test_an_operation_without_day_is_not_the_name_of_an_account() -> None:
    """Prise pour un nom, elle disparaîtrait sans un mot."""
    (part,) = read("""
        Libellé;Montant;Date
        SALAIRE;1850,00;03/12/2026
        VIREMENT LIVRET A;-200,00;
    """).parts
    assert sorted(labels(part)) == ["SALAIRE", "VIREMENT LIVRET A"]


@pytest.mark.parametrize("written", ["", "Solde au 28/12/2026;1645,90\n"])
def test_an_account_without_operation_does_not_give_its_balance_to_the_one_above(
    written: str,
) -> None:
    below = "\n\nLivret A\nSolde au 28/12/2026;5150,00"
    (part,) = read(f"Compte courant\n{written}{_HEAD}\n{_CURRENT}{below}").parts
    assert amounts(part) == _CURRENT_AMOUNTS
    assert part.closing == (Decimal("1645.90") if written else None)


@pytest.mark.parametrize("again", ["Compte courant", "COMPTE COURANT"])
def test_the_balance_under_the_name_of_the_same_account_is_still_its_own(again: str) -> None:
    (part,) = read(f"""
        Compte courant
        {_HEAD}
        {_CURRENT}

        {again}
        Solde au 28/12/2026;1645,90
    """).parts
    assert part.closing == Decimal("1645.90")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Compte n° 00012345678", True),
        ("Konto 123.456.789", True),
        ("Konto 230-123456.01", True),
        ("0230 00123456.01", True),
        ("Compte n° 00012345678 EUR", True),
        ("Account 12-34-56 12345678", True),
        ("Compte ****0123", True),
        ("FR76 3000 1000 0100 0000 0000 123", True),
        ("Livret A", False),
        ("Compte courant 2026", False),
        ("Compte au 28/12/2026", False),
        ("5150,00", False),
        ("Livret A 15150.00 €", False),
        ("Livret A 12 645 150,90", False),
        ("Livret A 1.645.150,90", False),
    ],
)
def test_a_sum_a_day_or_a_year_is_not_the_number_of_an_account(name: str, expected: bool) -> None:
    assert has_a_number(name) is expected


# ─── À quel compte d'Iris il correspond ───────────────────────────────────────


def test_a_name_without_number_does_not_prove_where_the_statement_goes() -> None:
    """Deux banques ont chacune un « Livret A »."""
    line = found(TODAY, "INTERETS", "20")
    part = StatementPart("Livret A", "EUR", (line,))
    named = (
        replace(MAIN, statement_name="Compte courant"),
        replace(SAVINGS, statement_name="Livret A"),
    )
    book = replace(ledger(), accounts=named)
    assert find_account(book, part) == ""
    # Le même numéro, si.
    numbered = replace(book, accounts=(MAIN, replace(SAVINGS, statement_name="N° 00087654321")))
    assert find_account(numbered, replace(part, name="N° 00087654321")) == SAVINGS.key


@pytest.mark.parametrize(
    ("before", "name"),
    [("N° 00087654321", "Livret A"), ("Livret A", "N° 00087654321"), ("", "Livret A")],
)
def test_a_name_and_a_number_may_be_those_of_the_same_account(before: str, name: str) -> None:
    accounts = (replace(MAIN, statement_name=before), SAVINGS)
    book = ledger(operation(TODAY, "INTERETS", "20"), accounts=accounts)
    part = StatementPart(name, "EUR", (found(TODAY, "INTERETS", "20"),))
    assert find_account(book, part) == MAIN.key


@pytest.mark.parametrize(
    ("before", "name", "after"),
    [
        ("N° 00087654321", "Livret A", "N° 00087654321"),
        ("N° 00087654321", "", "N° 00087654321"),
        ("Livret A", "", "Livret A"),
        ("", "Livret A", "Livret A"),
        ("Livret A", "N° 00087654321", "N° 00087654321"),
        # La personne l'a choisi elle-même : sa banque a changé de numéro.
        ("N° 00087654321", "N° 00012345678", "N° 00012345678"),
    ],
)
def test_the_best_name_of_an_account_is_kept(before: str, name: str, after: str) -> None:
    book = ledger(accounts=(replace(MAIN, statement_name=before),))
    part = StatementPart(name, "EUR", (found(TODAY, "INTERETS", "20"),))
    choice = PartChoice(MAIN.key, "", "", {0: Decimal(20)})
    (account,) = add_statement(book, read_before(part), [choice]).accounts
    assert account.statement_name == after


def test_a_name_without_number_still_leaves_out_the_other_accounts() -> None:
    line = found(TODAY, "INTERETS", "20")
    opening = replace(MAIN, balance=Decimal("5000"), balance_day=line.day)
    twins = (
        replace(opening, statement_name="Compte courant"),
        replace(opening, key="savings", statement_name="Livret A"),
    )
    part = StatementPart(
        "Livret A", "EUR", (line,), BalanceCheck.RIGHT, None, Decimal("5020"), line.day
    )
    # Le même solde des deux côtés : le nom départage.
    assert find_account(replace(ledger(), accounts=twins), part) == "savings"
