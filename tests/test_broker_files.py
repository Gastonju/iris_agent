"""Relevés de courtiers : les formats connus, les nombres ambigus, et les fichiers piégés.

Les fichiers sont inventés, à la forme de ceux qu'exportent de vrais courtiers.
"""

from __future__ import annotations

import struct
import time
import tracemalloc
import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from modules.portfolio.entities.broker_statement import (
    FoundLine,
    LineDoubt,
    Statement,
)
from modules.portfolio.use_cases.read_broker_lines import read_broker_lines
from shared import pdf_answers, table_file
from shared.table_cells import Habits, find_currency, find_habits
from shared.table_file import open_table, read_table_file
from shared.table_problem import FileProblem, TableFileError
from tests._pdf_files import sentence, write_pdf

_TODAY = date(2026, 12, 26)
_CURRENCIES = ("EUR", "USD", "GBP", "CHF")
_WORLD, _TOTAL, _APPLE = "LU1681043599", "FR0000120271", "US0378331005"
_LVMH, _VODAFONE, _SAP = "FR0000121014", "GB00BH4HKS39", "DE0007164600"


def _read(folder: Path, name: str, text: str, encoding: str = "utf-8") -> Statement:
    path = folder / name
    path.write_bytes(text.encode(encoding))
    return read_broker_lines(read_table_file(path), _CURRENCIES, _TODAY)


# ─── Ce qui est détenu ────────────────────────────────────────────────────────


def test_a_french_list_of_holdings_in_an_old_encoding(tmp_path: Path) -> None:
    text = (
        '"name";"isin";"quantity";"buyingPrice";"lastPrice";"amount";"variation"\n'
        f'"AMUNDI MSCI WORLD é";"{_WORLD}";"12,0000";"431,2500";"520,1";"6241,2";"20,6"\n'
        f'"TOTALENERGIES";"{_TOTAL}";"1 030";"50,25";"55,1";"56753";"0"\n'
    )
    lines = _read(tmp_path, "positions.csv", text, "cp1252").lines
    assert lines == (
        FoundLine(_WORLD, "AMUNDI MSCI WORLD é", 12, 431.25, None, None),
        FoundLine(_TOTAL, "TOTALENERGIES", 1_030, 50.25, None, None),
    )


def test_a_german_list_of_holdings(tmp_path: Path) -> None:
    text = (
        "Bezeichnung;ISIN;Stück;Einstandskurs;Währung;Kurswert\n"
        f"SAP SE;{_SAP};10;1.110,50;EUR;2.300,00\n"
    )
    (line,) = _read(tmp_path, "depot.csv", text).lines
    assert (line.quantity, line.price, line.currency, line.is_sure) == (10, 1_110.5, "EUR", True)


def test_the_price_of_the_day_is_not_taken_for_the_price_paid(tmp_path: Path) -> None:
    text = (
        "Libellé;Code ISIN;Quantité;Cours;Devise;Valorisation;Date\n"
        f"LVMH;{_LVMH};3;612,30;EUR;1836,90;24/12/2026\n"
    )
    (line,) = _read(tmp_path, "valeurs.csv", text).lines
    assert (line.quantity, line.price) == (3, 612.3)
    # Lue, mais signalée : l'écran ne la cochera pas.
    assert line.doubts == (LineDoubt.TODAY_PRICE,) and not line.is_sure
    # « Date », dans la liste de ce qui est détenu, est celle du relevé.
    assert line.day is None


def test_a_total_cost_is_divided_by_the_quantity(tmp_path: Path) -> None:
    text = f"ISIN,Quantity,Total cost,Currency\n{_APPLE},4,800.00,USD\n"
    (line,) = _read(tmp_path, "cost.csv", text).lines
    assert (line.price, line.is_sure) == (200, True)


# ─── Les opérations ───────────────────────────────────────────────────────────

_DEGIRO = (
    "Date,Heure,Produit,Code ISIN,Place boursière,Lieu d'exécution,Quantité,Cours,,Montant devise "
    "locale,,Montant,,Taux de change,Frais de courtage,,Total,,ID Ordre\n"
    f"12-03-2026,09:31,APPLE INC,{_APPLE},NDQ,XNAS,-2,"
    '"212,50",USD,"425,00",USD,"391,00",EUR,"1,0869","-2,00",EUR,"389,00",EUR,abc\n'
    f"25-02-2026,09:31,APPLE INC,{_APPLE},NDQ,XNAS,8,"
    '"180,50",USD,"-1444,00",USD,"-1330,00",EUR,"1,0857","-2,00",EUR,"-1332,00",EUR,abc\n'
)


def test_sales_are_taken_off_what_was_bought_before(tmp_path: Path) -> None:
    statement = _read(tmp_path, "transactions.csv", _DEGIRO)
    # 8 achetées le 25 février, 2 vendues le 12 mars. Le prix est en dollars, pas en euros.
    assert statement.lines == (FoundLine(_APPLE, "APPLE INC", 6, 180.5, "USD", date(2026, 2, 25)),)


