"""Relevés de courtiers : les formats connus, les nombres ambigus, et les fichiers piégés.

Les fichiers sont inventés, à la forme de ceux qu'exportent de vrais courtiers.
"""

from __future__ import annotations

import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from modules.portfolio.adapters import broker_files
from modules.portfolio.adapters.broker_files import read_broker_file
from modules.portfolio.entities.broker_statement import (
    BrokerFileError,
    FileProblem,
    FoundLine,
    Statement,
)
from modules.portfolio.use_cases.read_broker_lines import read_broker_lines
from modules.portfolio.use_cases.read_cells import Habits, find_currency, find_habits
from tests._pdf_files import sentence, write_pdf

_TODAY = date(2026, 12, 26)
_CURRENCIES = ("EUR", "USD", "GBP", "CHF")
_WORLD, _TOTAL, _APPLE = "LU1681043599", "FR0000120271", "US0378331005"
_LVMH, _VODAFONE, _SAP = "FR0000121014", "GB00BH4HKS39", "DE0007164600"


def _read(folder: Path, name: str, text: str, encoding: str = "utf-8") -> Statement:
    path = folder / name
    path.write_bytes(text.encode(encoding))
    return read_broker_lines(read_broker_file(path), _CURRENCIES, _TODAY)


# ─── Ce qui est détenu ────────────────────────────────────────────────────────


def test_a_french_list_of_holdings_in_an_old_encoding(tmp_path: Path) -> None:
    text = (
        '"name";"isin";"quantity";"buyingPrice";"lastPrice";"amount";"variation"\n'
        f'"AMUNDI MSCI WORLD é";"{_WORLD}";"12,0000";"431,2500";"520,1";"6241,2";"20,6"\n'
        f'"TOTALENERGIES";"{_TOTAL}";"1 030";"50,25";"55,1";"56753";"0"\n'
    )
    lines = _read(tmp_path, "positions.csv", text, "cp1252").lines
    assert lines == (
        FoundLine(_WORLD, "AMUNDI MSCI WORLD é", 12, 431.25, None, None, True),
        FoundLine(_TOTAL, "TOTALENERGIES", 1_030, 50.25, None, None, True),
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
    assert not line.is_sure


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
    assert statement.lines == (
        FoundLine(_APPLE, "APPLE INC", 6, 180.5, "USD", date(2026, 2, 25), True),
    )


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
    lvmh, apple = read_broker_lines(read_broker_file(path), _CURRENCIES, _TODAY).lines
    # « 3 612,30 » se lit aussi 3 612,30 : seul 3 x 612,30 = 1 836,90 est écrit plus loin.
    assert (lvmh.quantity, lvmh.price, lvmh.currency) == (3, 612.3, "EUR")
    assert (apple.quantity, apple.price) == (None, None)
    # Rien d'un PDF n'est coché d'avance.
    assert not lvmh.is_sure and not apple.is_sure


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


def test_a_spreadsheet_keeps_its_numbers_dates_and_empty_cells(tmp_path: Path) -> None:
    rows = (
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c>'
        '<c r="D1" t="inlineStr"><is><t>Prix de revient</t></is></c>'
        '<c r="E1" t="s"><v>2</v></c></row>'
        f'<row r="2"><c r="A2" t="inlineStr"><is><t>{_LVMH}</t></is></c><c r="C2"><v>3</v></c>'
        '<c r="D2" s="2"><v>612.3</v></c><c r="E2" s="1"><v>46016.4</v></c></row>'
    )
    path = _workbook(tmp_path / "releve.xlsx", rows, ("ISIN", "Quantité", "Date d&apos;achat"))
    assert read_broker_file(path)[1] == [_LVMH, "", 3.0, 612.3, date(2025, 12, 25)]
    (line,) = read_broker_lines(read_broker_file(path), _CURRENCIES, _TODAY).lines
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
    with pytest.raises(BrokerFileError) as caught:
        read_broker_file(path)
    assert caught.value.problem is FileProblem.UNREADABLE


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-7", "cp037"])
def test_an_encoding_that_could_hide_definitions_is_refused(tmp_path: Path, encoding: str) -> None:
    """Le contrôle cherche des lettres : dans un autre encodage, il ne les verrait pas."""
    head = '<!DOCTYPE styleSheet [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
    styles = f'<?xml version="1.0" encoding="{encoding}"?>{head}{_STYLES}'.encode(encoding)
    path = _workbook(tmp_path / "piege.xlsx", "", styles=styles)
    with pytest.raises(BrokerFileError) as caught:
        read_broker_file(path)
    assert caught.value.problem is FileProblem.UNREADABLE


def test_a_sheet_that_would_fill_the_memory_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(broker_files, "_LARGEST_SHEET", 1_000)
    path = _workbook(tmp_path / "bombe.xlsx", "<row/>" * 1_000)
    with pytest.raises(BrokerFileError) as caught:
        read_broker_file(path)
    assert caught.value.problem is FileProblem.TOO_BIG


def test_a_cell_placed_absurdly_far_does_not_create_all_the_others(tmp_path: Path) -> None:
    rows = '<row><c r="A1"><v>1</v></c><c r="ZZZ1"><v>2</v></c></row>' * 3
    assert read_broker_file(_workbook(tmp_path / "loin.xlsx", rows)) == [[1.0]] * 3


def test_only_the_first_rows_of_an_endless_file_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(broker_files, "_MOST_ROWS", 5)
    rows = '<row><c r="A1"><v>1</v></c></row>' * 20
    assert len(read_broker_file(_workbook(tmp_path / "long.xlsx", rows))) == 5
    (tmp_path / "long.csv").write_text("a;b\n" * 20)
    assert len(read_broker_file(tmp_path / "long.csv")) == 5


# ─── Ce qui ne se lit pas ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("releve.xls", b"\xd0\xcf\x11\xe0", FileProblem.UNSUPPORTED),
        ("programme.exe", b"MZ", FileProblem.UNSUPPORTED),
        ("releve.xlsx", b"pas un classeur", FileProblem.UNREADABLE),
        ("releve.pdf", b"pas un pdf", FileProblem.UNREADABLE),
    ],
)
def test_other_files_say_why(
    tmp_path: Path, name: str, content: bytes, expected: FileProblem
) -> None:
    (tmp_path / name).write_bytes(content)
    with pytest.raises(BrokerFileError) as caught:
        read_broker_file(tmp_path / name)
    assert caught.value.problem is expected
    # Ni le nom ni le contenu du fichier ne doivent finir dans un journal.
    assert str(caught.value) == expected.value


def test_a_missing_or_huge_file_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(BrokerFileError) as missing:
        read_broker_file(tmp_path / "absent.csv")
    monkeypatch.setattr(broker_files, "_LARGEST_FILE", 10)
    (tmp_path / "gros.csv").write_text("a;b;c;d;e;f")
    with pytest.raises(BrokerFileError) as huge:
        read_broker_file(tmp_path / "gros.csv")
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
