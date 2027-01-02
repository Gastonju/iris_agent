"""Fichiers de tableaux, tels que les banques et les courtiers les écrivent, et ceux qui piègent.

Tous sont inventés. Ce que chaque module en fait est essayé ailleurs.
"""

from __future__ import annotations

import tracemalloc
import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from shared import table_file, workbook
from shared.clean_text import one_line
from shared.table_cells import Habits, simple_text
from shared.table_file import open_table, read_table_file
from shared.table_problem import FileProblem, TableFileError

_TODAY = date(2026, 12, 29)
_MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_LINKS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
_LINK = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_DATE_STYLES = '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs>'


def _csv(folder: Path, text: str) -> list[list[object]]:
    path = folder / "releve.csv"
    path.write_bytes(text.encode())
    return [list(row) for row in read_table_file(path)]


def _row(*texts: str) -> str:
    cells = (f'<c t="inlineStr"><is><t>{text}</t></is></c>' for text in texts)
    return f"<row>{''.join(cells)}</row>"


def _workbook(
    path: Path,
    sheets: Sequence[tuple[str, str]],
    *,
    head: str = "",
    styles: str = _DATE_STYLES,
    texts: str = "",
    states: Sequence[str] = (),
    target: str = "worksheets/{}.xml",
    compression: int = zipfile.ZIP_DEFLATED,
) -> Path:
    """Un classeur comme Excel l'écrit : ses onglets, dans l'ordre, et la feuille de chacun.

    Les feuilles sont rangées à l'envers : leur numéro ne dit rien de leur place.
    """
    states = states or ["visible"] * len(sheets)
    files = [f"sheet{len(sheets) - at}" for at in range(len(sheets))]
    tabs = "".join(
        f'<sheet name="{name}" sheetId="{at + 1}" state="{states[at]}" r:id="rId{at}"/>'
        for at, (name, _) in enumerate(sheets)
    )
    links = "".join(
        f'<Relationship Id="rId{at}" Target="{target.format(file)}"/>'
        for at, file in enumerate(files)
    )
    with zipfile.ZipFile(path, "w", compression) as book:
        body = f"<workbook {_MAIN} {_LINK}>{head}<sheets>{tabs}</sheets></workbook>"
        book.writestr("xl/workbook.xml", body)
        book.writestr(
            "xl/_rels/workbook.xml.rels", f"<Relationships {_LINKS}>{links}</Relationships>"
        )
        book.writestr("xl/styles.xml", f"<styleSheet {_MAIN}>{styles}</styleSheet>")
        book.writestr("xl/sharedStrings.xml", f"<sst {_MAIN}>{texts}</sst>")
        for file, (_, rows) in zip(files, sheets, strict=True):
            sheet = f"<worksheet {_MAIN}><sheetData>{rows}</sheetData></worksheet>"
            book.writestr(f"xl/worksheets/{file}.xml", sheet)
    return path


def _problem(path: Path) -> FileProblem:
    with pytest.raises(TableFileError) as caught:
        read_table_file(path)
    return caught.value.problem


# ─── Un texte séparé par des virgules, des points-virgules… ───────────────────


def test_commas_inside_the_labels_do_not_hide_the_separator(tmp_path: Path) -> None:
    lines = [f"0{day}/12/2026;ACHAT CB, LILLE, FR, CARTE 1234, SANS CONTACT;-4,10" for day in "357"]
    rows = _csv(tmp_path, "\n".join(["Date;Libellé;Montant", *lines]))
    assert [len(row) for row in rows] == [3, 3, 3, 3]
    assert rows[1] == ["03/12/2026", "ACHAT CB, LILLE, FR, CARTE 1234, SANS CONTACT", "-4,10"]


def test_a_quote_that_is_never_closed_does_not_swallow_the_lines_below(tmp_path: Path) -> None:
    rows = _csv(
        tmp_path,
        'Date;Libellé;Montant\n24/12/2026;"LE GRAND CAFE DE LA GARE DU NOR;-4,10\n'
        '14/12/2026;LOYER;-650,00\n12/12/2026;"LE PETIT ZINC DU PORT;"-12,50"\n',
    )
    assert rows[1:] == [
        ["24/12/2026", "LE GRAND CAFE DE LA GARE DU NOR", "-4,10"],
        ["14/12/2026", "LOYER", "-650,00"],
        ["12/12/2026", "LE PETIT ZINC DU PORT", "-12,50"],
    ]


def test_a_lost_quote_in_a_long_file_is_read_too(tmp_path: Path) -> None:
    """Le lecteur de Python refuse une cellule de plus de 131 072 signes."""
    lines = ["24/12/2026;BOULANGERIE DU PORT;-4,10"] * 5_000
    rows = _csv(tmp_path, "\n".join(['25/12/2026;"CAFE DE LA GARE;-1,50', *lines]))
    assert len(rows) == 5_001
    assert rows[0] == ["25/12/2026", "CAFE DE LA GARE", "-1,50"]


