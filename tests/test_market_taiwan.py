"""Tests des ventes mensuelles de Taïwan, avec des sociétés et des montants inventés."""

from __future__ import annotations

import csv
import gzip
import io
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from scripts.market_data import __main__ as night_job
from scripts.market_data import sources, taiwan_sales
from scripts.market_data.datasets import TAIWAN_SALES, InvalidDataset, check_dataset
from scripts.market_data.publish import write_taiwan_sales
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.taiwan_sales import MonthlySales, read_sales
from scripts.market_data.web import DownloadError

_TODAY = date(2027, 1, 8)
_NOVEMBER, _DECEMBER = date(2026, 11, 1), date(2026, 12, 1)
_HEADER = "month,market,company,name,business,sales,sales_year_before"

_Row = Mapping[str, Any]


def _row(company: str = "1001", month: str = "11512", **changed: Any) -> dict[str, Any]:
    """Une ligne telle que les bourses l'écrivent, avec des colonnes qu'Iris ne garde pas."""
    return {
        "出表日期": "1160108",
        "資料年月": month,
        "公司代號": company,
        "公司名稱": "虛構電子",
        "產業別": "半導體業",
        "營業收入-當月營收": "1500",
        "營業收入-上月營收": "",
        "營業收入-去年當月營收": "1200",
        "備註": "-",
    } | changed


def _rows(count: int, first: int = 1001, month: str = "11512") -> list[dict[str, Any]]:
    return [_row(str(number), month) for number in range(first, first + count)]


def _table(rows: Sequence[_Row]) -> bytes:
    """La liste d'une bourse, avec la marque que le vrai fichier porte au début."""
    text = io.StringIO()
    table = csv.DictWriter(text, list(_row()), quoting=csv.QUOTE_ALL)
    table.writeheader()
    table.writerows(rows)
    return text.getvalue().encode("utf-8-sig")


_TWSE = (_row("1001"), _row("1002"))
_TPEX = (_row("5001"),)


def _exchanges(
    monkeypatch: pytest.MonkeyPatch,
    twse: Sequence[_Row] | bytes | Exception = _TWSE,
    tpex: Sequence[_Row] | bytes | Exception = _TPEX,
) -> None:
    """Remplace les deux bourses : des lignes, une réponse telle quelle, ou une panne."""
    # Les adresses des deux fiches officielles, en toutes lettres : la licence ne couvre qu'elles.
    answers = {
        "https://mopsfin.twse.com.tw/opendata/t187ap05_L.csv": twse,
        "https://mopsfin.twse.com.tw/opendata/t187ap05_O.csv": tpex,
    }

    def download(url: str, host: str, max_bytes: int) -> io.BytesIO:
        assert host == "mopsfin.twse.com.tw" and max_bytes > 0
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer if isinstance(answer, bytes) else _table(answer))

    monkeypatch.setattr(taiwan_sales, "download", download)


def _sales(company: str = "1001", month: date = _DECEMBER, sales: int = 1500) -> MonthlySales:
    return MonthlySales(month, "twse", company, "虛構電子", "半導體業", sales, 1200)


def _lines(path: Path) -> list[str]:
    return gzip.decompress(path.read_bytes()).decode().splitlines()