def test_pence_become_pounds_and_dividends_are_ignored(tmp_path: Path) -> None:
    text = (
        "Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),"
        "Exchange rate,Result,Total,Currency (Total)\n"
        "Deposit,2026-01-02 08:00:00,,,,,,,,,1000.00,EUR\n"
        f"Market buy,2026-01-05 08:00:02,{_VODAFONE},VOD,Vodafone,100.00,85.42,GBX,86.5,,98.7,EUR\n"
        f"Dividend (Ordinary),2026-02-05 08:00:02,{_VODAFONE},VOD,Vod,100.00,4.5,GBX,,,5.1,EUR\n"
        f"Limit sell,2026-03-05 08:00:02,{_VODAFONE},VOD,Vod,40.00,90.1,GBX,86.5,1.2,41.7,EUR\n"
    )
    (line,) = _read(tmp_path, "t212.csv", text).lines
    assert (line.quantity, line.currency, line.day) == (60, "GBP", date(2026, 1, 5))
    assert line.price == pytest.approx(0.8542)
    assert line.is_sure


def test_american_numbers_and_dates(tmp_path: Path) -> None:
    text = (
        "Trade Date,Type,ISIN,Name,Quantity,Price,Amount,Currency\n"
        f'01/25/2026,Buy,{_APPLE},Apple,"1,200",180.25,"216,300.00",USD\n'
    )
    (line,) = _read(tmp_path, "us.csv", text).lines
    assert (line.quantity, line.price, line.day) == (1_200, 180.25, date(2026, 1, 25))


def test_what_was_sold_is_counted_and_what_makes_no_sense_is_named(tmp_path: Path) -> None:
    text = (
        "Date;Sens;ISIN;Libellé;Quantité;Prix;Devise\n"
        f"01/02/2026;Achat;{_LVMH};LVMH;3;600,5;EUR\n"
        f"01/03/2026;Vente;{_LVMH};LVMH;3;650,5;EUR\n"
        f"02/03/2026;Vente;{_TOTAL};TTE;3;50,5;EUR\n"
    )
    # TotalEnergies vendue sans avoir été achetée : le relevé ne remonte pas assez loin.
    assert _read(tmp_path, "ordres.csv", text) == Statement((), sold=1, unclear=(_TOTAL,))


def test_a_sale_reduces_each_earlier_purchase_in_the_same_proportion(tmp_path: Path) -> None:
    text = (
        "Date;Sens;ISIN;Quantité;Prix;Devise\n"
        f"01/02/2026;Achat;{_LVMH};6;500,5;EUR\n"
        f"01/03/2026;Achat;{_LVMH};2;600,5;EUR\n"
        f"15/03/2026;Vente;{_LVMH};4;650,5;EUR\n"
        f"20/04/2026;Achat;{_LVMH};1;700,5;EUR\n"
    )
    lines = _read(tmp_path, "ordres.csv", text).lines
    assert [(line.quantity, line.price) for line in lines] == [(3, 500.5), (1, 600.5), (1, 700.5)]


def test_a_number_read_a_thousand_times_too_big_is_not_sure(tmp_path: Path) -> None:
    text = (
        f"Date;Sens;ISIN;Quantité;Prix;Montant;Devise\n01/02/2026;Achat;{_LVMH};2;500,5;1,001;EUR\n"
    )
    (line,) = _read(tmp_path, "ordres.csv", text).lines
    assert not line.is_sure


def test_a_date_in_the_future_is_forgotten(tmp_path: Path) -> None:
    text = f"Date;Sens;ISIN;Quantité;Prix\n01/02/2027;Achat;{_LVMH};2;500,5\n"
    (line,) = _read(tmp_path, "ordres.csv", text).lines
    assert line.day is None


# ─── Ce qui se lit de deux façons ─────────────────────────────────────────────


def test_three_decimals_everywhere_are_never_taken_for_thousands_in_silence(
    tmp_path: Path,
) -> None:
    text = f"ISIN;Quantité;Prix de revient;Devise\n{_WORLD};1,234;85,123;EUR\n"
    (line,) = _read(tmp_path, "positions.csv", text).lines
    assert line.doubts == (LineDoubt.TWO_READINGS,) and not line.is_sure
    # Un seul nombre clair dans le fichier suffit : la virgule précède les décimales.
    text += f"{_LVMH};0,5;600,1;EUR\n"
    sure = _read(tmp_path, "positions.csv", text).lines[0]
    assert (sure.quantity, sure.price, sure.is_sure) == (1.234, 85.123, True)


def test_the_name_of_a_fund_does_not_tell_how_numbers_are_written(tmp_path: Path) -> None:
    text = (
        "Name;ISIN;Quantity;Average price;Currency\n"
        f"World 1.5 degrees climate;{_WORLD};1,234;85,123;EUR\n"
    )
    (line,) = _read(tmp_path, "positions.csv", text).lines
    assert line.doubts == (LineDoubt.TWO_READINGS,)


def test_the_price_of_the_day_checks_the_quantity_of_what_is_held(tmp_path: Path) -> None:
    text = (
        "ISIN;Quantité;Prix de revient;Cours;Valorisation;Devise\n"
        f"{_LVMH};1.234;500,5;600,5;741,02;EUR\n{_TOTAL};10;50,5;55,5;555,00;EUR\n"
    )
    wrong, right = _read(tmp_path, "positions.csv", text).lines
    assert wrong.doubts == (LineDoubt.OTHER_AMOUNT,)
    assert right.is_sure


def test_a_column_of_gains_is_not_the_amount(tmp_path: Path) -> None:
    text = (
        "ISIN;Quantité;Prix de revient;Cours;+/- Value;Plus-value latente;Devise\n"
        f"{_LVMH};3;500,5;600,5;300,00;300,00;EUR\n"
    )
    (line,) = _read(tmp_path, "positions.csv", text).lines
    assert line.is_sure