def test_a_closed_quote_may_hold_lines_and_separators(tmp_path: Path) -> None:
    rows = _csv(
        tmp_path,
        'Date;Libellé;Montant\n24/12/2026;"VIREMENT; REF 12\nMOTIF; LOYER";-650,00\n'
        '14/12/2026;"CAFE ""LE ZINC""";-4,10\n',
    )
    assert rows[1:] == [
        ["24/12/2026", "VIREMENT; REF 12\nMOTIF; LOYER", "-650,00"],
        ["14/12/2026", 'CAFE "LE ZINC"', "-4,10"],
    ]


def test_a_page_break_separates_two_lines(tmp_path: Path) -> None:
    rows = _csv(tmp_path, "Date;Montant\f03/12/2026;-4,10\f\n04/12/2026;-5,20\n")
    assert [row for row in rows if row] == [
        ["Date", "Montant"],
        ["03/12/2026", "-4,10"],
        ["04/12/2026", "-5,20"],
    ]


def test_a_text_without_end_to_the_right_is_cut(tmp_path: Path) -> None:
    (row, *_) = _csv(tmp_path, ";".join(["x"] * 5_000) + "\n")
    assert len(row) == workbook.MOST_COLUMNS


def test_a_text_made_of_millions_of_cells_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(table_file, "_MOST_CELLS", 10)
    (tmp_path / "juste.csv").write_text(";" * 10)
    (tmp_path / "trop.csv").write_text(";" * 11)
    assert read_table_file(tmp_path / "juste.csv")
    assert _problem(tmp_path / "trop.csv") is FileProblem.TOO_LONG


# ─── Un classeur Excel ────────────────────────────────────────────────────────


@pytest.mark.parametrize("target", ["worksheets/{}.xml", "/xl/worksheets/{}.xml"])
def test_sheets_come_in_the_order_the_person_sees(tmp_path: Path, target: str) -> None:
    sheets = [(f"Mois {number}", _row(str(number))) for number in range(1, 13)]
    path = _workbook(tmp_path / "annee.xlsx", sheets, target=target)
    assert read_table_file(path) == [[str(number)] for number in range(1, 13)]


def test_a_bank_statement_keeps_the_names_of_its_sheets(tmp_path: Path) -> None:
    sheets = [("Compte courant", _row("a")), ("Livret A", _row("b"))]
    path = _workbook(tmp_path / "comptes.xlsx", sheets)
    assert open_table(path, _TODAY).rows == [["Compte courant"], ["a"], ["Livret A"], ["b"]]
    # Un courtier ne s'en sert pas.
    assert read_table_file(path) == [["a"], ["b"]]


def test_a_hidden_sheet_is_not_read(tmp_path: Path) -> None:
    sheets = [("Relevé", _row("vu")), ("Calculs", _row("caché")), ("Données", _row("très caché"))]
    states = ["visible", "hidden", "veryHidden"]
    assert read_table_file(_workbook(tmp_path / "r.xlsx", sheets, states=states)) == [["vu"]]


@pytest.mark.parametrize(
    ("head", "day"),
    [
        ("<workbookPr/>", date(2022, 12, 2)),
        ('<workbookPr date1904="0"/>', date(2022, 12, 2)),
        # Excel pour Mac a longtemps compté les jours depuis 1904.
        ('<workbookPr date1904="1"/>', date(2026, 12, 3)),
        ('<workbookPr date1904="true"/>', date(2026, 12, 3)),
    ],
)
def test_days_are_counted_from_the_right_year(tmp_path: Path, head: str, day: date) -> None:
    rows = '<row><c s="1"><v>44897</v></c></row>'
    assert read_table_file(_workbook(tmp_path / "r.xlsx", [("A", rows)], head=head)) == [[day]]


def test_the_pronunciation_of_a_japanese_text_is_not_part_of_it(tmp_path: Path) -> None:
    texts = "<si><t>家賃</t><rPh><t>ヤチン</t></rPh></si><si><r><t>LO</t></r><r><t>YER</t></r></si>"
    rows = '<row><c t="s"><v>0</v></c><c t="s"><v>1</v></c><c t="s"><v>-9</v></c></row>'
    path = _workbook(tmp_path / "r.xlsx", [("A", rows)], texts=texts)
    assert read_table_file(path) == [["家賃", "LOYER", ""]]


