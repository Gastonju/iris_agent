"""Tests de la publication : rien d'abîmé en ligne, jamais, même si tout s'arrête en route."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.use_cases.find_splits import SplitEvidence
from scripts.market_data import __main__ as job
from scripts.market_data import (
    american_accounts,
    american_prices,
    american_results,
    datasets,
    euronext_prices,
    french_accounts,
    legacy,
    manifest,
    release,
    sec,
    sources,
    sparcero_prices,
    web,
)
from scripts.market_data.american_accounts import AmericanAccounts
from scripts.market_data.american_prices import AmericanPrices, ReferencePrice
from scripts.market_data.american_results import ReleaseDay
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import InvalidDataset, check_dataset, family_of
from scripts.market_data.manifest import ManifestError, files_of, read_manifest
from scripts.market_data.publish import (
    write_accounts,
    write_american_tickers,
    write_price_jumps,
    write_prices,
    write_quarters,
)
from scripts.market_data.release import ReleaseError
from scripts.market_data.run_report import SourceReport, Status, overall_status

_TOTAL, _APPLE = "FR0000120271", "US0378331005"
_DAY = date(2026, 12, 23)
_WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "market-data.yml"


def _price(close: float = 50.0, isin: str = _TOTAL, day: date = _DAY) -> DailyPrice:
    return DailyPrice(isin, day, close, "EUR", "XPAR", 1_000)


def _reports(**changes: SourceReport) -> dict[str, SourceReport]:
    return {source.name: SourceReport() for source in sources.SOURCES} | changes


def _csv(path: Path, *lines: str) -> Path:
    path.write_bytes(gzip.compress("\n".join(lines).encode()))
    return path


_HEADER = ",".join(datasets.SEC_REFERENCE_PRICES.columns)
_LINE = "CMP,2026-11-16,6.5,sec_reference_prices,sec_reference"


class TestDatasetCheck:
    """Un fichier est relu en entier avant d'être publié."""

    def _check(self, path: Path) -> datasets.Content:
        family = family_of(path.name)
        assert family is not None
        return check_dataset(path, family)

    def test_good_table(self, tmp_path: Path) -> None:
        name = "sec-ftd-prices-2026-11b.csv.gz"
        second = _LINE.replace("11-16", "11-20")
        content = self._check(_csv(tmp_path / name, _HEADER, second, _LINE))
        assert (content.records, content.first_day, content.last_day) == (
            2,
            "2026-11-16",
            "2026-11-20",
        )

    @pytest.mark.parametrize(
        ("lines", "reason"),
        [
            ((_HEADER,), "vide"),
            (("ticker,day,close", _LINE), "colonnes"),
            ((_HEADER, _LINE.replace("6.5", "nan")), "impossible"),
            ((_HEADER, _LINE.replace("6.5", "inf")), "impossible"),
            ((_HEADER, _LINE.replace("6.5", "0")), "impossible"),
            ((_HEADER, _LINE.replace("6.5", "-1")), "impossible"),
            ((_HEADER, _LINE.replace("6.5", "")), "illisible"),
            ((_HEADER, _LINE.replace("2026-11-16", "16/11/2026")), "date"),
            ((_HEADER, "CMP,2026-11-16"), "illisible"),
            ((_HEADER, _LINE + ",6"), "illisible"),
        ],
    )
    def test_wrong_table(self, tmp_path: Path, lines: tuple[str, ...], reason: str) -> None:
        with pytest.raises(InvalidDataset, match=reason):
            self._check(_csv(tmp_path / "sec-ftd-prices-2026-11b.csv.gz", *lines))

    @pytest.mark.parametrize("text", ["{}", "[]", "null", "{", '{"a": NaN}', '{"a": Infinity}'])
    def test_wrong_json(self, tmp_path: Path, text: str) -> None:
        with pytest.raises(InvalidDataset):
            self._check(_csv(tmp_path / "accounts.json.gz", text))

    @pytest.mark.parametrize("content", [b"", b"<html>", gzip.compress(b"abc" * 99)[:-9]])
    def test_broken_file(self, tmp_path: Path, content: bytes) -> None:
        path = tmp_path / "accounts.json.gz"
        path.write_bytes(content)
        with pytest.raises(InvalidDataset, match="illisible"):
            self._check(path)

    @pytest.mark.parametrize(
        "name",
        ["accounts.json.gz.part", "names.txt", "prices-2026-12-23.csv.gz", "manifest.json", "x"],
    )
    def test_other_files_are_never_published(self, name: str) -> None:
        assert family_of(name) is None

    def test_every_family_recognises_its_own_files_only(self) -> None:
        for family in datasets.FAMILIES:
            name = family.file_name("2026-12")
            assert family_of(name) is family


