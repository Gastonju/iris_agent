"""Grands gérants de fonds : lecture de leurs listes à la SEC, calculs, et fichier publié."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import IO, Any

import pytest

from modules.portfolio.adapters.published_holders import (
    UnreadableHolders,
    read_holders,
    write_holders,
)
from modules.portfolio.adapters.typed_json import NewerVersion
from modules.portfolio.entities.big_holder import BigHolder, CompanyHolders, HolderMoves
from modules.portfolio.use_cases.sum_up_holders import Position, sum_up_holders
from scripts.market_data import american_prices, big_holders
from scripts.market_data.big_holders import read_archives, update_holders
from scripts.market_data.datasets import AMERICAN_ACCOUNTS, BIG_HOLDERS
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from tests._companies import APPLE, COMPANIES, FIGMA, MICROSOFT, holder_book, write_companies

_TODAY = date(2026, 12, 26)
_APPLE_CODE, _MICROSOFT_CODE, _FIGMA_CODE = "037833100", "594918104", "G1151C101"
_CODES = {_APPLE_CODE: APPLE, _MICROSOFT_CODE: MICROSOFT, _FIGMA_CODE: FIGMA}
_MANAGERS = range(1, 21)
_NAMES = {manager: f"Fonds {manager}" for manager in _MANAGERS}


def _same(shares: float = 100, price: float = 50) -> dict[int, Position]:
    return {manager: Position(shares, shares * price) for manager in _MANAGERS}


def _sum_up(
    now: dict[int, Position], before: dict[int, Position], both: Iterable[int] = _MANAGERS
) -> CompanyHolders | None:
    return sum_up_holders([(now, before)], set(both), _NAMES)


# ─── Le calcul ────────────────────────────────────────────────────────────────


class TestSummary:
    """Ce que les gérants d'une action déclarent, une fois les erreurs écartées."""

    def test_who_holds_most_and_what_changed(self) -> None:
        now = _same() | {3: Position(500, 25_000), 7: Position(300, 15_000), 9: Position(50, 2_500)}
        before = _same()
        del before[7]
        found = _sum_up(now, before)
        assert found is not None
        assert (found.managers, found.value) == (20, (17 * 100 + 850) * 50)
        assert found.largest == (
            BigHolder("Fonds 3", 25_000),
            BigHolder("Fonds 7", 15_000),
            BigHolder("Fonds 1", 5_000),
        )
        assert found.moves == HolderMoves(2, 1, pytest.approx(2550 / 1900 - 1))

    def test_someone_who_sold_everything_counts(self) -> None:
        now = _same()
        del now[4]
        found = _sum_up(now, _same())
        assert found is not None and found.moves is not None
        assert (found.moves.more, found.moves.fewer) == (0, 1)

    def test_a_list_that_has_not_come_is_not_a_sale(self) -> None:
        now = _same()
        del now[4]
        found = _sum_up(now, _same(), both=set(_MANAGERS) - {4})
        assert found is not None and found.moves == HolderMoves(0, 0, 0.0)

    def test_amounts_in_thousands_are_understood(self) -> None:
        now = _same() | {5: Position(100, 5)}
        found = _sum_up(now, _same())
        assert found is not None and (found.managers, found.value) == (20, 20 * 5_000)

    def test_an_amount_written_as_a_number_of_shares_is_left_out(self) -> None:
        """Sinon, ce gérant passerait devant tous les autres."""
        now = _same() | {5: Position(5_000_000, 5_000)}
        found = _sum_up(now, _same())
        assert found is not None
        assert (found.managers, found.value) == (19, 19 * 5_000)
        assert "Fonds 5" not in [holder.name for holder in found.largest]

    @pytest.mark.parametrize("ratio", [10, 1.5, 0.1], ids=str)
    def test_a_split_is_never_read_as_a_purchase(self, ratio: float) -> None:
        found = _sum_up(_same(100 * ratio, 50 / ratio), _same())
        assert found is not None and found.moves is None

    def test_a_new_number_after_a_merger_is_never_read_as_a_purchase(self) -> None:
        few = {manager: position for manager, position in _same().items() if manager < 5}
        for now, before in ((_same(), few), (_same(), {})):
            found = _sum_up(now, before)
            assert found is not None and found.moves is None

    def test_every_kind_of_share_counts_for_its_price(self) -> None:
        """Alphabet : 1 590,9 milliards avec une sorte d'action, 2 716,4 avec les deux."""
        class_a, class_c = _same(100, 50), _same(10, 400)
        found = sum_up_holders([(class_a, class_a), (class_c, class_c)], {*_MANAGERS}, _NAMES)
        assert found is not None
        assert (found.managers, found.value) == (20, 20 * (5_000 + 4_000))
        assert found.largest[0] == BigHolder("Fonds 1", 9_000)
        assert found.moves == HolderMoves(0, 0, 0.0)
        # Vendre 10 actions à 400 et en acheter 10 à 50, c'est en avoir moins.
        switched = (
            class_a | {1: Position(110, 5_500)},
            {manager: position for manager, position in class_c.items() if manager != 1},
        )
        pairs = [(switched[0], class_a), (switched[1], class_c)]
        found = sum_up_holders(pairs, {*_MANAGERS}, _NAMES)
        assert found is not None and found.moves is not None
        assert (found.moves.more, found.moves.fewer) == (0, 1)
        assert found.moves.change == pytest.approx((500 - 4_000) / (20 * 9_000))

    def test_a_rare_or_new_kind_of_share_does_not_blur_the_main_one(self) -> None:
        main, rare = _same(), {1: Position(1_000, 9_000_000)}
        found = sum_up_holders([(rare, {}), (main, main)], {*_MANAGERS}, _NAMES)
        assert found is not None and found.value == 20 * 5_000
        # Une nouvelle sorte d'action compte dans le total, pas dans ce qui a changé.
        found = sum_up_holders([(_same(1, 50), {}), (main, main)], {*_MANAGERS}, _NAMES)
        assert found is not None and found.value == 20 * 5_050
        assert found.moves == HolderMoves(0, 0, 0.0)
        # Si c'est la principale qui est nouvelle, rien ne se compare.
        found = sum_up_holders([(main, {}), (_same(1, 50), _same(1, 50))], {*_MANAGERS}, _NAMES)
        assert found is not None and found.moves is None

    def test_too_few_managers_say_nothing(self) -> None:
        few = {manager: position for manager, position in _same().items() if manager < 10}
        assert _sum_up(few, few) is None
        assert _sum_up({}, {}) is None
        assert _sum_up({1: Position(0, 0)}, {}) is None


