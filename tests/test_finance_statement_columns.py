"""À quoi sert chaque colonne d'un relevé : l'argent, la devise, le compte et le jour.

Une colonne prise pour une autre donne des chiffres faux que rien ne signale : « Credit Card » n'est
pas de l'argent reçu, et la devise d'un achat à New York n'est pas celle du compte.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_statement import BalanceCheck, ColumnRole, LineDoubt
from tests._statement_text import amounts, days, doubts, labels, only_part, read

# ─── Les langues ──────────────────────────────────────────────────────────────

# Le rôle que chaque lettre annonce, et ce que la banque écrit dans cette colonne sur deux lignes.
_COLUMNS = {
    "d": (ColumnRole.DAY, "14.12.2026", "24.12.2026"),
    "l": (ColumnRole.LABEL, "KINO ODEON", "HARBOUR BAKERY"),
    "a": (ColumnRole.AMOUNT, "-10,00", "-4,10"),
    "-": (ColumnRole.DEBIT, "10,00", "4,10"),
    "+": (ColumnRole.CREDIT, "", ""),
    "f": (ColumnRole.FEE, "0,00", "0,00"),
    "b": (ColumnRole.BALANCE, "90,00", "85,90"),
    "c": (ColumnRole.CURRENCY, "EUR", "EUR"),
    "p": (ColumnRole.ACCOUNT, "MAIN", "MAIN"),
    "t": (ColumnRole.DETAIL, "KARTA", "KARTA"),
    # Un autre jour, puis un numéro plus long que le libellé : aucun intitulé connu ne les nomme.
    "v": (ColumnRole.IGNORED, "15.12.2026", "27.12.2026"),
    "n": (ColumnRole.IGNORED, "FT2612140000001X", "FT2612240000002Y"),
}


@pytest.mark.parametrize(
    ("titles", "roles"),
    [
        ("Data księgowania;Tytuł;Wypłaty;Wpłaty;Saldo;Waluta", "dl-+bc"),
        ("Produkt;Data rozpoczęcia;Opis;Kwota;Opłata;Waluta;Saldo", "pdlafcb"),
        ("Datum;Objem;Měna;Zpráva pro příjemce", "dacl"),
        ("Dátum;Popis;Suma;Poplatok;Mena;Zostatok", "dlafcb"),
        ("Típus;Termék;Kezdés dátuma;Leírás;Összeg;Díj;Pénznem;Egyenleg", "tpdlafcb"),
        ("Kezdés dátuma;Zyxw;Megnevezés;Összeg", "dvla"),
        ("Dátum;Megnevezés;Terhelés;Jóváírás;Egyenleg", "dl-+b"),
        ("Datum;Opis plaćanja;Isplata;Uplata;Stanje", "dl-+b"),
        ("Datum;Opis;Duguje;Potražuje;Stanje", "dl-+b"),
        ("Tip;Proizvod;Datum;Opis;Iznos;Naknada;Valuta", "tpdlafc"),
        ("Datum knjiženja;Namen;Breme;Dobro;Valuta;Stanje", "dl-+cb"),
        ("Datum;Opis;Znesek;Stanje", "dlab"),
        ("Produs;Data;Detalii;Sumă;Comision;Monedă;Sold", "pdlafcb"),
        ("Tarih;Açıklama;Borç;Alacak;Bakiye", "dl-+b"),
        ("İşlem Tarihi;Açıklama;İşlem Tutarı;Bakiye;Para Birimi", "dlabc"),
        ("Bogføringsdato;Beskrivelse;Beløb;Gebyr;Saldo", "dlafb"),
        ("Bokføringsdato;Beskrivelse;Beløp;Saldo", "dlab"),
        ("Kirjauspäivä;Saaja/Maksaja;Määrä;Valuutta;Saldo", "dlacb"),
        ("Datums;Maksājuma mērķis;Debets;Kredīts;Valūta;Atlikums", "dl-+cb"),
        ("Produkts;Datums;Maksājuma mērķis;Summa;Valūta", "pdlac"),
        ("Data;Paskirtis;Debetas;Kreditas;Valiuta;Likutis", "dl-+cb"),
        ("Tipas;Produktas;Data;Aprašymas;Suma;Mokestis;Valiuta;Likutis", "tpdlafcb"),
        ("Dagsetning;Vaxtadagur;Skýring;Upphæð;Staða", "dvlab"),
        ("Tanggal;Zyxw;Keterangan;Debet;Kredit;Saldo", "dvl-+b"),
    ],
)
def test_titles_are_known_in_many_languages(titles: str, roles: str) -> None:
    titles, columns = f"{titles};Wvut", [_COLUMNS[role] for role in f"{roles}n"]
    statement = read(
        "\n".join([titles, *(";".join(row) for row in zip(*(column[1:] for column in columns)))])
    )
    assert statement.layout.roles == tuple(column[0] for column in columns)
    (part,) = statement.parts
    assert amounts(part) == ["-10.00", "-4.10"]
    assert ("b" in roles) is (part.check is BalanceCheck.RIGHT)


@pytest.mark.parametrize(
    ("title", "waiting", "done"),
    [
        ("Status", "W toku", "Zakończono"),
        ("Stan", "Cofnięto", "Zaksięgowana"),
        ("Stav", "Čeká na zpracování", "Dokončeno"),
        ("Stav", "Čakajúca", "Dokončené"),
        ("Stav", "Zamítnuto", "Zaúčtováno"),
        ("Állapot", "Függőben", "Befejezett"),
        ("Állapot", "Elutasítva", "Könyvelt"),
        ("Stare", "În așteptare", "Finalizată"),
        ("Stare", "Respinsă", "Efectuată"),
        ("Durum", "Bekliyor", "Tamamlandı"),
        ("Durum", "Geri alındı", "Tamamlandı"),
        ("Status", "Afventer", "Gennemført"),
        ("Status", "Afvist", "Bogført"),
        ("Status", "Kansellert", "Fullført"),
        ("Status", "Väntande", "Slutförd"),
        ("Status", "Avbruten", "Bokförd"),
        ("Tila", "Odottaa", "Suoritettu"),
        ("Status", "Na čekanju", "Izvršeno"),
        ("Status", "Odbijeno", "Provedeno"),
        ("Status", "V obdelavi", "Izvedeno"),
        ("Būsena", "Laukiama", "Įvykdyta"),
        ("Statuss", "Gaida", "Izpildīts"),
        ("Status", "In afwachting", "Voltooid"),
        ("Olek", "Tagasi lükatud", "Tehtud"),
    ],
)
def test_states_are_known_in_many_languages(title: str, waiting: str, done: str) -> None:
    part = only_part(f"""
        Date;Description;Amount;{title}
        27/12/2026;HOTEL;-120,00;{waiting}
        24/12/2026;BAKERY;-4,10;{done}
    """)
    assert (labels(part), part.skipped, doubts(part)) == (["BAKERY"], 1, [()])


@pytest.mark.parametrize(
    ("out", "into"),
    [
        *(("Obciążenie", "Uznanie"), ("Isplata", "Uplata"), ("Breme", "Dobro")),
        *(("Borç", "Alacak"), ("Debets", "Kredīts"), ("Debetas", "Kreditas")),
    ],
)
def test_sides_are_known_in_many_languages(out: str, into: str) -> None:
    part = only_part(f"""
        Date;Description;Amount;Type
        03/12/2026;SALARY;1850,00;{into}
        24/12/2026;BAKERY;4,10;{out}
    """)
    assert (amounts(part), doubts(part)) == (["1850.00", "-4.10"], [(), ()])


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


@pytest.mark.parametrize(
    ("amount", "currency"), [("Card amount, (UAH)", "UAH"), ("Card amount", None)]
)
def test_balances_say_when_the_currency_is_the_one_of_a_purchase(
    amount: str, currency: str | None
) -> None:
    """Aucun de ces mots ne dit que « Operation » parle du prix affiché au loin."""
    titles = f"Date;Description;{amount};Operation amount;Operation currency;Balance"
    cinema = "18/12/2026;CINEMA;-90.50;-90.50;UAH;18500.00"
    rent = "14/12/2026;RENT;-409.50;-409.50;UAH;18590.50"
    at_home = read("\n".join([titles, cinema, rent]))
    assert at_home.parts[0].currency == "UAH"
    travel = "20/12/2026;HARBOUR BAKERY;-1205.00;-25.00;EUR;17295.00"
    bread = "28/12/2026;BAKERY;-41.25;-41.25;UAH;17253.75"
    text = "\n".join([titles, bread, travel, cinema, rent])
    # Une disposition retenue d'un relevé sans voyage ne prouve rien.
    for layouts in ((), (at_home.layout,)):
        part = only_part(text, layouts=layouts)
        assert amounts(part) == ["-409.50", "-90.50", "-1205.00", "-41.25"]
        assert (part.check, part.closing) == (BalanceCheck.RIGHT, Decimal("17253.75"))
        assert part.currency == currency
    # Le voyage est la dernière opération : sans lui, les soldes se suivent déjà.
    part = only_part("\n".join([titles, travel, cinema, rent]))
    assert (part.closing, part.currency) == (Decimal("17295.00"), currency)
    # La personne l'a dit elle-même : c'est bien la devise du compte.
    assert len(read(text, roles=at_home.layout.roles).parts) == 2


def test_each_currency_of_an_app_keeps_its_own_balance() -> None:
    """Deux porte-monnaie dans un fichier : leurs soldes ne se suivent pas, et le disent."""
    euros, dollars, pounds = read("""
        Date;Description;Amount;Currency;Balance
        03/12/2026;SALARY;100,00;EUR;100,00
        04/12/2026;TO DOLLARS;-50,00;EUR;50,00
        04/12/2026;FROM EUROS;54,00;USD;54,00
        05/12/2026;BAKERY;-4,00;USD;50,00
        06/12/2026;CAFE;-3,00;EUR;47,00
        07/12/2026;GIFT;20,00;GBP;20,00
    """).parts
    assert [part.currency for part in (euros, dollars, pounds)] == ["EUR", "USD", "GBP"]
    assert (amounts(dollars), dollars.closing) == (["54.00", "-4.00"], Decimal("50.00"))
    assert euros.check is dollars.check is BalanceCheck.RIGHT


def test_an_empty_wallet_does_not_follow_another_one() -> None:
    """Tous les euros sont devenus des dollars : les deux soldes passent par zéro."""
    euros, dollars = read("""
        Date;Description;Amount;Currency;Balance
        03/12/2026;TOP-UP;50.00;EUR;50.00
        04/12/2026;TO DOLLARS;-50.00;EUR;0.00
        04/12/2026;FROM EUROS;54.00;USD;54.00
    """).parts
    assert (euros.currency, amounts(euros)) == ("EUR", ["50.00", "-50.00"])
    assert (dollars.currency, amounts(dollars)) == ("USD", ["54.00"])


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
        "Data księgowania;Data waluty",
        # Un intitulé inconnu, mais une seule autre colonne de jours.
        "Bu-Tag;Wert",
        "Zyxw;Date valeur",
        "Zyxw;Értéknap",
        "Zyxw;Arvopäivä",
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
    part = only_part(text)
    assert days(part) == ["2026-12-14", "2026-12-24"]
    # Et ce n'est jamais celle de l'achat : une carte à débit différé la répète tout le mois.
    assert [line.other_day for line in part.operations] == [None, None]


@pytest.mark.parametrize(
    "titles",
    [
        "Date operation;Date de comptabilisation",
        "Transaction Date;Posting Date",
        "Started Date;Completed Date",
        "Umsatzdatum;Buchungstag",
        "Transactiedatum;Boekdatum",
        "Data operazione;Data contabile",
        "Date;Date comptable",
    ],
)
@pytest.mark.parametrize("is_debit_first", [False, True])
def test_the_purchase_and_the_debit_are_both_kept(titles: str, is_debit_first: bool) -> None:
    """La banque connectée ne donne parfois que le débit : c'est le même achat."""
    dates = [titles.split(";"), ["24/12/2026", "28/12/2026"], ["14/12/2026", "14/12/2026"]]
    rests = [
        "Zyxw date valeur;Libellé;Montant",
        "31/12/2026;CAFE;-4,10",
        "31/12/2026;LOYER;-650,00",
    ]
    ordered = [line[::-1] if is_debit_first else line for line in dates]
    statement = read(
        "\n".join(";".join([*line, rest]) for line, rest in zip(ordered, rests, strict=True))
    )
    both = (ColumnRole.DAY, ColumnRole.OTHER_DAY)
    assert statement.layout.roles[:2] == (both[::-1] if is_debit_first else both)
    assert statement.layout.roles[2] is ColumnRole.IGNORED
    (part,) = statement.parts
    assert days(part) == ["2026-12-14", "2026-12-24"]
    assert [line.other_day for line in part.operations] == [None, date(2026, 12, 28)]


def test_the_value_date_alone_is_the_day() -> None:
    statement = read("Pays;Date valeur;Libellé;Montant\nFrance;24/12/2026;CAFE;-4,10")
    assert statement.layout.roles[:2] == (ColumnRole.IGNORED, ColumnRole.DAY)
    assert days(statement.parts[0]) == ["2026-12-24"]


def test_two_unknown_columns_of_days_are_asked() -> None:
    text = "Zyxw;Wvut;Date valeur;Libellé;Montant\n24/12/2026;25/12/2026;26/12/2026;CAFE;-4,10"
    asked = read(text)
    assert asked.parts == () and len(asked.columns) == 5
    # La personne dit laquelle est l'achat, et laquelle le débit.
    roles = (ColumnRole.OTHER_DAY, ColumnRole.DAY, *asked.layout.roles[2:])
    (line,) = only_part(text, roles=roles).operations
    assert (line.day, line.other_day) == (date(2026, 12, 25), date(2026, 12, 24))