@pytest.mark.parametrize(
    ("header", "written", "day", "is_sure"),
    [
        # Rien dans ce fichier ne dit si le 3 est le jour ou le mois.
        ("Trade Date,Side,ISIN,Quantity,Price,Currency", "03/05/2026", date(2026, 5, 3), False),
        ("Date,Sens,ISIN,Quantité,Prix,Devise", "03/05/2026", date(2026, 5, 3), True),
        ("Trade Date,Side,ISIN,Quantity,Price,Currency", "05/05/2026", date(2026, 5, 5), True),
        ("Trade Date,Side,ISIN,Quantity,Price,Currency", "03.05.2026", date(2026, 5, 3), True),
        ("Trade Date,Side,ISIN,Quantity,Price,Currency", "2026-05-03", date(2026, 5, 3), True),
        ("Trade Date,Side,ISIN,Quantity,Price,Currency", "3 May 2026", date(2026, 5, 3), True),
    ],
)
def test_a_date_that_reads_two_ways_is_to_be_checked(
    tmp_path: Path, header: str, written: str, day: date, is_sure: bool
) -> None:
    text = f"{header}\n{written},Buy,{_APPLE},2,180.25,USD\n"
    (line,) = _read(tmp_path, "trades.csv", text).lines
    assert (line.day, line.is_sure) == (day, is_sure)
    assert line.doubts == (() if is_sure else (LineDoubt.DAY_OR_MONTH,))


@pytest.mark.parametrize(
    "status",
    [
        *("Annulé", "Rejeté", "Cancelled", "Storniert", "En attente", "En cours", "En carnet"),
        *("Open", "Submitted", "Working", "Inactive", "Offen", "Gelöscht", "Non exécuté"),
        *("Not filled", "Unfilled"),
    ],
)
def test_an_order_that_was_not_carried_out_does_not_count(tmp_path: Path, status: str) -> None:
    text = (
        "Date;Sens;ISIN;Quantité;Prix;Devise;Statut\n"
        f"13/02/2026;Achat;{_LVMH};3;600,5;EUR;Exécuté\n"
        f"14/02/2026;Achat;{_LVMH};5;601,5;EUR;{status}\n"
    )
    statement = _read(tmp_path, "ordres.csv", text)
    assert [line.quantity for line in statement.lines] == [3]
    assert statement.cancelled == 1


@pytest.mark.parametrize("status", ["Partiellement exécuté", "Partially cancelled", "Statut 7"])
def test_an_order_is_sure_only_when_known_to_be_carried_out(tmp_path: Path, status: str) -> None:
    head = "Date;Sens;ISIN;Quantité;Prix;Devise;Statut\n"
    bought = f"13/02/2026;Achat;{_LVMH};5;600,5;EUR;"
    (line,) = _read(tmp_path, "ordres.csv", f"{head}{bought}{status}\n").lines
    assert line.doubts == (LineDoubt.NOT_CONFIRMED,)
    for done in ("Exécuté", "Filled", "Ausgeführt", ""):
        (line,) = _read(tmp_path, "ordres.csv", f"{head}{bought}{done}\n").lines
        assert line.is_sure
    # Une vente dont rien ne dit qu'elle est faite ne retire rien, et le dit.
    text = f"{head}{bought}Exécuté\n14/02/2026;Vente;{_LVMH};5;601,5;EUR;{status}\n"
    (line,) = _read(tmp_path, "ordres.csv", text).lines
    assert (line.quantity, line.doubts) == (5, (LineDoubt.NOT_CONFIRMED,))


def test_an_open_position_is_held_and_a_closed_one_is_not(tmp_path: Path) -> None:
    text = (
        "ISIN;Quantité;Prix de revient;Devise;Statut\n"
        f"{_LVMH};3;500,5;EUR;Ouvert\n{_TOTAL};8;50,5;EUR;Clôturé\n"
    )
    statement = _read(tmp_path, "positions.csv", text)
    assert [(line.isin, line.is_sure) for line in statement.lines] == [(_LVMH, True)]
    assert statement.sold == 1


_CLOSED = (
    "Action,Amount,Units,Open Date,Close Date,Profit(USD),Open Rate,Close Rate,Type,ISIN\n"
    f"Buy Apple,1000.55,5.5,25/03/2026 14:30,26/06/2026 15:00,120.33,181.92,203.8,Stocks,{_APPLE}\n"
)


def test_positions_already_sold_are_left_aside(tmp_path: Path) -> None:
    statement = _read(tmp_path, "closed.csv", _CLOSED)
    assert (statement.lines, statement.sold) == ((), 1)
    head = "Libellé;ISIN;Quantité;Prix d'achat;Prix de vente;Date d'achat;Date de vente;Devise\n"
    text = (
        f"{head}LVMH;{_LVMH};3;600,50;650,20;25/03/2026;26/06/2026;EUR\n"
        f"Total;{_TOTAL};8;50,50;;25/03/2026;;EUR\n"
    )
    statement = _read(tmp_path, "positions.csv", text)
    assert [(line.isin, line.is_sure) for line in statement.lines] == [(_TOTAL, True)]
    assert statement.sold == 1