# ─── Les archives ─────────────────────────────────────────────────────────────

_COVERS = "ACCESSION_NUMBER\tREPORTCALENDARORQUARTER\tAMENDMENTTYPE\tFILINGMANAGER_NAME"
_SUBMISSIONS = "ACCESSION_NUMBER\tFILING_DATE\tSUBMISSIONTYPE\tCIK\tPERIODOFREPORT"
_LINES = "ACCESSION_NUMBER\tNAMEOFISSUER\tCUSIP\tVALUE\tSSHPRNAMT\tSSHPRNAMTTYPE\tPUTCALL"


class _Archive:
    """Un fichier de la SEC, qui se remplit liste par liste."""

    def __init__(self, day: str, filed: str) -> None:
        self._day, self._filed = day, filed
        self.tables = {"COVERPAGE": [_COVERS], "SUBMISSION": [_SUBMISSIONS], "INFOTABLE": [_LINES]}

    def add(
        self,
        manager: int,
        *lines: str,
        kind: str = "13F-HR",
        amendment: str = "",
        day: str = "",
        filed: str = "",
        name: str = "",
    ) -> None:
        """Ajoute la liste d'un gérant. Une ligne : « CUSIP, montant, nombre, unité, option »."""
        number = f"{self._filed}-{len(self.tables['SUBMISSION'])}"
        self.tables["COVERPAGE"].append(f"{number}\t\t{amendment}\t{name or f'Fonds  {manager}'}")
        self.tables["SUBMISSION"].append(
            f"{number}\t{filed or self._filed}\t{kind}\t{manager:010}\t{day or self._day}"
        )
        for line in lines:
            self.tables["INFOTABLE"].append("\t".join((number, 'Une "société', *line.split(","))))

    def file(self) -> IO[bytes]:
        """Le fichier zip."""
        content = io.BytesIO()
        with zipfile.ZipFile(content, "w") as files:
            for name, rows in self.tables.items():
                files.writestr(f"{name}.tsv", "\n".join(rows) + "\n")
        content.seek(0)
        return content


