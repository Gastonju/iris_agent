"""Tests des réserves de pétrole : lire deux colonnes d'un classeur, et rien d'autre.

Les classeurs sont inventés, à la forme de celui que publie l'agence américaine de l'énergie.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from modules.portfolio.entities.economy import EconomyBook, Storage
from scripts.market_data import oil_storage
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE

_TODAY = date(2026, 12, 26)
_LAST = date(2026, 12, 18)
_WEEK = timedelta(weeks=1)
_COMPANIES, _STATE, _OTHER = "WCESTUS1", "WCSSTUS1", "WCRSTUS1"
# Dans chaque année d'avant, le vendredi le plus proche du 18 décembre.
_BEFORE = (
    date(2025, 12, 19),
    date(2024, 12, 20),
    date(2023, 12, 15),
    date(2022, 12, 16),
    date(2021, 12, 17),
)
# Écrit partout ailleurs : lu par erreur, il fausserait la moyenne.
_ELSEWHERE = 999

_Value = float | str | date | None
_Columns = Mapping[str, Mapping[date, _Value]]

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_LINK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"


def _cell(column: str, row: int, value: _Value) -> str:
    place = f'r="{column}{row}"'
    if value is None:
        return ""
    if isinstance(value, date):
        return f'<c {place} s="1"><v>{(value - date(1899, 12, 30)).days}</v></c>'
    if isinstance(value, str):
        return f'<c {place} t="inlineStr"><is><t>{value}</t></is></c>'
    return f"<c {place}><v>{value}</v></c>"


def _sheet(rows: Iterable[Sequence[_Value]]) -> str:
    written = "".join(
        f"<row>{''.join(_cell(c, n, v) for c, v in zip('ABCDEFG', row, strict=False))}</row>"
        for n, row in enumerate(rows, start=1)
    )
    return f'<worksheet xmlns="{_MAIN}"><sheetData>{written}</sheetData></worksheet>'


def _workbook(
    rows: Iterable[Sequence[_Value]], name: str = "Data 1", part: str = "sheet2"
) -> bytes:
    """Un classeur de deux feuilles. La première, dans l'ordre des fichiers, n'est pas la bonne."""
    parts = {"Contents": "sheet1", name: part}
    sheets = "".join(f'<sheet name="{n}" r:id="{p}"/>' for n, p in parts.items())
    links = "".join(f'<Relationship Id="{p}" Target="worksheets/{p}.xml"/>' for p in parts.values())
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as book:
        book.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{_MAIN}" xmlns:r="{_LINK}"><sheets>{sheets}</sheets></workbook>',
        )
        book.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{_PACKAGE}">{links}</Relationships>',
        )
        book.writestr(
            "xl/styles.xml",
            f'<styleSheet xmlns="{_MAIN}"><numFmts><numFmt numFmtId="164" '
            'formatCode="mmm dd, yyyy"/></numFmts><cellXfs><xf numFmtId="0"/>'
            '<xf numFmtId="164"/></cellXfs></styleSheet>',
        )
        book.writestr("xl/worksheets/sheet1.xml", _sheet([["Sourcekey", _COMPANIES], ["Date"]]))
        book.writestr(f"xl/worksheets/{part}.xml", _sheet(rows))
    return file.getvalue()


def _columns(
    companies: Mapping[date, _Value] | None = None, state: Mapping[date, _Value] | None = None
) -> dict[str, dict[date, _Value]]:
    """Sept ans de relevés : +5 % pour les sociétés, −40 % pour l'État, plus les changements."""
    weeks = [_LAST - back * _WEEK for back in range(7 * 52)]
    known = dict.fromkeys(sorted(weeks), _ELSEWHERE)
    usual = dict(zip(_BEFORE, (410, 390, 400, 380, 420), strict=True))
    return {
        _COMPANIES: {**known, **usual, _LAST: 420, **(companies or {})},
        _STATE: {**known, **usual, _LAST: 240, **(state or {})},
    }


def _rows(columns: _Columns) -> list[list[_Value]]:
    days = sorted({day for column in columns.values() for day in column})
    return [
        ["Back to Contents", "Data 1: Stocks"],
        ["Sourcekey", *columns],
        ["Date", *(f"Weekly U.S. Stocks {code}  (thousand barrels)" for code in columns)],
        *([day, *(column.get(day) for column in columns.values())] for day in days),
    ]