def test_a_sale_price_or_a_closing_day_alone_is_only_a_doubt(tmp_path: Path) -> None:
    """« Prix de vente » peut être le cours du jour, « Date de clôture » celle du relevé."""
    for title, written in (("Prix de vente", "650,20"), ("Date de clôture", "24/12/2026")):
        text = f"ISIN;Quantité;PRU;Devise;{title}\n{_LVMH};3;600,50;EUR;{written}\n"
        (line,) = _read(tmp_path, "positions.csv", text).lines
        assert line.doubts == (LineDoubt.MAYBE_SOLD,)
    text = (
        f"Date,Side,ISIN,Quantity,Buy/Sell Price,Currency\n2026-05-13,Buy,{_APPLE},2,180.25,USD\n"
    )
    (line,) = _read(tmp_path, "trades.csv", text).lines
    assert (line.price, line.is_sure) == (180.25, True)


def test_each_table_of_a_statement_has_its_own_columns(tmp_path: Path) -> None:
    held = f"ISIN,Units,Open Date,Open Rate,Currency\n{_VODAFONE},7,2026-05-13,1.25,GBP\n"
    statement = _read(tmp_path, "tout.csv", f"{held}\n{_CLOSED}")
    assert [(line.isin, line.quantity, line.price) for line in statement.lines] == [
        (_VODAFONE, 7, 1.25)
    ]
    assert statement.sold == 1


def test_operations_are_not_added_to_what_is_held(tmp_path: Path) -> None:
    held = f"ISIN;Quantité;Prix de revient;Devise\n{_LVMH};3;500,5;EUR\n"
    trades = f"Date;Sens;ISIN;Quantité;Prix;Devise\n13/02/2026;Achat;{_LVMH};3;500,5;EUR\n"
    for text in (f"{held}\n{trades}", f"{trades}\n{held}"):
        (line,) = _read(tmp_path, "tout.csv", text).lines
        assert (line.quantity, line.is_sure) == (3, True)
    # Deux comptes, ou deux fois la même liste : seule la personne le sait.
    first, second = _read(tmp_path, "tout.csv", f"{held}\n{held}").lines
    assert first.doubts == second.doubts == (LineDoubt.TWICE,)


@pytest.mark.parametrize(
    ("amount", "is_sure"), [("1801,50", True), ("2700,00", True), ("2704,00", False)]
)
def test_quantity_times_price_must_be_close_to_the_amount(
    tmp_path: Path, amount: str, is_sure: bool
) -> None:
    head = "Date;Sens;ISIN;Quantité;Prix;Montant;Devise\n"
    text = f"{head}13/02/2026;Achat;{_LVMH};3;600,50;{amount};EUR\n"
    (line,) = _read(tmp_path, "ordres.csv", text).lines
    assert line.doubts == (() if is_sure else (LineDoubt.OTHER_AMOUNT,))


def test_the_day_of_the_report_is_not_the_day_of_the_purchase(tmp_path: Path) -> None:
    text = (
        "CurrencyPrimary,ISIN,ReportDate,Quantity,MarkPrice,PositionValue,CostBasisPrice\n"
        f"USD,{_APPLE},2026-12-24,4,250.5,1002,180.25\n"
    )
    (line,) = _read(tmp_path, "flex.csv", text).lines
    assert (line.price, line.day, line.is_sure) == (180.25, None, True)


def test_shares_that_came_without_being_bought_are_shown_to_be_checked(tmp_path: Path) -> None:
    text = (
        "Date;Opération;ISIN;Quantité;Cours;Devise\n"
        f"13/02/2026;Transfert entrant;{_LVMH};10;600,5;EUR\n"
        f"14/02/2026;Achat;{_TOTAL};8;50,5;EUR\n"
        f"15/02/2026;Transfert sortant;{_TOTAL};8;51,5;EUR\n"
        f"16/02/2026;Achat;{_SAP};1;100,5;EUR\n"
        f"17/02/2026;Dividende;{_SAP};1;2,5;EUR\n"
    )
    came, left, bought = _read(tmp_path, "ordres.csv", text).lines
    # Le cours du jour du transfert n'est pas ce que la personne a payé.
    assert (came.quantity, came.price, came.doubts) == (10, None, (LineDoubt.MOVED,))
    assert (left.quantity, left.price, left.doubts) == (8, 50.5, (LineDoubt.MOVED,))
    assert bought.is_sure


@pytest.mark.parametrize("value", ["nan", "inf", "1e999"])
def test_a_number_that_is_not_one_is_never_kept(tmp_path: Path, value: str) -> None:
    head = "".join(
        f'<c r="{column}1" t="inlineStr"><is><t>{title}</t></is></c>'
        for column, title in zip("ABC", ("ISIN", "Quantité", "PRU"), strict=True)
    )
    code = f'<c t="inlineStr"><is><t>{_LVMH}</t></is></c>'
    rows = (
        f"<row>{head}</row><row>{code}<c><v>{value}</v></c><c><v>600.5</v></c></row>"
        f"<row>{code}<c><v>3</v></c><c><v>{value}</v></c></row>"
    )
    path = _workbook(tmp_path / "releve.xlsx", rows)
    (line,) = read_broker_lines(read_table_file(path), _CURRENCIES, _TODAY).lines
    assert (line.quantity, line.price, line.is_sure) == (3, None, False)
    assert Habits().number("9" * 400) is None


# ─── Un PDF, sans colonnes ────────────────────────────────────────────────────