class TestContent:
    """Ce que les fichiers disent, au-delà des chiffres."""

    def _periods(self, path: Path) -> list[dict[str, Any]]:
        (company,) = json.loads(gzip.decompress(path.read_bytes())).values()
        assert (company["standard"], company["scope"]) == ("us-gaap", "consolidated")
        self.tags = company["tags"]
        return company["periods"]  # type: ignore[no-any-return]

    def _report(self) -> CompanyReport:
        whole = (date(2025, 1, 1), date(2025, 12, 31))
        part = (date(2025, 1, 1), date(2025, 9, 30))
        last = FiscalPeriod(
            date(2025, 10, 1),
            date(2025, 12, 31),
            {Figure.NET_INCOME: 4, Figure.ASSETS: 9},
            {
                Figure.NET_INCOME: Origin("ProfitLoss", whole, part, verified=True, restated=True),
                Figure.ASSETS: Origin("Assets"),
            },
            {Figure.REVENUE: Rejection.SCOPE_CHANGED},
        )
        before = FiscalPeriod(
            date(2025, 7, 1),
            date(2025, 9, 30),
            {Figure.NET_INCOME: 3},
            {Figure.NET_INCOME: Origin("NetIncomeLoss")},
        )
        accounts = CompanyAccounts("USD", (last, before), "us-gaap")
        return CompanyReport("1", "Société", date(2026, 2, 1), "https://a.fr", accounts)

    def test_quarter_says_what_was_computed_corrected_or_refused(self, tmp_path: Path) -> None:
        last, before = self._periods(write_quarters([self._report()], tmp_path / "q.json.gz"))
        assert last["derived"] == [
            {
                "whole": ["2025-01-01", "2025-12-31"],
                "minus": ["2025-01-01", "2025-09-30"],
                "figures": ["net_income"],
                "verified": ["net_income"],
            }
        ]
        assert last["restated"] == ["net_income"]
        assert last["rejected"] == {"revenue": "scope_changed_between_reports"}
        assert self.tags == {"net_income": "ProfitLoss", "assets": "Assets"}
        # Rien à signaler : le chiffre est publié tel quel, sous une autre étiquette.
        assert before == {
            "start": "2025-07-01",
            "end": "2025-09-30",
            "figures": {"net_income": 3},
            "tags": {"net_income": "NetIncomeLoss"},
        }

    def test_older_years_are_given_for_comparison(self, tmp_path: Path) -> None:
        latest, before = self._periods(write_accounts([self._report()], tmp_path / "a.json.gz"))
        assert "comparative" not in latest
        assert before["comparative"] is True

    def test_verdict_of_a_jump_can_change_with_a_new_proof(self, tmp_path: Path) -> None:
        days = date(2026, 11, 16), date(2026, 11, 17)
        old = PriceJump(date(2026, 1, 5), date(2026, 1, 6), Verdict.MARKET_MOVE)
        write_price_jumps({"CMP": ("1", [old, PriceJump(*days, Verdict.UNKNOWN)])}, tmp_path)
        proof = PriceJump(*days, Verdict.SPLIT, 10.0, "declared_ratio")
        path = write_price_jumps({"CMP": ("1", [proof])}, tmp_path)
        assert gzip.decompress(path.read_bytes()).decode().splitlines()[1:] == [
            "CMP,1,2026-01-05,2026-01-06,market_move,1.0,",
            "CMP,1,2026-11-16,2026-11-17,split,10.0,declared_ratio",
        ]
        assert check_dataset(path, datasets.AMERICAN_JUMPS).records == 2

    def test_security_keeps_its_identity_when_its_ticker_changes(self, tmp_path: Path) -> None:
        write_american_tickers({_APPLE: ("OLD", "320193")}, date(2026, 12, 1), tmp_path)
        same = write_american_tickers({_APPLE: ("OLD", "320193")}, date(2026, 12, 5), tmp_path)
        first = same.read_bytes()
        path = write_american_tickers({}, date(2026, 12, 6), tmp_path)
        assert path.read_bytes() == first
        path = write_american_tickers({_APPLE: ("NEW", "320193")}, date(2026, 12, 9), tmp_path)
        assert gzip.decompress(path.read_bytes()).decode().splitlines()[1:] == [
            f"{_APPLE},NEW,320193,2026-12-09,",
            f"{_APPLE},OLD,320193,2026-12-01,2026-12-09",
        ]