@pytest.fixture
def report() -> SourceReport:
    return SourceReport()


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch, report: SourceReport) -> Callable[..., EconomyBook]:
    """Lit un classeur comme s'il venait du site de l'agence."""

    def _read(content: bytes, today: date = _TODAY) -> EconomyBook:
        def download(url: str, host: str, max_bytes: int, **options: Any) -> io.BytesIO:
            assert url == "https://ir.eia.gov/wpsr/psw01.2.xlsx" and host == "ir.eia.gov"
            assert options == {"redirects_to_itself": True} and max_bytes < 10_000_000
            return io.BytesIO(content)

        monkeypatch.setattr(oil_storage, "download", download)
        return oil_storage.read_oil_storage(today, report)

    return _read


Read = Callable[..., EconomyBook]


def test_the_last_week_against_the_same_day_of_five_years(read: Read, report: SourceReport) -> None:
    found = read(_workbook(_rows(_columns())))
    assert found == EconomyBook(oil=Storage(_LAST, 0.05), oil_emergency=Storage(_LAST, -0.4))
    assert report.coverage == {"last_day": "2026-12-18"}


def test_columns_and_sheets_can_move(read: Read) -> None:
    """Une colonne de plus, l'ordre inversé, et la feuille rangée dans un autre fichier."""
    known = _columns()
    moved = {_STATE: known[_STATE], _OTHER: {_LAST: 7}, _COMPANIES: known[_COMPANIES]}
    found = read(_workbook(_rows(moved), part="sheet7"))
    assert found == EconomyBook(oil=Storage(_LAST, 0.05), oil_emergency=Storage(_LAST, -0.4))


def test_an_empty_cell_leaves_the_week_before(read: Read) -> None:
    """Chaque réserve garde la date de son propre relevé."""
    found = read(_workbook(_rows(_columns(companies={_LAST: None}))))
    assert found.oil == Storage(_LAST - _WEEK, 0.0)
    assert found.oil_emergency == Storage(_LAST, -0.4)


@pytest.mark.parametrize(("days", "is_read"), [(20, True), (21, False)])
def test_a_workbook_that_no_longer_changes_is_refused(read: Read, days: int, is_read: bool) -> None:
    """Vingt jours après, même en sautant une semaine, l'agence aurait dû publier la suite."""
    content, today = _workbook(_rows(_columns())), _LAST + timedelta(days=days)
    if is_read:
        assert read(content, today).oil == Storage(_LAST, 0.05)
        return
    with pytest.raises(ValueError, match="WCESTUS1 : relevé daté du 2026-12-18"):
        read(content, today)


def test_the_twenty_ninth_of_february(read: Read) -> None:
    """Il n'existe pas les autres années : c'est le relevé le plus proche du 28 qui compte."""
    last = date(2028, 2, 29)
    before = (
        date(2027, 3, 2),
        date(2026, 3, 3),
        date(2025, 2, 25),
        date(2024, 2, 27),
        date(2023, 2, 28),
    )
    weeks: dict[date, _Value] = {last - back * _WEEK: _ELSEWHERE for back in range(7 * 52)}
    column = weeks | dict.fromkeys(before, 200) | {last: 210}
    found = read(_workbook(_rows({_COMPANIES: column, _STATE: column})), date(2028, 3, 4))
    assert found.oil == found.oil_emergency == Storage(last, 0.05)


@pytest.mark.parametrize(("days", "is_close"), [(4, True), (-4, True), (5, False), (-5, False)])
def test_a_week_too_far_from_the_same_day_does_not_count(
    read: Read, days: int, is_close: bool
) -> None:
    around = {date(2023, 12, 15) + n * _WEEK: None for n in (-1, 0, 1)}
    moved = {**around, date(2023, 12, 18) + timedelta(days): 400}
    content = _workbook(_rows(_columns(companies=moved)))
    if is_close:
        assert read(content).oil == Storage(_LAST, 0.05)
        return
    with pytest.raises(ValueError, match="aucun relevé de WCESTUS1 vers le 2023-12-18"):
        read(content)


