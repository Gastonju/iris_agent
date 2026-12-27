"""Tests de la liste des actions et des ETF échangés en Europe."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, timedelta
from itertools import zip_longest
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from modules.portfolio.adapters.published_securities import read_securities
from modules.portfolio.entities.security import Income, Security, SecurityKind
from scripts.market_data import listed_securities
from scripts.market_data.datasets import InvalidDataset, check_dataset, family_of
from scripts.market_data.publish import published_securities_day, write_securities
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DownloadError

_DAY = date(2026, 12, 26)
_FUNDS, _SHARES = "FULINS_C_20261226_01of01.zip", "FULINS_E_20261226_01of01.zip"
_TOTAL, _APPLE, _TESCO = "FR0000120271", "US0378331005", "GB00BLGZ9862"
_SP500, _WORLD = "LU1681048804", "IE00B4L5Y983"
_SHARE, _RECEIPT, _KEPT, _PAID, _SILENT = "ESVUFN", "EDSXFR", "CEOGES", "CEOIES", "CEOJES"

_TOTAL_LEI, _APPLE_LEI = "529900S21EQ1BO4ESM68", "HWUPKR0MPOU8FGXBT394"

_Row = tuple[str, str, str, str]


def _row(isin: str, name: str, code: str = _SHARE, place: str = "XPAR") -> _Row:
    return isin, name, code, place


def _text(*rows: _Row, before: str = "", issuers: Iterable[str] = ()) -> bytes:
    """Une liste de la même forme que les vraies : trois balises différentes s'y nomment « Id »."""
    lines = "".join(
        f"<RefData><FinInstrmGnlAttrbts><Id>{isin}</Id><FullNm>{name}</FullNm><ShrtNm>X</ShrtNm>"
        f"<ClssfctnTp>{code}</ClssfctnTp></FinInstrmGnlAttrbts><Issr>{issuer}</Issr>"
        f"<TradgVnRltdAttrbts><Id>{place}</Id></TradgVnRltdAttrbts></RefData>"
        for (isin, name, code, place), issuer in zip_longest(rows, issuers, fillvalue="X")
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>{before}<BizData xmlns="urn:x">'
        f"<Hdr><Id>EU</Id></Hdr>{lines}</BizData>"
    ).encode()


def _zip(*contents: bytes) -> bytes:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as files:
        for number, content in enumerate(contents):
            files.writestr(f"{number}.xml", content)
    return archive.getvalue()


class _Esma:
    """Faux site de l'ESMA : ses fichiers, et ce qui lui a été demandé."""

    def __init__(self, files: dict[str, bytes], listing: bytes | None = None) -> None:
        names = {"response": {"docs": [{"file_name": name} for name in files]}}
        self.files = files
        self.listing = listing if listing is not None else json.dumps(names).encode()
        self.asked: list[str] = []

    def download(self, url: str, host: str, max_bytes: int) -> io.BytesIO:
        assert urlsplit(url).hostname == host
        assert max_bytes > 0
        self.asked.append(url)
        if host == "registers.esma.europa.eu":
            return io.BytesIO(self.listing)
        return io.BytesIO(self.files[url.rpartition("/")[2]])


@pytest.fixture(autouse=True)
def _short_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listed_securities, "_FEWEST_SECURITIES", 1)


def _read(
    monkeypatch: pytest.MonkeyPatch,
    site: _Esma,
    *,
    last_day: date | None = None,
    today: date = _DAY,
) -> tuple[tuple[date, list[Security]] | None, SourceReport]:
    monkeypatch.setattr(listed_securities, "download", site.download)
    report = SourceReport()
    return listed_securities.download_securities(last_day, today, report), report


def _securities(
    monkeypatch: pytest.MonkeyPatch, *rows: _Row, issuers: Iterable[str] = ()
) -> dict[str, Security]:
    """Titres lus dans une liste faite de ces lignes, par code."""
    site = _Esma({_FUNDS: _zip(_text()), _SHARES: _zip(_text(*rows, issuers=issuers))})
    found, _ = _read(monkeypatch, site)
    assert found is not None
    return {security.isin: security for security in found[1]}