def test_a_pdf_gives_the_codes_and_the_numbers_that_multiply(tmp_path: Path) -> None:
    drawing = "\n".join(
        sentence(text, 700 - 20 * n)
        for n, text in enumerate(
            (
                "Releve de portefeuille au 24/12/2026",
                f"{_LVMH} LVMH",
                "3 612,30 EUR 1 836,90 EUR",
                f"{_APPLE} APPLE",
            )
        )
    )
    path = write_pdf(tmp_path / "releve.pdf", drawing)
    lvmh, apple = read_broker_lines(read_table_file(path), _CURRENCIES, _TODAY).lines
    # « 3 612,30 » se lit aussi 3 612,30 : seul 3 x 612,30 = 1 836,90 est écrit plus loin.
    assert (lvmh.quantity, lvmh.price, lvmh.currency) == (3, 612.3, "EUR")
    assert (apple.quantity, apple.price) == (None, None)
    # Rien d'un PDF n'est coché d'avance.
    assert not lvmh.is_sure and not apple.is_sure


@pytest.mark.parametrize(
    ("text", "quantity", "price"),
    (
        ("{code} TOTALENERGIES 10 612,30 EUR 6 123,00 EUR", 10, 612.3),
        ("{code} achat du 03/12/2026 10 612,30 6 123,00 EUR", 10, 612.3),
        # Trois décimales se lisent de deux façons : les autres nombres disent laquelle.
        ("{code} 4,175 31,67 EUR 132,22 EUR", 4.175, 31.67),
        ("{code} 10,000 612,30 EUR 6 123,00 EUR", 10, 612.3),
        # Une date n'est pas trois nombres, dont jour x mois ferait un achat.
        ("{code} 15/06/2026 10 90,25 EUR 902,50 EUR", 10, 90.25),
        ("{code} 2026-12-03 10 36,15 EUR 361,50 EUR", 10, 36.15),
        # Un nombre du nom, écrit autrement que les montants, ne les fait pas lire autrement.
        ("Total 101 300,00\n{code} Galet 1.5 UCITS 200 506,50 101 300,00", 200, 506.5),
        ("{code} Elan Act. 0,25 4 309.99 EUR 1 239.96 EUR", 4, 309.99),
        # Ni une date à points ni un téléphone ne montrent le signe des décimales.
        ("{code} Elan Act. 0,25 24.12.2026 34 132.14 4'492.76 tel 01.23.45.67.89", 34, 132.14),
    ),
)
def test_the_numbers_of_lines_without_columns_are_read_one_way(
    text: str, quantity: float, price: float
) -> None:
    # Ce que donne un PDF : une ligne par rangée, dont le premier nombre est souvent le code du
    # titre, qui ne dit rien des décimales.
    rows = [[line.format(code=_TOTAL)] for line in text.split("\n")]
    (found,) = read_broker_lines(rows, _CURRENCIES, _TODAY).lines
    assert (found.quantity, found.price) == (quantity, price)


# ─── Excel ────────────────────────────────────────────────────────────────────

_NAMESPACE = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_STYLES = (
    f'<styleSheet {_NAMESPACE}><numFmts><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>'
    '<numFmt numFmtId="165" formatCode="[Red]0.00&quot; days&quot;"/></numFmts>'
    '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>'
)


def _workbook(
    path: Path, rows: str, texts: Sequence[str] = (), styles: str | bytes = _STYLES
) -> Path:
    shared = "".join(f"<si><t>{text}</t></si>" for text in texts)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as book:
        book.writestr("xl/sharedStrings.xml", f"<sst {_NAMESPACE}>{shared}</sst>")
        book.writestr("xl/styles.xml", styles)
        sheet = f"<worksheet {_NAMESPACE}><sheetData>{rows}</sheetData></worksheet>"
        book.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def _add_sheet(path: Path, name: str, rows: str) -> None:
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as book:
        sheet = f"<worksheet {_NAMESPACE}><sheetData>{rows}</sheetData></worksheet>"
        book.writestr(f"xl/worksheets/{name}.xml", sheet)


def _cells(*rows: Sequence[str]) -> str:
    return "".join(
        "<row>" + "".join(f'<c t="inlineStr"><is><t>{text}</t></is></c>' for text in row) + "</row>"
        for row in rows
    )


def test_a_sheet_of_closed_positions_is_not_added_to_the_open_ones(tmp_path: Path) -> None:
    title = ("ISIN", "Units", "Open Rate", "Open Date")
    held = _cells(title, (_APPLE, "2", "180.25", "2026-05-13"))
    sold = _cells((*title, "Close Date"), (_APPLE, "5", "150.25", "2026-01-13", "2026-04-13"))
    path = _workbook(tmp_path / "releve.xlsx", held)
    _add_sheet(path, "sheet2", sold)
    statement = read_broker_lines(read_table_file(path), _CURRENCIES, _TODAY)
    assert [(line.quantity, line.price) for line in statement.lines] == [(2, 180.25)]