_APPLE_LINE = f"{_APPLE_CODE},5000,100,SH,"


@pytest.fixture
def archives(monkeypatch: pytest.MonkeyPatch) -> tuple[_Archive, _Archive]:
    monkeypatch.setattr(big_holders, "_FEWEST_LISTS", 5)
    monkeypatch.setattr(big_holders, "_FEWEST_COMPANIES", 1)
    before, now = _Archive("30-JUN-2026", "14-AUG-2026"), _Archive("30-SEP-2026", "13-NOV-2026")
    for manager in _MANAGERS:
        for archive in (before, now):
            archive.add(manager, _APPLE_LINE)
    return before, now


def _read(archives: tuple[_Archive, _Archive]) -> CompanyHolders:
    day, companies = read_archives([archive.file() for archive in archives], _CODES)
    assert day == date(2026, 9, 30)
    return companies[APPLE]


class TestArchives:
    """Les fichiers de la SEC."""

    def test_two_quarters_are_read(self, archives: tuple[_Archive, _Archive]) -> None:
        found = _read(archives)
        assert (found.managers, found.value) == (20, 20 * 5_000)
        assert found.moves == HolderMoves(0, 0, 0.0)
        assert found.largest[0].name == "Fonds 1"

    def test_the_lines_of_one_manager_are_added_up(
        self, archives: tuple[_Archive, _Archive]
    ) -> None:
        archives[1].add(21, _APPLE_LINE, _APPLE_LINE.lower().replace("sh", "SH"))
        assert _read(archives).largest[0].value == 10_000

    @pytest.mark.parametrize(
        "line",
        [
            f"{_APPLE_CODE},900000,18000,SH,Call",
            f"{_APPLE_CODE},900000,18000,SH,Put",
            f"{_APPLE_CODE},900000,18000,PRN,",
            "123456789,900000,18000,SH,",
        ],
        ids=["option d'achat", "option de vente", "obligation", "société inconnue"],
    )
    def test_only_shares_of_known_companies_count(
        self, archives: tuple[_Archive, _Archive], line: str
    ) -> None:
        archives[1].add(21, line)
        assert _read(archives).managers == 20

    def test_a_corrected_list_replaces_the_first(self, archives: tuple[_Archive, _Archive]) -> None:
        corrected = f"{_APPLE_CODE},10000,200,SH,"
        archives[1].add(1, corrected, amendment="RESTATEMENT", filed="20-NOV-2026")
        found = _read(archives)
        assert (found.managers, found.largest[0].value) == (20, 10_000)
        assert found.moves is not None and found.moves.more == 1

    def test_an_added_list_completes_the_first(self, archives: tuple[_Archive, _Archive]) -> None:
        more = f"{_APPLE_CODE},10000,200,SH,"
        archives[1].add(1, more, amendment="NEW HOLDINGS", filed="20-NOV-2026")
        assert _read(archives).largest[0].value == 15_000

    def test_a_late_list_of_the_quarter_before_is_found_in_the_newest_file(
        self, archives: tuple[_Archive, _Archive]
    ) -> None:
        archives[1].add(21, _APPLE_LINE)
        archives[1].add(21, f"{_APPLE_CODE},2500,50,SH,", day="30-JUN-2026")
        found = _read(archives)
        assert found.moves is not None and found.moves.more == 1

    def test_whoever_leaves_the_list_to_another_is_not_counted(
        self, archives: tuple[_Archive, _Archive]
    ) -> None:
        archives[1].add(21, _APPLE_LINE, kind="13F-NT")
        assert _read(archives).managers == 20

    def test_the_share_held_by_most_speaks_for_the_company(
        self, archives: tuple[_Archive, _Archive]
    ) -> None:
        codes = _CODES | {"037833999": APPLE}
        archives[1].add(21, "037833999,9000000,1000,SH,")
        _, companies = read_archives([archive.file() for archive in archives], codes)
        assert companies[APPLE].managers == 20

    @pytest.mark.parametrize(
        "damage",
        [
            lambda tables: tables.pop("INFOTABLE"),
            lambda tables: tables["INFOTABLE"].__setitem__(0, "A\tB"),
            lambda tables: tables["INFOTABLE"].append("trop\tcourt"),
            lambda tables: tables["INFOTABLE"].append(tables["INFOTABLE"][1].replace("5000", "?")),
            lambda tables: tables["SUBMISSION"].__delitem__(slice(4, None)),
        ],
        ids=["tableau absent", "colonnes", "ligne coupée", "nombre", "listes manquantes"],
    )
    def test_a_damaged_file_is_refused(
        self, archives: tuple[_Archive, _Archive], damage: Callable[[dict[str, list[str]]], object]
    ) -> None:
        damage(archives[1].tables)
        with pytest.raises(ValueError):
            _read(archives)

    def test_something_else_than_an_archive_is_refused(self) -> None:
        with pytest.raises(ValueError, match="abîmée"):
            read_archives([io.BytesIO(b"<html>"), io.BytesIO(b"")], _CODES)

    @pytest.mark.parametrize(
        ("day", "before"),
        [("2026-09-30", "2026-06-30"), ("2026-03-31", "2025-12-31"), ("2026-12-31", "2026-09-30")],
    )
    def test_the_quarter_before(self, day: str, before: str) -> None:
        found = big_holders._quarter_before(date.fromisoformat(day))
        assert found.isoformat() == before