class TestList:
    """La bonne liste est choisie, et lue une seule fois."""

    def test_reads_every_part(self, monkeypatch: pytest.MonkeyPatch) -> None:
        site = _Esma(
            {
                _FUNDS: _zip(_text(_row(_SP500, "Amundi S&amp;P 500 UCITS ETF", _KEPT, "STUB"))),
                "FULINS_E_20261226_01of02.zip": _zip(_text(_row(_TOTAL, "TotalEnergies SE"))),
                "FULINS_E_20261226_02of02.zip": _zip(
                    _text(_row(_TOTAL, "TOTALENERGIES", place="FRAB"), _row(_APPLE, "Apple Inc."))
                ),
            }
        )
        found, report = _read(monkeypatch, site)
        assert found == (
            _DAY,
            [
                Security(_TOTAL, "TotalEnergies SE", SecurityKind.SHARE, None, 2),
                Security(_SP500, "Amundi S&P 500 UCITS ETF", SecurityKind.FUND, Income.KEPT, 1),
                Security(_APPLE, "Apple Inc.", SecurityKind.SHARE, None, 1),
            ],
        )
        assert report.coverage == {
            "list_day": "2026-12-26",
            "securities": 3,
            "funds": 1,
            "issuers": 0,
        }
        assert report.problems == []

    def test_asks_the_files_of_the_last_month_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        site = _Esma({_FUNDS: _zip(_text()), _SHARES: _zip(_text(_row(_TOTAL, "Total")))})
        _read(monkeypatch, site)
        asked = parse_qs(urlsplit(site.asked[0]).query)["fq"][0]
        assert "file_type:FULINS" in asked
        assert "[2026-11-26T00:00:00Z TO 2026-12-26T23:59:59Z]" in asked

    @pytest.mark.parametrize(
        "newer",
        [
            ("FULINS_E_20270102_01of01.zip",),
            ("FULINS_C_20270102_01of01.zip", "FULINS_E_20270102_01of02.zip"),
            ("FULINS_C_20270102_01of01.zip", "FULINS_E_20270102_02of02.zip"),
            ("DLTINS_20270102_01of01.zip", "FULINS_O_20270102_01of01.zip"),
        ],
    )
    def test_list_with_a_missing_part_waits(
        self, monkeypatch: pytest.MonkeyPatch, newer: tuple[str, ...]
    ) -> None:
        files = {_FUNDS: _zip(_text()), _SHARES: _zip(_text(_row(_TOTAL, "Total")))}
        site = _Esma(files | dict.fromkeys(newer, b"abime"))
        found, _ = _read(monkeypatch, site, today=date(2027, 1, 3))
        assert found is not None
        assert found[0] == _DAY

    @pytest.mark.parametrize("last_day", [_DAY, _DAY + timedelta(days=1)])
    def test_known_list_is_not_downloaded_again(
        self, monkeypatch: pytest.MonkeyPatch, last_day: date
    ) -> None:
        site = _Esma({_FUNDS: b"", _SHARES: b""})
        found, report = _read(monkeypatch, site, last_day=last_day)
        assert found is None
        assert len(site.asked) == 1
        assert report.problems == []

    @pytest.mark.parametrize(("days", "late"), [(21, False), (22, True)])
    def test_late_list_is_said(
        self, monkeypatch: pytest.MonkeyPatch, days: int, late: bool
    ) -> None:
        site = _Esma({_FUNDS: b"", _SHARES: b""})
        today = _DAY + timedelta(days=days)
        _, report = _read(monkeypatch, site, last_day=_DAY, today=today)
        assert bool(report.problems) is late

    def test_short_list_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(listed_securities, "_FEWEST_SECURITIES", 2)
        with pytest.raises(ValueError, match="1 titres"):
            _securities(monkeypatch, _row(_TOTAL, "Total"))

    @pytest.mark.parametrize(
        "listing", [b"<html>", b"{}", b"[]", b'{"response": {"docs": [{}]}}', b'{"response": 1}']
    )
    def test_unreadable_list_of_files(
        self, monkeypatch: pytest.MonkeyPatch, listing: bytes
    ) -> None:
        with pytest.raises(ValueError, match="illisible"):
            _read(monkeypatch, _Esma({}, listing))

    def test_no_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ValueError, match="aucune liste complète"):
            _read(monkeypatch, _Esma({}))

    def test_silent_site_is_a_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(*_: Any) -> io.BytesIO:
            raise DownloadError("panne")

        monkeypatch.setattr(listed_securities, "download", fail)
        with pytest.raises(DownloadError):
            listed_securities.download_securities(None, _DAY, SourceReport())