class TestReading:
    """Chaque bourse donne le dernier mois de ses sociétés."""

    def test_both_exchanges(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _exchanges(monkeypatch)
        report = SourceReport()
        first, second, third = read_sales(_TODAY, report)
        assert first == _sales()
        assert (second.company, third.company, third.market) == ("1002", "5001", "tpex")
        assert third.name == "虛構電子" and third.sales_year_before == 1200
        assert report.status is Status.SUCCESS
        assert report.coverage == {
            "twse_month": "2026-12",
            "twse_companies": 2,
            "twse_refused": 0,
            "tpex_month": "2026-12",
            "tpex_companies": 1,
            "tpex_refused": 0,
        }

    @pytest.mark.parametrize(
        ("written", "today", "month"),
        [
            ("11511", date(2027, 1, 25), _NOVEMBER),
            ("11512", date(2027, 1, 1), _DECEMBER),
            ("11601", date(2027, 2, 3), date(2027, 1, 1)),
        ],
        ids=["le mois d'avant reste en ligne", "premier de l'an", "année suivante"],
    )
    def test_the_calendar_of_taiwan(
        self, monkeypatch: pytest.MonkeyPatch, written: str, today: date, month: date
    ) -> None:
        _exchanges(monkeypatch, _rows(1_000, month=written), _rows(800, 5001, written))
        assert {sales.month for sales in read_sales(today, SourceReport())} == {month}

    @pytest.mark.parametrize(
        ("written", "today", "reason"),
        [
            ("11601", _TODAY, "pas encore fini"),
            ("11612", _TODAY, "pas encore fini"),
            ("11510", _TODAY, "trop vieux"),
            ("11511", date(2027, 1, 26), "trop vieux"),
        ],
        ids=["mois en cours", "futur", "trop vieux", "liste figée"],
    )
    def test_another_month_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, written: str, today: date, reason: str
    ) -> None:
        _exchanges(monkeypatch, _rows(1_000, month=written), _rows(800, 5001, written))
        report = SourceReport()
        with pytest.raises(ValueError, match="aucune vente"):
            read_sales(today, report)
        assert len(report.problems) == 2 and all(reason in told for told in report.problems)

    @pytest.mark.parametrize(
        "damaged",
        [
            _row(資料年月="11513"),
            _row(資料年月="202612"),
            _row(資料年月="１１５１２"),
            _row(公司代號=""),
            _row(公司代號="1001; x"),
            _row(公司代號="1" * 99),
            _row(公司名稱=" "),
            _row(公司名稱="電" * 41),
            _row(公司名稱="a\x00b"),
            _row(公司名稱="=HYPERLINK(1)"),
            _row(產業別="@SUM(1)"),
            _row(產業別=None),
            _row(**{"營業收入-當月營收": ""}),
            _row(**{"營業收入-當月營收": "nan"}),
            _row(**{"營業收入-當月營收": "1e9"}),
            _row(**{"營業收入-當月營收": "9" * 12}),
            _row(**{"營業收入-當月營收": "inf"}),
            _row(**{"營業收入-去年當月營收": "-"}),
            {"公司代號": "1001"},
        ],
    )
    def test_a_damaged_row_is_counted_and_the_others_are_kept(
        self, monkeypatch: pytest.MonkeyPatch, damaged: Any
    ) -> None:
        _exchanges(monkeypatch, [damaged, _row("1002")])
        report = SourceReport()
        assert [sales.company for sales in read_sales(_TODAY, report)] == ["1002", "5001"]
        assert (report.coverage["twse_companies"], report.coverage["twse_refused"]) == (1, 1)
        assert report.status is Status.SUCCESS

    @pytest.mark.parametrize(
        "line",
        [
            '"1160108","11512","5002","虛構',
            '"1160108","11512","5002","虛構電子","半導體業","1500","1400","12',
            '"1160108","11512","5002","虛構電子","半導體業","7","1500","1400","1200","-"\r\n',
        ],
        ids=["dans le nom", "dans le dernier montant", "une colonne de trop"],
    )
    def test_a_line_cut_or_shifted_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, line: str
    ) -> None:
        """Gardée, elle donnerait le début d'un montant, ou celui de la colonne d'à côté."""
        _exchanges(monkeypatch, tpex=_table(_TPEX) + line.encode())
        report = SourceReport()
        assert [sales.company for sales in read_sales(_TODAY, report)] == ["1001", "1002", "5001"]
        assert report.coverage["tpex_refused"] == 1

    def test_negative_sales_are_kept_as_they_are(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Une maison de titres compte ses pertes en bourse dans ses ventes."""
        losses = {"營業收入-當月營收": "-9", "營業收入-去年當月營收": "-7"}
        _exchanges(monkeypatch, [_row(**losses)])
        report = SourceReport()
        found = read_sales(_TODAY, report)[0]
        assert (found.sales, found.sales_year_before) == (-9, -7)
        assert report.coverage["twse_refused"] == 0

    @pytest.mark.parametrize("written", ["0", ""])
    def test_no_sales_a_year_before_is_unknown_and_never_zero(
        self, monkeypatch: pytest.MonkeyPatch, written: str
    ) -> None:
        nothing = {"營業收入-當月營收": "0", "營業收入-去年當月營收": written}
        _exchanges(monkeypatch, [_row(**nothing)])
        found = read_sales(_TODAY, SourceReport())[0]
        # Un mois sans vente est un vrai chiffre, déclaré par la société.
        assert (found.sales, found.sales_year_before) == (0, None)

    @pytest.mark.parametrize(
        "broken",
        [
            DownloadError("panne"),
            b"",
            b"<html><body>Maintenance</body></html>",
            b"\xff\xfe",
            b'[{"1": 2}]',
            _table(_TWSE).replace("資料年月".encode(), "資料月份".encode()),
            _table(_TWSE).replace('"備註"'.encode(), ('"備註"' + ',"x"' * 50).encode()),
        ],
        ids=[
            "panne",
            "vide",
            "page web",
            "autre écriture",
            "autre forme",
            "colonne renommée",
            "en-tête géant",
        ],
    )
    @pytest.mark.parametrize(("lost", "kept"), [("twse", "tpex"), ("tpex", "twse")])
    def test_one_exchange_down_does_not_stop_the_other(
        self, monkeypatch: pytest.MonkeyPatch, lost: str, kept: str, broken: Any
    ) -> None:
        _exchanges(monkeypatch, **{lost: broken})
        report = SourceReport()
        assert {sales.market for sales in read_sales(_TODAY, report)} == {kept}
        assert report.status is Status.PARTIAL
        (problem,) = report.problems
        assert problem.startswith(lost)

    def test_a_table_that_cannot_be_read_only_loses_its_exchange(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        endless = b'"' + b"a" * (csv.field_size_limit() + 1)
        _exchanges(monkeypatch, tpex=endless)
        report = SourceReport()
        assert len(read_sales(_TODAY, report)) == 2
        assert report.status is Status.PARTIAL

    def test_both_down(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _exchanges(monkeypatch, DownloadError("panne"), DownloadError("panne"))
        with pytest.raises(ValueError, match="aucune vente"):
            read_sales(_TODAY, SourceReport())

    @pytest.mark.parametrize(
        ("month", "today", "twse", "tpex", "kept"),
        [
            ("11511", _TODAY, 1_000, 800, 1_800),
            ("11511", _TODAY, 999, 800, 800),
            ("11511", _TODAY, 1_000, 799, 1_000),
            ("11512", date(2027, 1, 25), 1, 1, 2),
            ("11512", date(2027, 1, 26), 999, 800, 800),
        ],
        ids=["complet", "twse courte", "tpex courte", "mois qui se remplit", "toujours pas rempli"],
    )
    def test_a_month_that_should_be_complete_needs_enough_companies(
        self,
        monkeypatch: pytest.MonkeyPatch,
        month: str,
        today: date,
        twse: int,
        tpex: int,
        kept: int,
    ) -> None:
        _exchanges(monkeypatch, _rows(twse, month=month), _rows(tpex, 5001, month))
        assert len(read_sales(today, SourceReport())) == kept


def test_the_notice_is_the_one_of_the_register() -> None:
    """Mal recopiée, elle ferait perdre la licence."""
    page = Path(__file__).parent.parent / "DATA_LICENSES.md"
    register = " ".join(page.read_text(encoding="utf-8").split())
    assert taiwan_sales.NOTICE.replace("{year}", "[année]") in register


class TestArchive:
    """Le fichier grandit chaque mois, et n'en perd aucun."""

    def test_its_family_is_completed_and_stays_with_the_night(self) -> None:
        """Sinon la nuit ne reprendrait pas le fichier en ligne, et perdrait les mois passés."""
        assert TAIWAN_SALES.completed and TAIWAN_SALES.night_only

    def test_first_night(self, tmp_path: Path) -> None:
        path = write_taiwan_sales([_sales("1002", sales=0), _sales()], tmp_path)
        assert _lines(path) == [
            _HEADER,
            "2026-12-01,twse,1001,虛構電子,半導體業,1500,1200",
            "2026-12-01,twse,1002,虛構電子,半導體業,0,1200",
        ]
        content = check_dataset(path, TAIWAN_SALES, _TODAY)
        assert (content.records, content.first_day, content.last_day) == (
            2,
            "2026-12-01",
            "2026-12-01",
        )

    def test_an_absent_year_before_stays_empty(self, tmp_path: Path) -> None:
        new = MonthlySales(_DECEMBER, "tpex", "5001", "虛構", "其他", 7, None)
        path = write_taiwan_sales([new], tmp_path)
        assert _lines(path)[1].endswith(",7,")
        check_dataset(path, TAIWAN_SALES, _TODAY)
        assert write_taiwan_sales([], tmp_path).read_bytes() == path.read_bytes()

    def test_the_month_fills_up_and_the_one_before_stays(self, tmp_path: Path) -> None:
        write_taiwan_sales([_sales("1001", _NOVEMBER), _sales("1002", _NOVEMBER)], tmp_path)
        write_taiwan_sales([_sales("1002")], tmp_path)
        # Une nuit où la bourse donne moins que la veille n'efface rien.
        write_taiwan_sales([_sales("1003")], tmp_path)
        path = write_taiwan_sales([_sales("1001"), _sales("1003")], tmp_path)
        assert [tuple(line.split(",")[:3]) for line in _lines(path)[1:]] == [
            ("2026-11-01", "twse", "1001"),
            ("2026-11-01", "twse", "1002"),
            ("2026-12-01", "twse", "1001"),
            ("2026-12-01", "twse", "1002"),
            ("2026-12-01", "twse", "1003"),
        ]

    @pytest.mark.parametrize("corrected", [1650, -20])
    def test_a_corrected_month_replaces_the_old_line(self, tmp_path: Path, corrected: int) -> None:
        write_taiwan_sales([_sales(month=_NOVEMBER), _sales(sales=1500)], tmp_path)
        path = write_taiwan_sales([_sales(sales=corrected)], tmp_path)
        assert [line.split(",")[5] for line in _lines(path)[1:]] == ["1500", str(corrected)]
        check_dataset(path, TAIWAN_SALES, _TODAY)
        # La nuit suivante relit ce fichier.
        assert write_taiwan_sales([], tmp_path).read_bytes() == path.read_bytes()

    def test_a_company_that_changes_exchange_is_not_counted_twice(self, tmp_path: Path) -> None:
        moved = MonthlySales(_DECEMBER, "tpex", "1001", "虛構電子", "半導體業", 1500, 1200)
        write_taiwan_sales([moved], tmp_path)
        (_, line) = _lines(write_taiwan_sales([_sales()], tmp_path))
        assert line.startswith("2026-12-01,twse,1001,")

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"<html>",
            gzip.compress(f"{_HEADER}\n2026-12-01,twse".encode())[:-9],
            gzip.compress(f"{_HEADER}\n2026-12-01,twse,1001".encode()),
            gzip.compress(f"{_HEADER}\n2026-13-01,twse,1001,a,b,1,1".encode()),
            gzip.compress(f"{_HEADER}\n2026-12-01,twse,1001,a,b,x,1".encode()),
            gzip.compress(f"{_HEADER}\n2026-12-01,twse,1001,a,b,1,nan".encode()),
        ],
        ids=["vide", "page web", "coupé", "court", "mois", "texte", "année d'avant"],
    )
    def test_a_damaged_file_of_the_night_before_is_neither_used_nor_replaced(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: bytes
    ) -> None:
        path = tmp_path / TAIWAN_SALES.file_name()
        path.write_bytes(content)
        _exchanges(monkeypatch)
        night = night_job._Night(_TODAY, _TODAY, _TODAY, tmp_path, licence_max_age=36_500)
        night.attempt(
            sources.TAIWAN_SALES, lambda report: night_job._update_taiwan_sales(night, report)
        )
        assert night.reports["taiwan_sales"].status is Status.FAILED
        assert path.read_bytes() == content
        # Il n'est pas publié non plus : celui qui est en ligne reste.
        with pytest.raises(InvalidDataset):
            check_dataset(path, TAIWAN_SALES, _TODAY)

    def test_a_night_with_one_exchange_down_completes_the_other(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        write_taiwan_sales([_sales("9001", _NOVEMBER)], tmp_path)
        _exchanges(monkeypatch, tpex=DownloadError("panne"))
        night = night_job._Night(_TODAY, _TODAY, _TODAY, tmp_path, licence_max_age=36_500)
        night.attempt(
            sources.TAIWAN_SALES, lambda report: night_job._update_taiwan_sales(night, report)
        )
        assert night.reports["taiwan_sales"].status is Status.PARTIAL
        path = tmp_path / TAIWAN_SALES.file_name()
        assert [line.split(",")[2] for line in _lines(path)[1:]] == ["9001", "1001", "1002"]