class _GitHub:
    """Fausse version GitHub, qui peut couper la ligne après un certain nombre d'écritures."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[int, bytes, str]] = {}
        self.exists = False
        self.writes = 0
        self.cut_after: int | None = None

    def __call__(self, *arguments: str) -> str:
        match arguments:
            case ("api", address, "--jq", ".id") if address.endswith("/tags/market-data"):
                if not self.exists:
                    raise ReleaseError("gh: Not Found (HTTP 404)")
                return "7\n"
            case ("api", "--paginate", address, *_):
                assert "/releases/7/assets" in address
                rows = [
                    {"id": number, "name": name, "size": len(content), "state": state}
                    for name, (number, content, state) in self.files.items()
                ]
                return "\n".join(map(json.dumps, rows))
            case ("api", "--method", "DELETE", address):
                number = int(address.rsplit("/", 1)[1])
                (name,) = [name for name, row in self.files.items() if row[0] == number]
                self._write(lambda: self.files.pop(name))
            case ("release", "create", "market-data", *_):
                self._write(lambda: setattr(self, "exists", True))
            case ("release", "upload", "market-data", *names):
                for path in (Path(name) for name in names if name != "--clobber"):
                    if path.name in self.files:
                        assert "--clobber" in names, f"{path.name} existe déjà"
                        self._write(lambda name=path.name: self.files.pop(name))
                    content = path.read_bytes()
                    self._write(lambda p=path, c=content: self.put(p.name, c))
            case ("release", "download", "market-data", "--dir", folder, "--clobber", *names):
                for name in names[1::2]:
                    (Path(folder) / name).write_bytes(self.files[name][1])
            case _:
                raise AssertionError(arguments)
        return ""

    def put(self, name: str, content: bytes, state: str = "uploaded") -> None:
        self.files[name] = (
            1 + max((row[0] for row in self.files.values()), default=0),
            content,
            state,
        )

    def _write(self, action: Callable[[], Any]) -> None:
        if self.cut_after is not None and self.writes >= self.cut_after:
            raise ReleaseError("coupure")
        self.writes += 1
        action()

    def read_as_the_app(self) -> dict[str, Any]:
        """Lit l'édition en service comme le fera l'application, et vérifie chaque fichier."""
        name = "manifest.json"
        if name not in self.files:
            name = max(name for name in self.files if name.startswith("manifest-"))
        found: dict[str, Any] = json.loads(self.files[name][1])
        for file_name, entry in files_of(found).items():
            _, content, state = self.files[file_name]
            assert state == "uploaded"
            assert hashlib.sha256(content).hexdigest() == entry["sha256"]
        return found


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> _GitHub:
    """Remplace l'outil `gh`."""
    fake = _GitHub()
    monkeypatch.setattr(release, "_gh", fake)
    return fake


def _prepare(directory: Path, generation: str, close: float, **reports: SourceReport) -> Path:
    """Prépare une édition par-dessus celle que contient ce dossier."""
    online = directory / "manifest.json"
    previous = read_manifest(online) if online.exists() else None
    write_prices([_price(close)], datasets.EURONEXT_PRICES, directory)
    staged, states = directory / "release", _reports(**reports)
    entries = manifest.stage(directory, staged, generation, states, previous)
    notice = directory / "NOTICE.txt"
    notice.write_text("Mentions", encoding="utf-8")
    manifest.write_manifest(staged, generation, entries, states, previous, {"notice": notice})
    return staged


def _night(folder: Path, number: int, close: float) -> Path:
    """Une nuit complète : reprendre l'édition en ligne, la compléter, la préparer."""
    directory = folder / f"night{number}"
    release.fetch(directory, date(2026, 12, 13))
    return _prepare(directory, f"202612{number:02d}T041700Z", close)