class TestArchive:
    """Un fichier qui n'est pas celui attendu n'est jamais lu à moitié."""

    @pytest.mark.parametrize(
        "content",
        [
            b"<html>",
            b"",
            _zip(),
            _zip(_text(), _text()),
            _zip(_text(_row(_TOTAL, "Total"))[:-20]),
            _zip(b"pas du XML"),
        ],
        ids=["page", "vide", "sans fichier", "deux fichiers", "coupé", "autre format"],
    )
    def test_damaged_archive(self, monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
        with pytest.raises(ValueError):
            _read(monkeypatch, _Esma({_FUNDS: _zip(_text()), _SHARES: content}))

    def test_damaged_content(self, monkeypatch: pytest.MonkeyPatch) -> None:
        content = bytearray(_zip(_text(*[_row(_TOTAL, f"Total {n}") for n in range(99)])))
        content[80:120] = bytes(40)
        with pytest.raises(ValueError, match="abîmée"):
            _read(monkeypatch, _Esma({_FUNDS: _zip(_text()), _SHARES: bytes(content)}))

    def test_homemade_entities_are_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        bomb = _text(before='<!DOCTYPE x [<!ENTITY a "aaaa">]>')
        with pytest.raises(ValueError, match="forme inattendue"):
            _read(monkeypatch, _Esma({_FUNDS: _zip(bomb), _SHARES: _zip(_text())}))

    def test_huge_content_stops(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(listed_securities, "_MAX_CONTENT_BYTES", 100)
        with pytest.raises(ValueError, match="trop grosse"):
            _securities(monkeypatch, _row(_TOTAL, "Total"))


class TestSecurity:
    """Une ligne par titre, avec un nom que l'on reconnaît."""

    @pytest.mark.parametrize(
        ("code", "kind"),
        [
            ("ESVUFR", SecurityKind.SHARE),
            ("EPNRAR", SecurityKind.SHARE),
            ("CBCIXS", SecurityKind.SHARE),
            (_RECEIPT, SecurityKind.RECEIPT),
            (_SILENT, SecurityKind.FUND),
        ],
    )
    def test_kind(self, monkeypatch: pytest.MonkeyPatch, code: str, kind: SecurityKind) -> None:
        assert _securities(monkeypatch, _row(_TOTAL, "Titre", code))[_TOTAL].kind is kind

    @pytest.mark.parametrize(
        "row",
        [
            _row(_APPLE, "Certificat de banque", "EYXXXX"),
            _row(_APPLE, "Fonds non coté", "CIOGES"),
            _row(_APPLE, "Sans nature", ""),
            _row(_APPLE, "  "),
            _row("US0378331006", "Code à la clé fausse"),
            _row("", "Sans code"),
        ],
    )
    def test_other_rows_are_left_out(self, monkeypatch: pytest.MonkeyPatch, row: _Row) -> None:
        assert set(_securities(monkeypatch, _row(_TOTAL, "Total"), row)) == {_TOTAL}

    @pytest.mark.parametrize(
        ("written", "expected"),
        [
            ("Apple Inc. Registered Shares o.N.", "Apple Inc."),
            ("Rengo Co. Ltd. Registered Shares o.N.", "Rengo Co. Ltd."),
            ("Apple Inc. DL-,00001", "Apple Inc."),
            ("TotalEnergies SE Actions au Porteur EO 2,50", "TotalEnergies SE"),
            ("SAP SE Inhaber-Aktien o.N.", "SAP SE"),
            ("Equinor ASA Navne-Aksjer NK 2,50", "Equinor ASA"),
            ("Shares of nothing", "Shares of nothing"),
            ("  Deux   espaces ", "Deux espaces"),
            ("Caractère\u200b invisible", "Caractère invisible"),
        ],
    )
    def test_legal_form_is_cut(
        self, monkeypatch: pytest.MonkeyPatch, written: str, expected: str
    ) -> None:
        found = _securities(monkeypatch, _row(_TOTAL, written, place="FRAB"))
        assert found[_TOTAL].name == expected

    def test_best_written_name_is_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = _securities(
            monkeypatch,
            _row(_TESCO, "TESCO PLC ORD 6 1/3P", place="XLON"),
            _row(_TESCO, "Tesco PLC Registered Shares LS-,0633333", place="FRAB"),
            _row(_TESCO, "Tesco PLC", place="STUB"),
            _row(_TESCO, "TESCO", place="AQEU"),
        )
        assert (found[_TESCO].name, found[_TESCO].places) == ("Tesco PLC", 4)

    def test_name_with_an_unreadable_letter_is_the_last_choice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = _row(_TOTAL, "Mo\ufffdt Hennessy", place="STUB")
        other = _row(_TOTAL, "MOET HENNESSY", place="XLON")
        assert _securities(monkeypatch, broken, other)[_TOTAL].name == "MOET HENNESSY"
        assert _securities(monkeypatch, broken)[_TOTAL].name == "Mo\ufffdt Hennessy"

    def test_other_names_used_by_exchanges_are_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = _securities(
            monkeypatch,
            _row("DE0005190003", "Bayerische Motoren Werke AG", place="STUB"),
            _row("DE0005190003", "BMW ORD", place="XLON"),
            _row("DE0005190003", "BMW AG", place="XPAR"),
            _row("DE0005190003", "VOLVO", place="XAMS"),
            _row(_TOTAL, "TotalEnergies SE", place="STUB"),
            _row(_TOTAL, "TOTALENERGIES", place="XPAR"),
        )
        # « Volvo » n'est écrit qu'à un seul endroit : sans doute une erreur.
        assert found["DE0005190003"].aliases == ("bmw",)
        assert found[_TOTAL].aliases == ()

    def test_words_added_to_many_names_are_not_other_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(listed_securities, "_MOST_USES", 1)
        rows = [
            _row(isin, name, place=place)
            for isin, clean in ((_TOTAL, "Total"), (_APPLE, "Apple"))
            for place, name in (("STUB", clean), ("XLON", f"{clean} ORD"), ("XPAR", f"{clean} ORD"))
        ]
        found = _securities(monkeypatch, *rows)
        assert [security.aliases for security in found.values()] == [(), ()]

    @pytest.mark.parametrize(
        ("code", "names", "income"),
        [
            (_KEPT, ("iShares Core MSCI World",), Income.KEPT),
            (_PAID, ("iShares Core MSCI World",), Income.PAID),
            (_SILENT, ("iShares Core MSCI World",), Income.UNKNOWN),
            (_SILENT, ("iShares Core MSCI World", "ISHARES MSCI WORLD ACC"), Income.KEPT),
            (_SILENT, ("Vanguard FTSE All-World USD Dist",), Income.PAID),
            # Le code dit une chose et le nom une autre : mieux vaut ne rien affirmer.
            (_KEPT, ("Vanguard FTSE All-World USD Dist",), Income.UNKNOWN),
            (_SILENT, ("Fonds Acc", "Fonds Dist"), Income.UNKNOWN),
            # « Accor » ou « District » ne disent rien des dividendes.
            (_SILENT, ("Accor District ETF",), Income.UNKNOWN),
        ],
    )
    def test_income_of_a_fund(
        self,
        monkeypatch: pytest.MonkeyPatch,
        code: str,
        names: tuple[str, ...],
        income: Income,
    ) -> None:
        rows = [_row(_WORLD, name, code, f"XX{number}") for number, name in enumerate(names)]
        assert _securities(monkeypatch, *rows)[_WORLD].income is income

    def test_share_says_nothing_of_its_income(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert _securities(monkeypatch, _row(_TOTAL, "Total Dist"))[_TOTAL].income is None


class TestIssuer:
    """Le numéro mondial de la société, pour reconnaître son rapport officiel."""

    @pytest.mark.parametrize(
        ("said", "issuer"),
        [
            ((_TOTAL_LEI,), _TOTAL_LEI),
            ((_TOTAL_LEI, _APPLE_LEI, _TOTAL_LEI), _TOTAL_LEI),
            # Une bourse contre une autre : rien ne dit laquelle se trompe.
            ((_TOTAL_LEI, _APPLE_LEI), ""),
            (("529900S21EQ1BO4ESM86", _TOTAL_LEI), _TOTAL_LEI),
            (("529900S21EQ1BO4ESM86", ""), ""),
        ],
    )
    def test_most_exchanges_must_agree(
        self, monkeypatch: pytest.MonkeyPatch, said: tuple[str, ...], issuer: str
    ) -> None:
        rows = [_row(_TOTAL, "TotalEnergies SE", place=f"XX{n}") for n in range(len(said))]
        assert _securities(monkeypatch, *rows, issuers=said)[_TOTAL].issuer == issuer

    @pytest.mark.parametrize("code", [_RECEIPT, _KEPT])
    def test_the_bank_or_the_manager_is_not_the_company(
        self, monkeypatch: pytest.MonkeyPatch, code: str
    ) -> None:
        row = _row(_APPLE, "Apple Inc.", code)
        assert _securities(monkeypatch, row, issuers=[_APPLE_LEI])[_APPLE].issuer == ""


class TestFile:
    """Le fichier publié."""

    _LIST = (
        Security(
            *(_TOTAL, "TotalEnergies SE", SecurityKind.SHARE, None, 12, ("total", "tte")),
            issuer=_TOTAL_LEI,
        ),
        Security(_SP500, 'Amundi "S&P 500", Acc', SecurityKind.FUND, Income.KEPT, 9),
    )

    def test_written_and_checked(self, tmp_path: Path) -> None:
        assert published_securities_day(tmp_path) is None
        path = write_securities(_DAY, self._LIST, tmp_path)
        family = family_of(path.name)
        assert family is not None
        content = check_dataset(path, family, _DAY)
        assert (content.records, content.last_day) == (2, "2026-12-26")
        assert published_securities_day(tmp_path) == _DAY
        text = gzip.decompress(path.read_bytes()).decode()
        assert read_securities(text) == (_DAY, self._LIST)

    def test_list_written_before_the_issuers_is_made_again(self, tmp_path: Path) -> None:
        path = write_securities(_DAY, self._LIST[1:], tmp_path)
        lines = gzip.decompress(path.read_bytes()).decode().splitlines()
        older = "\n".join(line.rpartition(",")[0] for line in lines)
        path.write_bytes(gzip.compress(older.encode()))
        family = family_of(path.name)
        assert family is not None
        # Elle reste publiable si l'ESMA ne répond pas cette nuit-là.
        assert check_dataset(path, family, _DAY).records == 1
        assert published_securities_day(tmp_path) is None

    def test_impossible_issuer_is_refused(self, tmp_path: Path) -> None:
        wrong = replace(self._LIST[0], issuer="529900S21EQ1BO4ESM86")
        path = write_securities(_DAY, [wrong], tmp_path)
        family = family_of(path.name)
        assert family is not None
        with pytest.raises(InvalidDataset, match="code de société"):
            check_dataset(path, family, _DAY)

    def test_new_list_replaces_the_old_one(self, tmp_path: Path) -> None:
        write_securities(_DAY - timedelta(days=7), self._LIST, tmp_path)
        path = write_securities(_DAY, self._LIST[:1], tmp_path)
        family = family_of(path.name)
        assert family is not None
        assert check_dataset(path, family, _DAY).records == 1

    def test_file_the_application_would_refuse_is_not_published(self, tmp_path: Path) -> None:
        path = write_securities(_DAY, (self._LIST[0], self._LIST[0]), tmp_path)
        family = family_of(path.name)
        assert family is not None
        with pytest.raises(InvalidDataset, match="en double"):
            check_dataset(path, family, _DAY)

    def test_empty_list_is_never_published(self, tmp_path: Path) -> None:
        path = write_securities(_DAY, (), tmp_path)
        family = family_of(path.name)
        assert family is not None
        with pytest.raises(InvalidDataset, match="vide"):
            check_dataset(path, family, _DAY)
