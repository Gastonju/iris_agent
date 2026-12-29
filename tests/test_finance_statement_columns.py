"""À quoi sert chaque colonne d'un relevé : l'argent, la devise, le compte et le jour.

Une colonne prise pour une autre donne des chiffres faux que rien ne signale : « Credit Card » n'est
pas de l'argent reçu, et la devise d'un achat à New York n'est pas celle du compte.
"""

from __future__ import annotations

import pytest

from modules.finance_tracker.entities.bank_statement import ColumnRole, LineDoubt
from tests._statement_text import amounts, days, doubts, labels, only_part, read

# ─── L'argent ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("title", "bread", "rent"),
    [
        ("Credit Card", "****1234", "****1234"),
        ("Debit Card No.", "1234", "1234"),
        ("Carte de crédit", "XXXX1234", "XXXX1234"),
        ("Tarjeta de crédito", "**** 1234", "**** 1234"),
        ("Kreditkarte / Kredit Karte", "1234", "1234"),
        ("Credit Reference", "000123", "000124"),
        ("Debit Type", "12", "13"),
        ("Debit Account", "00012345678", "00012345678"),
        # Ce que la personne peut encore dépenser change à chaque ligne.
        ("Available Credit", "4.345,90", "4.350,00"),
        ("Crédit disponible", "4 345,90", "4 350,00"),
        ("Credit Limit", "5.000,00", "5.000,00"),
        # Sans aucun de ces mots, un débit ou un crédit seul n'est pas non plus le montant.
        ("Crédit utilisé", "654,10", "650,00"),
    ],
)
def test_a_column_that_only_speaks_of_credit_is_not_money(
    title: str, bread: str, rent: str
) -> None:
    part = only_part(f"""
        Date;{title};Libellé;Montant
        24/12/2026;{bread};BOULANGERIE;4,10
        14/12/2026;{rent};LOYER;650,00
    """)
    assert amounts(part) == ["650.00", "4.10"]
    # Rien ne dit si cet argent entre ou sort : la personne le dira.
    assert doubts(part) == [(LineDoubt.NO_SIGN,)] * 2


def test_the_accounts_of_a_transfer_are_not_its_amounts() -> None:
    part = only_part("""
        Date;Debit Account;Credit Account;Details;Amount
        24/12/2026;00012345678;00087654321;SAVINGS;200.00
        14/12/2026;00012345678;00055555555;RENT;650.00
    """)
    assert amounts(part) == ["650.00", "200.00"]


def test_debit_and_credit_still_work_with_other_words() -> None:
    """« Montant débit (EUR) » et « Mouvement au crédit » restent de l'argent."""
    part = only_part("""
        Date;Libellé;Montant débit (EUR);Mouvement au crédit
        03/12/2026;SALAIRE;;1 850,00
        24/12/2026;BOULANGERIE;4,10;
    """)
    assert (amounts(part), part.currency) == (["1850.00", "-4.10"], "EUR")
    # « Ut fra konto », « Inn på konto » : le mot « compte » n'y change rien.
    part = only_part("""
        Dato;Forklaring;Ut fra konto;Inn på konto
        03.12.2026;Lønn;;1.850,00
        24.12.2026;Bakeri;4,10;
    """)
    assert amounts(part) == ["1850.00", "-4.10"]