def test_a_spreadsheet_keeps_its_numbers_dates_and_empty_cells(tmp_path: Path) -> None:
    rows = (
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c>'
        '<c r="D1" t="inlineStr"><is><t>Prix de revient</t></is></c>'
        '<c r="E1" t="s"><v>2</v></c></row>'
        f'<row r="2"><c r="A2" t="inlineStr"><is><t>{_LVMH}</t></is></c><c r="C2"><v>3</v></c>'
        '<c r="D2" s="2"><v>612.3</v></c><c r="E2" s="1"><v>46016.4</v></c></row>'
    )
    path = _workbook(tmp_path / "releve.xlsx", rows, ("ISIN", "Quantité", "Date d&apos;achat"))
    assert read_table_file(path)[1] == [_LVMH, "", 3.0, 612.3, date(2025, 12, 25)]
    (line,) = read_broker_lines(read_table_file(path), _CURRENCIES, _TODAY).lines
    assert (line.quantity, line.price, line.day) == (3, 612.3, date(2025, 12, 25))


@pytest.mark.parametrize(
    "head",
    [
        '<!DOCTYPE styleSheet [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>',
        '<!DOCTYPE styleSheet SYSTEM "http://example.com/piege.dtd">',
    ],
)
def test_hidden_xml_definitions_are_refused(tmp_path: Path, head: str) -> None:
    path = _workbook(tmp_path / "piege.xlsx", "", styles=head + _STYLES)
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is FileProblem.UNREADABLE


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-7", "cp037"])
def test_an_encoding_that_could_hide_definitions_is_refused(tmp_path: Path, encoding: str) -> None:
    """Le contrôle cherche des lettres : dans un autre encodage, il ne les verrait pas."""
    head = '<!DOCTYPE styleSheet [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
    styles = f'<?xml version="1.0" encoding="{encoding}"?>{head}{_STYLES}'.encode(encoding)
    path = _workbook(tmp_path / "piege.xlsx", "", styles=styles)
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is FileProblem.UNREADABLE


def test_a_sheet_that_would_fill_the_memory_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 1_000)
    path = _workbook(tmp_path / "bombe.xlsx", "<row/>" * 1_000)
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is FileProblem.TOO_BIG


@pytest.mark.parametrize(
    ("limit", "rows", "problem"),
    [
        ("_MOST_CELLS", "<row><c/><c/></row>" * 6, FileProblem.TOO_LONG),
        ("_MOST_PARTS_OF_A_ROW", f"<row>{'<c/>' * 11}</row>", FileProblem.UNREADABLE),
    ],
    ids=["trop de cellules", "une ligne sans fin"],
)
def test_a_small_file_that_unfolds_into_millions_of_cells_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    rows: str,
    problem: FileProblem,
) -> None:
    path = _workbook(tmp_path / "piege.xlsx", rows)
    assert read_table_file(path)
    monkeypatch.setattr(table_file, limit, 10)
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is problem


def test_parts_that_never_close_are_counted_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chacune reste en mémoire : attendre la fin du fichier la remplirait."""
    monkeypatch.setattr(table_file, "_MOST_PARTS_OF_A_ROW", 10)
    with pytest.raises(TableFileError) as caught:
        read_table_file(_workbook(tmp_path / "piege.xlsx", "<row>" + "<c>" * 20))
    assert caught.value.problem is FileProblem.UNREADABLE
    # Refusé avant la fin, et non parce que la fin manque.
    assert type(caught.value.__cause__) is ValueError


def test_a_size_that_lies_does_not_fill_the_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La taille annoncée vient du fichier : seul compte ce qui se déplie vraiment."""
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 1_000)
    path = _workbook(tmp_path / "bombe.xlsx", "<row/>" * 2_000_000)
    content = bytearray(path.read_bytes())
    # La feuille est la dernière du sommaire. Elle fait 12 Mo, et en annonce 100 octets.
    struct.pack_into("<I", content, content.rindex(b"PK\x01\x02") + 24, 100)
    path.write_bytes(content)
    tracemalloc.start()
    try:
        with pytest.raises(TableFileError) as caught:
            read_table_file(path)
        assert tracemalloc.get_traced_memory()[1] < 1_000_000
    finally:
        tracemalloc.stop()
    assert caught.value.problem is FileProblem.UNREADABLE


def test_sheets_that_are_too_big_together_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chacune passerait. Un fichier de 20 Mo peut en contenir des centaines, de 50 Mo chacune."""
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 3_000)
    path = _workbook(tmp_path / "piege.xlsx", "<row/>" * 250)
    assert len(read_table_file(path)) == 250
    _add_sheet(path, "sheet2", "<row/>" * 250)
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is FileProblem.TOO_BIG


def test_a_sheet_listed_twice_is_read_once(tmp_path: Path) -> None:
    """Citée dix mille fois, elle prendrait des heures."""
    path = _workbook(tmp_path / "piege.xlsx", "<row><c><v>1</v></c></row>")
    with pytest.warns(UserWarning, match="Duplicate name"):
        _add_sheet(path, "sheet1", "<row><c><v>2</v></c></row>")
    assert read_table_file(path) == [[2.0]]


@pytest.mark.parametrize(("cells", "is_read"), [(50, True), (51, False)])
def test_a_text_counts_for_each_cell_that_shows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cells: int, is_read: bool
) -> None:
    """Écrit une seule fois dans le fichier, il est étudié autant de fois qu'il est montré."""
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 5_000)
    row = '<c t="s"><v>0</v></c>' * cells
    path = _workbook(tmp_path / "releve.xlsx", f"<row>{row}</row>", ("a" * 100,))
    if is_read:
        assert read_table_file(path) == [["a" * 100] * cells]
        return
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    assert caught.value.problem is FileProblem.TOO_BIG