class TestManifest:
    """La liste des fichiers, avec leur empreinte."""

    def test_entry_describes_the_file(self, tmp_path: Path) -> None:
        staged = _prepare(tmp_path, "20261226T041700Z", 50)
        found = read_manifest(staged / "manifest.json")
        entry = found["datasets"]["prices-euronext-2026-12"]
        content = (staged / entry["file"]).read_bytes()
        assert re.fullmatch(r"prices-euronext-2026-12\.[0-9a-f]{12}\.csv\.gz", entry["file"])
        assert entry["sha256"] == hashlib.sha256(content).hexdigest()
        assert entry["bytes"] == len(content)
        assert (entry["records"], entry["last_day"]) == (1, "2026-12-23")
        assert (entry["source"], entry["validation"]) == ("euronext_prices", "valid")
        source = found["sources"]["euronext_prices"]
        assert (source["status"], source["price_kind"]) == ("success", "last_trade")
        assert "© 2026 Euronext" in source["attribution"]
        assert found["schema_version"] == manifest.SCHEMA_VERSION

    def test_unchanged_file_is_not_sent_again(self, tmp_path: Path) -> None:
        staged = _prepare(tmp_path, "20261226T041700Z", 50)
        first = read_manifest(staged / "manifest.json")
        (staged / "manifest.json").replace(tmp_path / "manifest.json")
        for path in staged.iterdir():
            path.unlink()
        second = read_manifest(_prepare(tmp_path, "20261227T041700Z", 50) / "manifest.json")
        assert second["datasets"] == first["datasets"]
        assert second["previous_generation"] == "20261226T041700Z"
        assert [path.name for path in staged.iterdir()] == ["manifest.json"]

    def test_wrong_or_shorter_file_leaves_the_previous_one(self, tmp_path: Path) -> None:
        name = "accounts-us.json.gz"
        _csv(tmp_path / name, json.dumps({str(n): 1 for n in range(100)}))
        staged = _prepare(tmp_path, "20261226T041700Z", 50)
        first = read_manifest(staged / "manifest.json")
        (staged / "manifest.json").replace(tmp_path / "manifest.json")
        for text in ("{", "{}", json.dumps({str(n): 1 for n in range(79)})):
            _csv(tmp_path / name, text)
            report = SourceReport()
            _prepare(tmp_path, "20261227T041700Z", 50, sec_accounts=report)
            second = read_manifest(staged / "manifest.json")
            assert second["datasets"]["accounts-us"] == first["datasets"]["accounts-us"]
            assert report.status is Status.PARTIAL
            assert second["quality"] == "partial_success"

    def test_source_with_unread_terms_is_never_published(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        unread = sources.Source("euronext_prices", "", "", "", None, "")
        family = datasets.Family(
            datasets.EURONEXT_PRICES.pattern, unread, datasets.EURONEXT_PRICES.columns
        )
        monkeypatch.setattr(manifest, "family_of", lambda name: family if "csv" in name else None)
        report = SourceReport()
        staged = _prepare(tmp_path, "20261226T041700Z", 50, euronext_prices=report)
        assert read_manifest(staged / "manifest.json")["datasets"] == {}
        assert "non vérifiées" in report.problems[0]

    def test_terms_of_every_source_were_read(self) -> None:
        licences = (Path(__file__).parent.parent / "DATA_LICENSES.md").read_text(encoding="utf-8")
        for source in sources.SOURCES:
            assert source.terms_checked is not None
            assert source.terms.startswith("https://")
            assert source.terms in licences
            assert source.name in licences

    @pytest.mark.parametrize(
        "change",
        [
            {"schema_version": 99},
            {"datasets": {"a": {"file": "../../a.0123456789ab.json", "sha256": "0", "bytes": 1}}},
            {"datasets": {"a": {"file": "a.json", "sha256": "0", "bytes": 1}}},
            {"datasets": {"a": {}}},
            {"documents": None},
        ],
        ids=["autre version", "autre dossier", "sans empreinte", "vide", "sans documents"],
    )
    def test_strange_manifest_is_refused(self, tmp_path: Path, change: dict[str, Any]) -> None:
        path = _prepare(tmp_path, "20261226T041700Z", 50) / "manifest.json"
        path.write_text(json.dumps(json.loads(path.read_bytes()) | change), encoding="utf-8")
        with pytest.raises(ManifestError):
            read_manifest(path)


class TestPublication:
    """Le manifeste change en dernier, et seulement si tout le reste est en ligne."""

    def test_two_nights(self, github: _GitHub, tmp_path: Path) -> None:
        release.publish(_night(tmp_path, 26, 50))
        first = github.read_as_the_app()
        release.publish(_night(tmp_path, 27, 51))
        second = github.read_as_the_app()
        assert second["previous_generation"] == first["generation"]
        assert second["datasets"] != first["datasets"]
        # L'édition d'avant reste entière, pour qui est en train de la lire.
        assert files_of(first).keys() <= github.files.keys()

    def test_line_cut_at_any_moment_never_breaks_the_reading(self, tmp_path: Path) -> None:
        for cut in range(12):
            fake = _GitHub()
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(release, "_gh", fake)
                folder = tmp_path / str(cut)
                release.publish(_night(folder, 26, 50))
                staged = _night(folder, 27, 51)
                fake.writes, fake.cut_after = 0, cut
                try:
                    release.publish(staged)
                    finished = True
                except ReleaseError:
                    finished = False
                seen = fake.read_as_the_app()["generation"]
                assert seen in ("20261226T041700Z", "20261227T041700Z")
                assert not finished or seen == "20261227T041700Z"
                # La nuit suivante repart de ce que l'application lisait, et réussit.
                fake.cut_after = None
                release.publish(_night(folder, 28, 52))
                last = fake.read_as_the_app()
                assert (last["generation"], last["previous_generation"]) == (
                    "20261228T041700Z",
                    seen,
                )
        assert finished

    def test_half_sent_file_is_sent_again(self, github: _GitHub, tmp_path: Path) -> None:
        staged = _night(tmp_path, 26, 50)
        (name,) = [path.name for path in staged.iterdir() if path.name.startswith("prices")]
        github.exists = True
        github.put(name, b"deb", "starter")
        release.publish(staged)
        github.read_as_the_app()

    def test_file_changed_after_its_check_is_refused(self, github: _GitHub, tmp_path: Path) -> None:
        staged = _night(tmp_path, 26, 50)
        (path,) = [path for path in staged.iterdir() if path.name.startswith("prices")]
        path.write_bytes(path.read_bytes()[:-1] + b"x")
        with pytest.raises(ManifestError, match="abîmé"):
            release.publish(staged)
        assert "manifest.json" not in github.files
        path.unlink()
        with pytest.raises(ManifestError, match="absent"):
            release.publish(staged)

    def test_other_edition_published_meanwhile_stops_this_one(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        slow = _night(tmp_path, 26, 50)
        release.publish(_night(tmp_path, 27, 51))
        with pytest.raises(ReleaseError, match="entre-temps"):
            release.publish(slow)
        assert github.read_as_the_app()["generation"] == "20261227T041700Z"

    def test_failed_night_publishes_nothing(self, github: _GitHub, tmp_path: Path) -> None:
        release.publish(_night(tmp_path, 26, 50))
        before = dict(github.files)
        (tmp_path / "empty").mkdir()
        with pytest.raises(ManifestError, match="illisible"):
            release.publish(tmp_path / "empty")
        assert github.files == before

    def test_old_editions_are_forgotten_but_nothing_else(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        github.exists = True
        github.put("prices-us-2026-11b.csv.gz", b"ancien fichier")
        for number in range(10, 20):
            release.publish(_night(tmp_path, number, 50 + number))
        archived = sorted(name for name in github.files if name.startswith("manifest-"))
        assert len(archived) == 7
        assert archived[-1] == "manifest-20261219T041700Z.json"
        assert sum(name.startswith("prices-euronext") for name in github.files) == 7
        assert "prices-us-2026-11b.csv.gz" in github.files
        github.read_as_the_app()

    def test_going_back_to_an_earlier_edition(self, github: _GitHub, tmp_path: Path) -> None:
        release.publish(_night(tmp_path, 26, 50))
        first = github.read_as_the_app()
        release.publish(_night(tmp_path, 27, 9_999))
        release.rollback("20261226T041700Z")
        assert github.read_as_the_app() == first
        # La nuit suivante repart de l'édition remise en service.
        release.publish(_night(tmp_path, 28, 51))
        assert github.read_as_the_app()["previous_generation"] == "20261226T041700Z"

    @pytest.mark.parametrize("name", ["20261201T041700Z", "../x", ""])
    def test_unknown_edition_changes_nothing(
        self, github: _GitHub, tmp_path: Path, name: str
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        before = dict(github.files)
        with pytest.raises(ReleaseError, match="introuvable"):
            release.rollback(name)
        assert github.files == before

    def test_online_file_that_changed_stops_the_night(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        (name,) = [name for name in github.files if name.startswith("prices")]
        github.put(name, b"autre chose")
        with pytest.raises(ManifestError, match="abîmé"):
            release.fetch(tmp_path / "next", date(2026, 12, 13))

    def test_github_down_is_not_taken_for_a_first_time(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def down(*_: str) -> str:
            raise ReleaseError("gh: Service Unavailable (HTTP 503)")

        monkeypatch.setattr(release, "_gh", down)
        with pytest.raises(ReleaseError, match="503"):
            release.fetch(tmp_path, date(2026, 12, 13))

    def test_only_the_months_read_again_are_brought_back(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        first = tmp_path / "first"
        first.mkdir()
        old = _price(40, day=date(2026, 10, 1))
        write_prices([old], datasets.EURONEXT_PRICES, first)
        release.publish(_prepare(first, "20261226T041700Z", 50))
        release.fetch(tmp_path / "next", date(2026, 12, 13))
        names = {path.name for path in (tmp_path / "next").iterdir()}
        assert names == {"manifest.json", "prices-euronext-2026-12.csv.gz"}
        # Octobre n'a pas été rapporté : il reste pourtant dans l'édition suivante.
        staged = _prepare(tmp_path / "next", "20261227T041700Z", 51)
        assert "prices-euronext-2026-10" in read_manifest(staged / "manifest.json")["datasets"]


class TestLegacy:
    """Les fichiers déposés avant le manifeste sont repris, sans être touchés."""

    def test_old_files_are_sorted_by_source_and_month(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        github.exists = True
        header = "isin,close,currency,venue,turnover"
        for day, close in (("2026-12-23", 50), ("2026-12-24", 51)):
            rows = f"{header}\n{_TOTAL},{close},EUR,XPAR,9000\n{_APPLE},321,EUR,XETR,500\n"
            github.put(f"prices-{day}.csv.gz", gzip.compress(rows.encode()))
            release_ = json.dumps([{"company": "1", "day": day}])
            github.put(f"results-us-{day}.json.gz", gzip.compress(release_.encode()))
        github.put("accounts.json.gz", gzip.compress(b'{"FR": {"source": "a"}}'))
        github.put("quarters-us.json.gz", gzip.compress(b"{}"))
        before = dict(github.files)
        release.fetch(tmp_path, date(2026, 12, 13))
        assert github.files == before
        assert {path.name for path in tmp_path.iterdir()} == {
            "accounts.json.gz",
            "prices-euronext-2026-12.csv.gz",
            "prices-sparcero-2026-12.csv.gz",
            "results-us-2026-12.json.gz",
        }
        for path in tmp_path.iterdir():
            family = family_of(path.name)
            assert family is not None
            check_dataset(path, family)
        ours = gzip.decompress((tmp_path / "prices-euronext-2026-12.csv.gz").read_bytes())
        assert ours.decode().count(_TOTAL) == 2
        assert _APPLE not in ours.decode()
        releases = json.loads(
            gzip.decompress((tmp_path / "results-us-2026-12.json.gz").read_bytes())
        )
        assert list(releases) == ["2026-12-23", "2026-12-24"]
        assert releases["2026-12-24"]["releases"] == [{"company": "1", "day": "2026-12-24"}]

    def test_new_names_are_not_old_ones(self) -> None:
        for name in ("prices-euronext-2026-12.csv.gz", "accounts.0123456789ab.json.gz"):
            assert not legacy.is_legacy(name)


def _accounts() -> CompanyAccounts:
    year = FiscalPeriod(date(2025, 1, 1), date(2025, 12, 31), {Figure.NET_INCOME: 7})
    return CompanyAccounts("EUR", (year,), "ifrs-full")


class TestJob:
    """Une source en panne se voit, sans effacer ce que l'autre a donné."""

    _REPORT = CompanyReport(_TOTAL, "Société", date(2026, 4, 1), "https://a.fr", _accounts())

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        directory: Path,
        *,
        down: tuple[str, ...] = (),
        contact: str = "iris@example.com",
        key: str = "cle",
        error: Exception | None = None,
    ) -> int:
        """Lance la nuit devant de fausses sources, dont certaines en panne."""

        def source(name: str, answer: Any) -> Callable[..., Any]:
            def read(*_: Any) -> Any:
                if name in down:
                    raise error or web.DownloadError("panne")
                return answer

            return read

        prices = AmericanPrices(
            {
                "2026-11b": [
                    ReferencePrice("CMP", date(2026, 11, 16), 65.0),
                    ReferencePrice("CMP", date(2026, 11, 17), 6.5),
                ]
            },
            {_APPLE: "CMP"},
        )
        proof = SplitEvidence([(date(2026, 12, 1), 10.0)])
        accounts = AmericanAccounts([self._REPORT], [self._REPORT], {1: proof})
        fresh = DailyPrice(_APPLE, _DAY, 321.0, "EUR", "XETR", 9_000)
        fakes = (
            (euronext_prices, "download_closing_prices", source("euronext", [_price()])),
            (french_accounts, "list_filings", source("france", [])),
            (french_accounts, "read_companies", source("france", [self._REPORT])),
            (sec, "download_companies", source("sec", {1: ("CMP",)})),
            (american_accounts, "download_accounts", source("accounts", accounts)),
            (american_prices, "download_prices", source("prices", prices)),
            (sparcero_prices, "download_prices", source("sparcero", [fresh])),
            (american_results, "download_releases", source("releases", [ReleaseDay(_DAY, ())])),
        )
        for module, name, fake in fakes:
            monkeypatch.setattr(module, name, fake)
        monkeypatch.setenv("SEC_CONTACT", contact)
        monkeypatch.setenv("SPARCERO_API_KEY", key)
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        monkeypatch.setattr("sys.argv", ["market_data", str(directory)])
        return job.main()

    @staticmethod
    def _states(directory: Path) -> dict[str, str]:
        found = read_manifest(directory / "release" / "manifest.json")
        return {name: source["status"] for name, source in found["sources"].items()}

    def test_complete_success(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        assert self._run(monkeypatch, tmp_path) == 0
        found = read_manifest(tmp_path / "release" / "manifest.json")
        assert set(self._states(tmp_path).values()) == {"success"}
        assert set(found["datasets"]) == {
            "accounts",
            "accounts-us",
            "price-jumps-us",
            "prices-euronext-2026-12",
            "prices-sparcero-2026-12",
            "quarters-us",
            "results-us-2026-12",
            "sec-ftd-prices-2026-11b",
            "tickers-us",
        }
        for name, entry in files_of(found).items():
            manifest.check_file(tmp_path / "release" / name, entry)
        quality = json.loads((tmp_path / "quality.json").read_bytes())
        assert quality["status"] == found["quality"] == "success"
        assert quality["sources"]["sec_reference_prices"]["coverage"]["jumps_split"] == 1
        assert quality["resources"]["monthly_cost_eur"] == 0
        assert quality["resources"]["generated_bytes"] > 0
        notice = (tmp_path / "NOTICE.txt").read_text(encoding="utf-8")
        assert "© 2026 Euronext N.V." in notice or "Euronext N.V." in notice
        assert "Market data by Sparcero." in notice
        assert "{" not in notice

    @pytest.mark.parametrize(
        ("down", "failed", "skipped"),
        [
            (("euronext",), {"euronext_prices"}, set()),
            (("france",), {"french_accounts"}, set()),
            (("accounts",), {"sec_accounts"}, set()),
            (("prices",), {"sec_reference_prices"}, {"sparcero_prices"}),
            (("sparcero",), {"sparcero_prices"}, set()),
            (("releases",), {"sec_releases"}, set()),
            (
                ("sec", "france"),
                {"french_accounts", "sec_accounts", "sec_reference_prices", "sec_releases"},
                {"sparcero_prices"},
            ),
        ],
        ids=lambda value: "+".join(value) if isinstance(value, tuple) else "",
    )
    def test_sources_down(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        down: tuple[str, ...],
        failed: set[str],
        skipped: set[str],
    ) -> None:
        assert self._run(monkeypatch, tmp_path, down=down) == job.INCOMPLETE
        states = self._states(tmp_path)
        assert {name for name, state in states.items() if state == "failed"} == failed
        assert {name for name, state in states.items() if state == "skipped"} == skipped
        assert set(states.values()) >= {"success", "failed"}

    def test_failed_source_keeps_its_files_of_the_night_before(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._run(monkeypatch, tmp_path / "a")
        before = read_manifest(tmp_path / "a" / "release" / "manifest.json")
        # La nuit suivante ne rapporte que le manifeste : tout le reste est en panne.
        (tmp_path / "b").mkdir()
        (tmp_path / "a" / "release" / "manifest.json").replace(tmp_path / "b" / "manifest.json")
        self._run(monkeypatch, tmp_path / "b", down=("france", "sec"))
        after = read_manifest(tmp_path / "b" / "release" / "manifest.json")
        assert after["datasets"] == before["datasets"]
        assert after["sources"]["sec_accounts"]["last_update"] == before["generation"]
        assert after["sources"]["euronext_prices"]["last_update"] == after["generation"]

    def test_everything_down_publishes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        assert self._run(monkeypatch, tmp_path, down=("euronext", "france", "sec")) == 1
        assert not (tmp_path / "release" / "manifest.json").exists()

    def test_unexpected_crash_publishes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._run(monkeypatch, tmp_path)
        assert (tmp_path / "release" / "manifest.json").exists()
        with pytest.raises(ZeroDivisionError):
            self._run(monkeypatch, tmp_path, down=("releases",), error=ZeroDivisionError())
        # Même l'édition préparée juste avant dans ce dossier n'est plus publiable.
        assert not (tmp_path / "release" / "manifest.json").exists()

    @pytest.mark.parametrize(
        ("secrets", "reason", "names"),
        [
            (
                {"contact": ""},
                "secret SEC_CONTACT absent",
                {"sec_accounts", "sec_reference_prices", "sec_releases"},
            ),
            ({"key": ""}, "secret SPARCERO_API_KEY absent", {"sparcero_prices"}),
        ],
    )
    def test_missing_secret_is_named(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
        secrets: dict[str, str],
        reason: str,
        names: set[str],
    ) -> None:
        assert self._run(monkeypatch, tmp_path, **secrets) == job.INCOMPLETE  # type: ignore[arg-type]
        found = read_manifest(tmp_path / "release" / "manifest.json")["sources"]
        assert {name for name, source in found.items() if source["problems"] == [reason]} == names
        assert reason in caplog.text

    def test_secrets_are_never_written(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("DEBUG")
        self._run(monkeypatch, tmp_path, contact="adresse@secrete.fr", key="cle-tres-secrete")
        written = b"".join(
            gzip.decompress(content) if path.suffix == ".gz" else content
            for path in tmp_path.rglob("*")
            if path.is_file()
            for content in [path.read_bytes()]
        )
        for secret in ("adresse@secrete.fr", "cle-tres-secrete"):
            assert secret.encode() not in written
            assert secret not in caplog.text

    def test_unreadable_online_manifest_stops_everything(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
        assert self._run(monkeypatch, tmp_path) == 1
        assert not (tmp_path / "release" / "manifest.json").exists()


def test_status_of_the_whole_night() -> None:
    good, partial, failed, skipped = (SourceReport() for _ in range(4))
    partial.miss("un fichier")
    failed.fail("panne")
    skipped.skip("rien à lire")
    assert overall_status({"a": good}) is Status.SUCCESS
    assert overall_status({"a": good, "b": failed}) is Status.PARTIAL
    assert overall_status({"a": partial}) is Status.PARTIAL
    assert overall_status({"a": failed, "b": skipped}) is Status.FAILED


class TestWorkflow:
    """Le fichier de GitHub sépare celui qui lit les sources de celui qui publie."""

    def test_actions_are_pinned_to_an_exact_version(self) -> None:
        used = re.findall(r"uses: *(\S+)", _WORKFLOW.read_text(encoding="utf-8"))
        assert used
        assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action) for action in used)

    def test_only_publication_can_write_and_it_never_sees_the_secrets(self) -> None:
        text = _WORKFLOW.read_text(encoding="utf-8")
        top, jobs = text.split("\njobs:\n")
        parts = re.split(r"\n  (?=[a-z]+:\n)", "\n" + jobs)[1:]
        by_name = {part.partition(":")[0]: part for part in parts}
        assert set(by_name) == {"prepare", "publish", "rollback", "verdict"}
        assert "contents: read" in top
        assert "contents: write" not in top + by_name["prepare"] + by_name["verdict"]
        for name in ("publish", "rollback", "verdict"):
            assert "secrets." not in by_name[name]
        assert "secrets.SEC_CONTACT" in by_name["prepare"]