# ─── La devise ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        # L'achat à l'étranger est le seul à dire une devise : la sienne.
        """
        Date;Libellé;Montant;Devise;Montant en devise
        24/12/2026;BOULANGERIE DU PORT;-4,10;;
        14/12/2026;HARBOUR BAKERY;-4,98;USD;-5,20
        03/12/2026;VIR SALAIRE;1850,00;;
        """,
        """
        Date;Description;Amount;Currency;Foreign Amount
        24/12/2026;BOULANGERIE DU PORT;-4.10;;
        14/12/2026;HARBOUR BAKERY;-4.98;USD;-5.20
        03/12/2026;VIR SALAIRE;1850.00;;
        """,
        # Écrite partout, elle est encore celle de l'achat.
        """
        Datum;Specifikation;Valuta;Utl. belopp;Belopp
        2026-12-24;BOULANGERIE DU PORT;SEK;0,00;-4,10
        2026-12-14;HARBOUR BAKERY;USD;5,20;-4,98
        2026-12-03;VIR SALAIRE;SEK;0,00;1850,00
        """,
        """
        Dato;Tekst;Valuta;Valutabeløb;Kurs;Beløb
        24.12.2026;BOULANGERIE DU PORT;DKK;-4,10;100,00;-4,10
        14.12.2026;HARBOUR BAKERY;USD;-5,20;95,77;-4,98
        03.12.2026;VIR SALAIRE;DKK;1.850,00;100,00;1.850,00
        """,
        # Un seul achat au loin, et une colonne que la banque n'a pas remplie.
        """
        Date;Description;Amount;Currency;Foreign Amount;Original Merchant
        24/12/2026;BOULANGERIE DU PORT;-4.10;EUR;;
        14/12/2026;HARBOUR BAKERY;-4.98;USD;-5.20;
        03/12/2026;VIR SALAIRE;1850.00;EUR;;
        """,
        # En voyage, tout est payé en dollars ; le compte, lui, est en couronnes.
        """
        Datum;Specifikation;Valuta;Utl. belopp;Belopp
        2026-12-24;BOULANGERIE DU PORT;USD;0,39;-4,10
        2026-12-14;HARBOUR BAKERY;USD;0,47;-4,98
        2026-12-03;VIR SALAIRE;USD;175,00;1850,00
        """,
        # Même sans la somme d'origine : un compte n'écrit pas sa devise une ligne sur trois.
        """
        Date;Libellé;Montant;Devise
        24/12/2026;BOULANGERIE DU PORT;-4,10;
        14/12/2026;HARBOUR BAKERY;-4,98;USD
        03/12/2026;VIR SALAIRE;1850,00;
        """,
    ],
    ids=["français", "anglais", "suédois", "danois", "un seul", "en voyage", "sans la somme"],
)
def test_the_currency_of_a_purchase_is_not_the_one_of_the_account(text: str) -> None:
    part = only_part(text)
    assert labels(part) == ["VIR SALAIRE", "HARBOUR BAKERY", "BOULANGERIE DU PORT"]
    assert amounts(part) == ["1850.00", "-4.98", "-4.10"]
    # Rien ne dit celle du compte : elle sera demandée, et retenue.
    assert part.currency is None


def test_the_title_of_the_amount_says_the_currency_of_the_account() -> None:
    part = only_part("""
        Date;Libellé;Montant (CHF);Devise;Montant en devise
        24/12/2026;BOULANGERIE DU PORT;-4,10;;
        14/12/2026;HARBOUR BAKERY;-4,98;USD;-5,20
    """)
    assert (part.currency, amounts(part)) == ("CHF", ["-4.98", "-4.10"])


@pytest.mark.parametrize(
    "titles",
    [
        "Kwota operacji;Waluta operacji;Kwota w walucie rachunku;Waluta rachunku",
        "Montant;Devise;Montant en devise du compte;Devise du compte",
        "Amount;Currency;Amount in account currency;Account currency",
        "Částka;Měna;Částka v měně účtu;Měna účtu",
    ],
)
def test_the_amount_in_the_currency_of_the_account_wins(titles: str) -> None:
    part = only_part(f"""
        Date;Description;{titles}
        24/12/2026;HARBOUR BAKERY;-1,00;EUR;-4,10;PLN
        14/12/2026;CZYNSZ;-650,00;PLN;-650,00;PLN
    """)
    assert (amounts(part), part.currency) == (["-650.00", "-4.10"], "PLN")


@pytest.mark.parametrize("euro", ["€", "Euro", "EUR"])
@pytest.mark.parametrize("dollar", ["$", "Dollar US"])
def test_a_currency_that_is_not_understood_is_asked_for_its_lines(euro: str, dollar: str) -> None:
    first, second = read(f"""
        Date;Libellé;Montant;Devise
        03/12/2026;SALAIRE;1850,00;{euro}
        14/12/2026;LOYER;-650,00;{euro}
        24/12/2026;HARBOUR BAKERY;-4,10;{dollar}
    """).parts
    assert (first.currency, amounts(first)) == ("EUR", ["1850.00", "-650.00"])
    assert (second.currency, amounts(second)) == (None, ["-4.10"])


@pytest.mark.parametrize(
    ("titles", "bread", "change"),
    [
        # Une seule ligne échange de l'argent ; la devise du compte est écrite sur toutes.
        ("Currency;Exchange To;Exchange Rate;Exchange To Amount", "EUR;;;", "EUR;USD;1.0800;54.00"),
        ("Currency;Foreign Amount", "EUR;", "EUR;54.00"),
        # Aucune de ces colonnes, remplies partout, n'est la somme d'origine d'un achat.
        ("Currency;Exchange Rate", "EUR;1.0000", "EUR;1.0800"),
        ("Currency;Foreign Transaction Fee", "EUR;0.00", "EUR;0.35"),
        ("Currency;Original Description", "EUR;CARD 1234 HARBOUR", "EUR;FX 1234"),
        # Le compte est nommé.
        ("Account Currency;Foreign Amount", "EUR;-4.10", "EUR;54.00"),
    ],
)
def test_other_columns_do_not_hide_the_currency_of_the_account(
    titles: str, bread: str, change: str
) -> None:
    part = only_part(f"""
        Date;Amount;Description;{titles}
        24-12-2026;-4.10;HARBOUR BAKERY;{bread}
        14-12-2026;-50.00;CONVERTED;{change}
    """)
    assert (part.currency, amounts(part)) == ("EUR", ["-50.00", "-4.10"])