@pytest.mark.parametrize(("start", "expected"), [(900, date(2025, 12, 25)), (1_000, 46016.0)])
def test_only_the_start_of_a_number_format_is_read(
    tmp_path: Path, start: int, expected: date | float
) -> None:
    """Un vrai format tient en quelques mots. Un seul de 49 Mo figeait la fenêtre dix secondes."""
    styles = _STYLES.replace("dd/mm/yyyy", "0" * start + "dd/mm/yyyy")
    path = _workbook(tmp_path / "a.xlsx", '<row><c s="1"><v>46016</v></c></row>', styles=styles)
    assert read_table_file(path) == [[expected]]


def test_a_number_format_made_to_take_hours_is_read_at_once(tmp_path: Path) -> None:
    styles = _STYLES.replace("[Red]0.00", "[" * 100_000)
    path = _workbook(tmp_path / "piege.xlsx", "<row/>", styles=styles)
    start = time.perf_counter()
    assert read_table_file(path) == [[]]
    assert time.perf_counter() - start < 3


@pytest.mark.parametrize(
    "rows",
    [
        [["ISIN", "Quantité", "Libellé"], [_LVMH, "3", " " * 20_000]],
        [["ISIN", "Quantité", "Prix d'achat" + "é" * 100_000], *[[_LVMH, "3", "10"]] * 1_000],
        [[f"{_LVMH} 3 titres"], ["12,5 " * 600]],
        [[f"{_LVMH} 3 titres"], ["123 " * 30]],
    ],
    ids=["espaces", "colonne", "nombres", "milliers"],
)
def test_a_statement_made_to_take_hours_is_read_at_once(rows: list[list[str]]) -> None:
    """Un fil à part ne suffit pas : tant que dure une même recherche, la fenêtre reste figée."""
    start = time.perf_counter()
    lines = read_broker_lines(rows, _CURRENCIES, _TODAY).lines
    assert time.perf_counter() - start < 3
    assert {line.isin for line in lines} == {_LVMH}


def test_numbers_far_from_the_code_do_not_hide_its_price() -> None:
    rows = [[_LVMH], ["3 612,30 EUR 1 836,90 EUR"], ["12 ; " * 600]]
    (line,) = read_broker_lines(rows, _CURRENCIES, _TODAY).lines
    assert (line.quantity, line.price) == (3, 612.3)


@pytest.mark.parametrize("number", ["-1", "-9999", "1", "9999"])
def test_a_text_that_does_not_exist_is_an_empty_cell(tmp_path: Path, number: str) -> None:
    rows = f'<row><c t="s"><v>0</v></c><c t="s"><v>{number}</v></c></row>'
    path = _workbook(tmp_path / "releve.xlsx", rows, ("ISIN",))
    assert read_table_file(path) == [["ISIN", ""]]


def test_a_cell_placed_absurdly_far_does_not_create_all_the_others(tmp_path: Path) -> None:
    rows = '<row><c r="A1"><v>1</v></c><c r="ZZZ1"><v>2</v></c></row>' * 3
    assert read_table_file(_workbook(tmp_path / "loin.xlsx", rows)) == [[1.0]] * 3