def test_a_workbook_that_lies_about_its_size_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _workbook(tmp_path / "piege.xlsx", [("A", " " * 20_000_000)])
    with zipfile.ZipFile(path) as book:
        entry = book.getinfo("xl/worksheets/sheet1.xml")
        real, announced = entry.file_size.to_bytes(4, "little"), (100).to_bytes(4, "little")
    content = path.read_bytes()
    assert content.count(real) == 2
    path.write_bytes(content.replace(real, announced))
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 1_000_000)
    tracemalloc.start()
    try:
        assert _problem(path) in (FileProblem.TOO_BIG, FileProblem.UNREADABLE)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # Il annonce 100 octets : le déplier en entier en prendrait 20 millions.
    assert peak < 10_000_000


def test_all_the_sheets_together_have_a_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _workbook(tmp_path / "r.xlsx", [("A", "<row/>" * 300), ("B", "<row/>" * 300)])
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 6_000)
    assert len(read_table_file(path)) == 600
    monkeypatch.setattr(table_file, "_LARGEST_BOOK", 4_000)
    assert _problem(path) is FileProblem.TOO_BIG


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_only_what_excel_writes_is_unfolded(tmp_path: Path, compression: int) -> None:
    path = _workbook(tmp_path / "r.xlsx", [("A", _row("a"))], compression=compression)
    assert _problem(path) is FileProblem.UNREADABLE


def test_too_many_shared_texts_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _workbook(tmp_path / "r.xlsx", [("A", _row("a"))], texts="<si/>" * 11)
    assert read_table_file(path) == [["a"]]
    monkeypatch.setattr(table_file, "_MOST_CELLS", 10)
    assert _problem(path) is FileProblem.TOO_LONG


def test_a_huge_text_is_cut_once_for_all_the_cells_that_repeat_it(tmp_path: Path) -> None:
    rows = '<row><c t="s"><v>0</v></c><c t="s"><v>0</v></c></row>'
    texts = f"<si><t>{'x' * 50_000}</t></si>"
    ((first, second),) = read_table_file(_workbook(tmp_path / "r.xlsx", [("A", rows)], texts=texts))
    assert first is second and len(str(first)) == workbook._LONGEST_TEXT


def test_a_huge_text_made_by_a_formula_is_cut_too(tmp_path: Path) -> None:
    rows = f'<row><c t="str"><v>{"x" * 50_000}</v></c></row>'
    ((text,),) = read_table_file(_workbook(tmp_path / "r.xlsx", [("A", rows)]))
    assert len(str(text)) == workbook._LONGEST_TEXT


# ─── Les cellules ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("written", "day"),
    [
        ("03 Dec 14:30", None),
        ("3 déc. 14h30", None),
        ("24. Dez. 08.15 Uhr", None),
        ("24 Dec, 09:05:07", None),
        ("03 Dec 2026 14:30", date(2026, 12, 3)),
        ("03 Dec 26 09:05", date(2026, 12, 3)),
        ("Dec 3, 2026 9:05 PM", date(2026, 12, 3)),
    ],
)
def test_an_hour_is_not_a_year(written: str, day: date | None) -> None:
    assert Habits().day(written) == day


def test_the_months_of_finland() -> None:
    """« Marraskuu » est novembre, pas mars."""
    names = "tammi helmi maalis huhti touko kesä heinä elo syys loka marras joulu".split()
    days = [Habits().day(f"3. {name}kuuta 2026") for name in names]
    assert days == [date(2026, month, 3) for month in range(1, 13)]


@pytest.mark.parametrize(
    ("title", "simple"),
    [
        *(
            ("Wypłaty", "wyplaty"),
            ("BELØB", "belob"),
            ("Upphæð", "upphaed"),
            ("Þjónusta", "thjonusta"),
        ),
        *(("Açıklama", "aciklama"), ("İŞLEM TARİHİ", "islem tarihi"), ("Đuro", "duro")),
        *(("Schließdatum", "schliessdatum"), ("Vœux", "voeux"), ("N° de compte", "n de compte")),
    ],
)
def test_no_letter_of_a_latin_alphabet_is_lost(title: str, simple: str) -> None:
    assert simple_text(title) == simple


@pytest.mark.parametrize("minus", "-−–‐‑－﹣")
def test_every_minus_sign_counts(minus: str) -> None:
    amounts = [
        Habits(",").exact(text) for text in (f"{minus}4,10", f"4,10{minus}", f"{minus}€4,10")
    ]
    assert list(map(str, amounts)) == ["-4.10"] * 3


@pytest.mark.parametrize(
    "hidden", ["\u200b", "\u202e", "\u2067", "\u2069", "\u206e", "\u061c", "\U000e0041", "\ufeff"]
)
def test_an_invisible_character_does_not_stay_in_a_label(hidden: str) -> None:
    assert one_line(f"LO{hidden}YER", 20) == "LOYER"