def test_an_amount_already_in_the_currency_of_the_account_is_not_a_foreign_one() -> None:
    part = only_part("""
        Date;Libellé;Montant en devise du compte;Devise
        24/12/2026;CAFE;-4,10;EUR
    """)
    assert (part.currency, amounts(part)) == ("EUR", ["-4.10"])


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("Datum;Valutacode;Bedrag;Omschrijving\n24-12-2026;EUR;-4,10;BAKKERIJ", "EUR"),
        (
            "Conta ;0000000000000 - EUR - Conta Extracto\n\n"
            "Data;Descrição;Montante\n24-12-2026;PADARIA;-4,10",
            "EUR",
        ),
        # Un mot de trois lettres entre deux tirets n'est pas toujours une monnaie.
        ("Compte 00012345678 - PRO - Paris\n\nDate;Libellé;Montant\n24/12/2026;CAFE;-4,10", None),
    ],
)
def test_the_currency_is_found_in_other_places(text: str, currency: str | None) -> None:
    assert only_part(text).currency == currency


# ─── Le compte ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "titles",
    [
        "Til konto;Fra konto",
        "Rachunek źródłowy;Rachunek docelowy",
        "Compte créditeur;Compte débiteur",
        "To Account;From Account",
        # Aucun de leurs mots ne dit de qui est ce compte.
        "IBAN / Kontonummer;BIC",
        "IBAN / Konto-Nr.;BLZ",
        "Číslo účtu protistrany;Název protistrany",
    ],
)
def test_the_accounts_of_the_others_do_not_split_the_statement(titles: str) -> None:
    part = only_part(f"""
        Date;Description;Montant;{titles}
        24/12/2026;BOULANGERIE;-4,10;33333333333;00000000000
        14/12/2026;LOYER;-650,00;22222222222;00000000000
        03/12/2026;SALAIRE;1850,00;00000000000;11111111111
    """)
    assert (part.name, amounts(part)) == ("", ["1850.00", "-650.00", "-4.10"])


def test_an_account_that_never_changes_is_the_one_of_the_person() -> None:
    part = only_part("""
        Date;Description;Montant;Compte (IBAN)
        24/12/2026;BOULANGERIE;-4,10;XX00 0000 0000 0001
        14/12/2026;LOYER;-650,00;XX00 0000 0000 0001
    """)
    assert part.name == "XX00 0000 0000 0001"


def test_the_apostrophe_that_keeps_a_number_as_text_is_not_part_of_it() -> None:
    part = only_part("""
        Compte;Date;Libellé;Montant
        '00012345678;24/12/2026;L'EPICERIE;-4,10
        '00012345678;14/12/2026;'T HUIS;-650,00
    """)
    assert (part.name, labels(part)) == ("00012345678", ["'T HUIS", "L'EPICERIE"])


# ─── Le jour ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "titles",
    [
        "F. Operativa;F. Valor",
        "F. Oper.;F. Valor",
        "Fecha operativa;Fecha valor",
        # Un intitulé inconnu, mais une seule autre colonne de jours.
        "Bu-Tag;Wert",
        "Zyxw;Date valeur",
    ],
)
@pytest.mark.parametrize("is_value_first", [False, True])
def test_the_value_date_is_only_a_last_resort(titles: str, is_value_first: bool) -> None:
    lines = [
        titles.split(";"),
        ["24/12/2026", "26/12/2026"],
        ["14/12/2026", "15/12/2026"],
    ]
    ordered = [line[::-1] if is_value_first else line for line in lines]
    rests = ["Concepto;Importe", "PANADERIA;-4,10", "ALQUILER;-650,00"]
    text = "\n".join(";".join([*line, rest]) for line, rest in zip(ordered, rests, strict=True))
    assert days(only_part(text)) == ["2026-12-14", "2026-12-24"]


def test_the_value_date_alone_is_the_day() -> None:
    statement = read("Pays;Date valeur;Libellé;Montant\nFrance;24/12/2026;CAFE;-4,10")
    assert statement.layout.roles[:2] == (ColumnRole.IGNORED, ColumnRole.DAY)
    assert days(statement.parts[0]) == ["2026-12-24"]


def test_two_unknown_columns_of_days_are_asked() -> None:
    asked = read(
        "Zyxw;Wvut;Date valeur;Libellé;Montant\n24/12/2026;25/12/2026;26/12/2026;CAFE;-4,10"
    )
    assert asked.parts == () and len(asked.columns) == 5