def test_a_file_too_long_to_be_read_in_full_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ses dernières lignes contiennent peut-être une vente : les oublier fausserait tout."""
    monkeypatch.setattr(table_file, "_MOST_ROWS", 5)
    monkeypatch.setattr(pdf_answers, "_MOST_STATEMENT_PAGES", 0)
    row = '<row><c r="A1"><v>1</v></c></row>'
    assert len(read_table_file(_workbook(tmp_path / "juste.xlsx", row * 5))) == 5
    (tmp_path / "juste.csv").write_text("a;b\n" * 5)
    assert len(read_table_file(tmp_path / "juste.csv")) == 5
    (tmp_path / "long.csv").write_text("a;b\n" * 6)
    page = write_pdf(
        tmp_path / "long.pdf", sentence("Releve de portefeuille au 24/12/2026, page de trop", 700)
    )
    for path in (_workbook(tmp_path / "long.xlsx", row * 6), tmp_path / "long.csv", page):
        with pytest.raises(TableFileError) as caught:
            read_table_file(path)
        assert caught.value.problem is FileProblem.TOO_LONG


# ─── Ce qui ne se lit pas ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("releve.xls", b"\xd0\xcf\x11\xe0", FileProblem.UNSUPPORTED),
        # Un classeur récent protégé par un mot de passe est rangé dans un ancien.
        ("releve.xlsx", b"\xd0\xcf\x11\xe0", FileProblem.PROTECTED),
        ("programme.exe", b"MZ", FileProblem.UNSUPPORTED),
        ("releve.xlsx", b"pas un classeur", FileProblem.UNREADABLE),
        ("releve.pdf", b"pas un pdf", FileProblem.UNREADABLE),
        # Une page web, sous le nom d'un vieux classeur : un tableur la réenregistre.
        ("page.xls", b"\r\n <html><td>24/12/2026</td></html>", FileProblem.UNSUPPORTED),
        ("page.xls", "\ufeff<?xml version='1.0'?>".encode(), FileProblem.UNSUPPORTED),
        ("page.xls", "\ufeff<table>".encode("utf-16-le"), FileProblem.UNSUPPORTED),
    ],
)
def test_other_files_say_why(
    tmp_path: Path, name: str, content: bytes, expected: FileProblem
) -> None:
    (tmp_path / name).write_bytes(content)
    with pytest.raises(TableFileError) as caught:
        read_table_file(tmp_path / name)
    assert caught.value.problem is expected
    # Ni le nom ni le contenu du fichier ne doivent finir dans un journal.
    assert str(caught.value) == expected.value


def test_the_name_of_an_old_workbook_hides_other_files(tmp_path: Path) -> None:
    """Des banques nomment « .xls » un simple texte, ou un classeur récent."""
    (tmp_path / "texte.xls").write_text("Date\tMontant\n24/12/2026\t-4,10\n")
    assert read_table_file(tmp_path / "texte.xls")[1] == ["24/12/2026", "-4,10"]
    path = _workbook(tmp_path / "recent.xls", '<row><c r="A1"><v>1</v></c></row>')
    assert read_table_file(path) == [[1.0]]


@pytest.mark.parametrize(
    ("usual", "encoding", "text"),
    [
        ("cp1250", "cp1250", "Částka;Příjemce"),
        ("cp1251", "cp1251", "Сумма;Описание"),
        ("cp1252", "cp1252", "Libellé;Débit"),
        # Un Mac ou Linux ne dit rien du pays.
        ("utf-8", "cp1252", "Libellé;Débit"),
        ("US-ASCII", "cp1252", "Libellé;Débit"),
        ("ANSI_X3.4-1968", "cp1252", "Libellé;Débit"),
    ],
)
def test_the_accents_of_a_bank_are_those_of_the_country(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, usual: str, encoding: str, text: str
) -> None:
    monkeypatch.setattr(table_file.locale, "getencoding", lambda: usual)
    (tmp_path / "releve.csv").write_bytes(f"{text}\n1;2\n".encode(encoding))
    assert open_table(tmp_path / "releve.csv", _TODAY).rows[0] == text.split(";")


@pytest.mark.parametrize("usual", ["cp1250", "cp1253", "cp932"])
def test_a_broker_is_often_from_another_country(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, usual: str
) -> None:
    monkeypatch.setattr(table_file.locale, "getencoding", lambda: usual)
    (tmp_path / "releve.csv").write_bytes("Libellé;Quantité\n1;2\n".encode("cp1252"))
    assert read_table_file(tmp_path / "releve.csv")[0] == ["Libellé", "Quantité"]


def test_a_missing_or_huge_file_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(TableFileError) as missing:
        read_table_file(tmp_path / "absent.csv")
    monkeypatch.setattr(table_file, "_LARGEST_FILE", 10)
    (tmp_path / "gros.csv").write_text("a;b;c;d;e;f")
    with pytest.raises(TableFileError) as huge:
        read_table_file(tmp_path / "gros.csv")
    assert (missing.value.problem, huge.value.problem) == (
        FileProblem.UNREADABLE,
        FileProblem.TOO_BIG,
    )


def test_a_file_without_a_code_gives_nothing(tmp_path: Path) -> None:
    assert _read(tmp_path, "autre.csv", "Nom;Montant\nLoyer;700\n") == Statement(())


# ─── Nombres, dates et devises ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("decimal", "text", "expected"),
    [
        (",", "1 234,50 €", 1_234.5),
        (",", "1.234,50", 1_234.5),
        (",", "1,234", 1.234),
        (".", "1,234", 1_234),
        (".", "1,234.50", 1_234.5),
        (".", "1'234", 1_234),
        (".", "-12", -12),
        (".", "(12)", -12),
        (",", "−3,5", -3.5),
        (",", "néant", None),
    ],
)
def test_the_same_text_is_two_numbers_in_two_countries(
    decimal: str, text: str, expected: float | None
) -> None:
    assert Habits(decimal).number(text) == expected


def test_very_small_and_very_large_numbers_of_a_spreadsheet() -> None:
    french, american = Habits(","), Habits(".")
    assert french.number("1,5E-05") == american.number("1.5e-05") == pytest.approx(1.5e-05)
    assert american.number("1e400") is None
    assert american.number("12 EUR") == 12


def test_the_whole_file_tells_how_numbers_are_written() -> None:
    assert find_habits(["1,234", "12,5", "0,75"]).decimal == ","
    assert find_habits(["1,234", "12.5"]).decimal == "."
    assert find_habits(["1,234"]).decimal == "."
    assert find_habits(["25/01/2026"]).month_first is False
    assert find_habits(["01/25/2026", "03/04/2026"]).month_first is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-02-01 08:00:02", date(2026, 2, 1)),
        ("20260201", date(2026, 2, 1)),
        ("01/02/2026", date(2026, 2, 1)),
        ("1.2.26", date(2026, 2, 1)),
        ("1 février 2026", date(2026, 2, 1)),
        ("3. Juli 2026", date(2026, 7, 3)),
        ("Feb 1, 2026", date(2026, 2, 1)),
        ("31/02/2026", None),
        ("demain", None),
    ],
)
def test_dates_are_read_in_three_languages(text: str, expected: date | None) -> None:
    assert Habits().day(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12,50 €", ("EUR", 1)),
        ("USD", ("USD", 1)),
        ("GBX", ("GBP", 0.01)),
        ("GBp", ("GBP", 0.01)),
        ("XYZ", None),
        ("European", None),
    ],
)
def test_a_currency_is_recognised_only_when_written(
    text: str, expected: tuple[str, float] | None
) -> None:
    assert find_currency(text, _CURRENCIES) == expected