@pytest.mark.parametrize(
    ("companies", "said"),
    [
        ({_LAST: 0}, "impossible pour WCESTUS1 le 2026-12-18"),
        ({_LAST: -420}, "impossible"),
        ({_LAST: "420"}, "impossible"),
        ({_LAST: "nan"}, "impossible"),
        ({_LAST: float("nan")}, "impossible"),
        ({_LAST: float("inf")}, "impossible"),
        ({_LAST: _LAST}, "impossible"),
        ({_BEFORE[2]: 0}, "impossible pour WCESTUS1 le 2023-12-15"),
        ({_BEFORE[4]: "W"}, "impossible pour WCESTUS1 le 2021-12-17"),
        # Des barils au lieu de milliers de barils, puis des millions, puis un chiffre oublié.
        ({_LAST: 420_000}, "impossible"),
        ({_LAST: 0.42}, "impossible"),
        ({_LAST: 42}, "impossible"),
        ({_TODAY + _WEEK: 420}, "daté du 2027-01-02"),
    ],
)
def test_impossible_amounts_are_refused(
    read: Read, companies: dict[date, _Value], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        read(_workbook(_rows(_columns(companies=companies))))


def test_the_gap_is_only_rounded_on_the_screen(read: Read) -> None:
    """−40,5457 % s'affiche 40,5 : arrondi deux fois, il deviendrait 40,6."""
    found = read(_workbook(_rows(_columns(state={_LAST: 237.8172}))))
    assert found.oil_emergency == Storage(_LAST, -0.405457)


def test_the_reserve_of_the_state_is_checked_too(read: Read) -> None:
    with pytest.raises(ValueError, match="impossible pour WCSSTUS1"):
        read(_workbook(_rows(_columns(state={_LAST: -1}))))


def _without_a_date() -> list[list[_Value]]:
    rows = _rows(_columns())
    return [*rows[:-1], [None, *rows[-1][1:]]]


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (b"", "illisible"),
        (b"<html>Maintenance</html>", "illisible"),
        (_workbook([]), "colonne WCESTUS1 absente"),
        (_workbook(_rows(_columns()), name="Data 9"), "illisible"),
        (_workbook(_rows({_COMPANIES: _columns()[_COMPANIES]})), "colonne WCSSTUS1 absente"),
        (_workbook(_rows(_columns())[2:]), "colonne WCESTUS1 absente"),
        (_workbook(_rows(_columns())[:3]), "aucun relevé"),
        (_workbook(_rows(_columns())[:2]), "aucun relevé"),
        (_workbook(_without_a_date()), "sans date"),
    ],
    ids=[
        "vide",
        "page web",
        "feuille vide",
        "feuille absente",
        "colonne absente",
        "codes absents",
        "sans relevé",
        "sans titres",
        "date absente",
    ],
)
def test_strange_files_are_refused(read: Read, content: bytes, said: str) -> None:
    with pytest.raises(ValueError, match=said):
        read(content)


def test_a_damaged_archive_is_refused(read: Read) -> None:
    whole = _workbook(_rows(_columns()))
    middle = len(whole) // 2
    for damaged in (whole[:middle], whole[:middle] + b"\0" * 40 + whole[middle + 40 :]):
        with pytest.raises(ValueError, match="illisible"):
            read(damaged)


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_compression_that_excel_never_uses_is_refused(read: Read, compression: int) -> None:
    """Rien ne borne ce qu'elles déplient d'un coup."""
    file = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(_workbook(_rows(_columns())))) as known,
        zipfile.ZipFile(file, "w", compression) as other,
    ):
        for name in known.namelist():
            other.writestr(name, known.read(name))
    with pytest.raises(ValueError, match="illisible"):
        read(file.getvalue())


@pytest.mark.parametrize("error", DAMAGED_ARCHIVE)
def test_no_damage_can_stop_the_whole_night(
    monkeypatch: pytest.MonkeyPatch, read: Read, error: type[Exception]
) -> None:
    def fail(*_: object) -> None:
        raise error("abîmé")

    monkeypatch.setattr(oil_storage, "read_workbook", fail)
    with pytest.raises(ValueError, match="illisible"):
        read(b"")


def test_a_workbook_far_too_big_is_refused(monkeypatch: pytest.MonkeyPatch, read: Read) -> None:
    content = _workbook(_rows(_columns()))
    assert read(content)
    limits = oil_storage._LIMITS
    for smaller in (replace(limits, opened_bytes=1_000), replace(limits, rows=10)):
        monkeypatch.setattr(oil_storage, "_LIMITS", smaller)
        with pytest.raises(ValueError, match="illisible"):
            read(content)