# ─── La nuit ──────────────────────────────────────────────────────────────────

_LINKS = "".join(
    f'<a href="/files/x/data/form-13f-data-sets/{name}_form13f.zip">'
    for name in ("01sep2026-30nov2026", "01jun2026-31aug2026", "01mar2026-31may2026", "2023q4")
)


class TestNight:
    """Deux gros fichiers, lus seulement quand il le faut."""

    @pytest.fixture
    def asked(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        archives: tuple[_Archive, _Archive],
    ) -> list[str]:
        asked: list[str] = []
        before, now = archives
        for manager in _MANAGERS:
            now.add(manager + 100, f"{_FIGMA_CODE},5000,100,SH,")

        def download(url: str, *_: Any) -> IO[bytes]:
            asked.append(url.rpartition("/")[2])
            if url.endswith("data-sets"):
                return io.BytesIO(_LINKS.encode())
            return (now if "30nov2026" in url else before).file()

        def codes(contact: str, tickers: Iterable[str]) -> dict[str, str]:
            assert contact == "contact" and "FIG" in set(tickers)
            return {_FIGMA_CODE: "FIG"}

        monkeypatch.setattr(big_holders, "download", download)
        monkeypatch.setattr(big_holders, "latest_national_codes", codes)
        write_companies(tmp_path, COMPANIES)
        (tmp_path / BIG_HOLDERS.file_name()).unlink()
        write_json(tmp_path / AMERICAN_ACCOUNTS.file_name(), {FIGMA: {"tickers": ["FIG"]}})
        return asked

    def test_the_two_latest_files_are_read_once(self, asked: list[str], tmp_path: Path) -> None:
        update_holders("contact", tmp_path, _TODAY, SourceReport())
        assert asked[1:] == ["01jun2026-31aug2026_form13f.zip", "01sep2026-30nov2026_form13f.zip"]
        book = read_holders(read_json(tmp_path / BIG_HOLDERS.file_name()), _TODAY)
        # L'une est reconnue par son code ISIN, l'autre, étrangère, par son code en bourse.
        assert book.companies.keys() == {APPLE, FIGMA}
        assert (book.day, book.before) == (date(2026, 9, 30), date(2026, 6, 30))
        # Ces numéros appartiennent à une société qui les vend.
        written = str(read_json(tmp_path / BIG_HOLDERS.file_name()))
        assert not any(code in written for code in _CODES)
        asked.clear()
        update_holders("contact", tmp_path, _TODAY + timedelta(29), SourceReport())
        assert len(asked) == 1
        # Un mois après, pour les sociétés arrivées dans le répertoire depuis.
        update_holders("contact", tmp_path, _TODAY + timedelta(30), SourceReport())
        assert len(asked) == 4

    def test_a_new_quarter_is_read_at_once(self, asked: list[str], tmp_path: Path) -> None:
        old = holder_book()
        write_json(
            tmp_path / BIG_HOLDERS.file_name(),
            write_holders(old) | {"filed_until": "2026-10-30", "read_on": "2026-12-25"},
        )
        update_holders("contact", tmp_path, _TODAY, SourceReport())
        assert len(asked) == 3

    def test_yesterday_s_file_that_cannot_be_read_is_made_again(
        self, asked: list[str], tmp_path: Path
    ) -> None:
        write_json(tmp_path / BIG_HOLDERS.file_name(), {"version": 1, "autre": 1})
        update_holders("contact", tmp_path, _TODAY, SourceReport())
        assert len(asked) == 3

    def test_too_few_companies_keep_yesterday_s_file(
        self, asked: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(big_holders, "_FEWEST_COMPANIES", 100)
        with pytest.raises(ValueError, match="2 sociétés seulement"):
            update_holders("contact", tmp_path, _TODAY, SourceReport())
        assert asked and not (tmp_path / BIG_HOLDERS.file_name()).exists()

    def test_a_page_without_files_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(big_holders, "download", lambda *_: io.BytesIO(b"<html></html>"))
        with pytest.raises(ValueError, match="illisible"):
            update_holders("contact", tmp_path, _TODAY, SourceReport())


def test_the_latest_file_names_each_ticker(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = (
        "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n"
        "20261117|N07059210|ASML|5|ASML HOLDING|900\n"
        "20261116|N07059111|ASML|5|ANCIEN NUMERO|900\n"
        "20261116|084670702|BRKB|5|BERKSHIRE|490\n"
        "20261116|999999999|AUTRE|5|INCONNUE|1\n"
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("cnsfails202611b.txt", rows)

    def download(url: str, *_: Any) -> IO[bytes]:
        if url.endswith("data"):
            names = ("cnsfails202611a", "cnsfails202611b")
            return io.BytesIO("".join(f'<a href="/files/{n}.zip">' for n in names).encode())
        assert url.endswith("202611b.zip")
        return io.BytesIO(archive.getvalue())

    monkeypatch.setattr(american_prices, "download", download)
    found = american_prices.latest_national_codes("contact", ["ASML", "BRK-B"])
    assert found == {"N07059210": "ASML", "084670702": "BRK-B"}


# ─── Le fichier ───────────────────────────────────────────────────────────────


class TestFile:
    """Ce qui est publié se relit, et rien d'impossible n'est accepté."""

    def test_it_comes_back_exactly(self) -> None:
        assert read_holders(write_holders(holder_book()), _TODAY) == holder_book()

    @pytest.mark.parametrize(
        ("place", "value"),
        [
            (("day",), "2026-12-01"),
            (("before",), "2026-09-30"),
            (("read_on",), "2027-01-01"),
            (("filed_until",), "2027-01-01"),
            (("companies",), {}),
            (("companies", "AAPL"), {"managers": 1}),
            (("companies", APPLE, "managers"), 1),
            (("companies", APPLE, "value"), 5),
            (("companies", APPLE, "value"), "beaucoup"),
            (("companies", APPLE, "largest"), []),
            (("companies", APPLE, "largest", 1, "value"), 10**12),
            (("companies", APPLE, "largest", 1, "value"), -1),
            (("companies", APPLE, "largest", 0, "name"), " "),
            (("companies", APPLE, "largest", 0, "name"), "x" * 201),
            (("companies", APPLE, "moves", "more"), -1),
            (("companies", APPLE, "moves", "change"), -1.5),
            (("companies", APPLE, "moves", "change"), None),
            (("version",), 0),
        ],
        ids=lambda value: str(value)[:40],
    )
    def test_an_impossible_value_is_refused(self, place: tuple[Any, ...], value: object) -> None:
        content: Any = write_holders(holder_book())
        *path, last = place
        inside = content
        for key in path:
            inside = inside[key]
        inside[last] = value
        with pytest.raises(UnreadableHolders):
            read_holders(content, _TODAY)

    def test_what_a_newer_iris_added_is_left_aside(self) -> None:
        content: Any = write_holders(holder_book()) | {"nouveau": 1}
        content["companies"][APPLE]["nouveau"] = 1
        assert read_holders(content, _TODAY) == holder_book()

    def test_a_newer_file_asks_for_an_update(self) -> None:
        with pytest.raises(NewerVersion):
            read_holders(write_holders(holder_book()) | {"version": 2}, _TODAY)
