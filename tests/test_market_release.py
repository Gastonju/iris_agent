"""Tests de la publication : rien d'abîmé en ligne, jamais, même si tout s'arrête en route."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_histories import write_histories
from modules.portfolio.adapters.published_ideas import write_books
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.entities.idea import Listing
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory
from modules.portfolio.entities.quote import ShareKind
from modules.portfolio.entities.security import Income, Security, SecurityKind
from modules.portfolio.use_cases.find_splits import SplitEvidence
from scripts.market_data import __main__ as job
from scripts.market_data import (
    american_accounts,
    american_companies,
    american_events,
    american_prices,
    american_results,
    big_holders,
    company_files,
    datasets,
    ecb_rates,
    economy,
    euronext_prices,
    european_startups,
    french_accounts,
    fund_contents,
    futures_positions,
    gas_storage,
    histories,
    ideas,
    index_funds,
    insiders,
    legacy,
    listed_securities,
    living_costs,
    manifest,
    news,
    oil_storage,
    press,
    private_raises,
    release,
    sec,
    sources,
    sparcero_etfs,
    sparcero_prices,
    state_rates,
    stock_debuts,
    taiwan_sales,
    trends,
    web,
    world_companies,
    young_companies,
)
from scripts.market_data.american_accounts import AmericanAccounts
from scripts.market_data.american_companies import CompanyProfile
from scripts.market_data.american_prices import AmericanPrices, ReferencePrice
from scripts.market_data.american_results import ReleaseDay
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import InvalidDataset, check_dataset, family_of
from scripts.market_data.manifest import ManifestError, files_of, read_manifest
from scripts.market_data.private_raises import Raises
from scripts.market_data.publish import (
    write_accounts,
    write_american_tickers,
    write_json,
    write_price_jumps,
    write_prices,
    write_quarters,
    write_taiwan_sales,
)
from scripts.market_data.release import ReleaseError
from scripts.market_data.run_report import SourceReport, Status, overall_status
from scripts.market_data.sources import Licence
from scripts.market_data.stock_debuts import Registers
from scripts.market_data.taiwan_sales import MonthlySales
from tests._economy import euro_rates
from tests._economy import rates as dollar_rates
from tests._ideas import book, first_version, tracked
from tests._market_samples import american_quarters, american_years, french_years, release_row
from tests._young import DEBUT, aided, arrival, raised

_TOTAL, _APPLE = "FR0000120271", "US0378331005"
_DAY = date(2026, 12, 23)
_IDEAS_AND_THEIR_OWN_SOURCES = {"sparcero_accounts", "sec_events", "ideas"}
_SHEETS_AND_FUNDS = {"company_directory", "index_funds"}
_IDEAS_AND_SHEETS = {*_IDEAS_AND_THEIR_OWN_SOURCES, *_SHEETS_AND_FUNDS}
_ETF = Security("LU1681048804", "Amundi S&P 500 UCITS ETF", SecurityKind.FUND, Income.KEPT, 9)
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
        return check_dataset(path, family, _DAY)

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

    @pytest.mark.parametrize(
        "content",
        [b"", b"<html>", gzip.compress(b"abc" * 99)[:-9]],
        ids=["vide", "page web", "coupé"],
    )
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
            name = family.file_name("28" if family is datasets.COMPANY_GROUPS else "2026-12")
            assert family_of(name) is family
        assert family_of("accounts-us-2026-12.json.gz") is None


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
        assert check_dataset(path, datasets.AMERICAN_JUMPS, _DAY).records == 2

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
    """Fausse version GitHub, qui peut couper la ligne après un certain nombre d'écritures.

    Un envoi coupé peut y laisser un reste : le nom est pris, mais le contenu est illisible.
    `before_upload` se lance juste avant le prochain envoi, comme le ferait un autre programme.
    """

    def __init__(self) -> None:
        self.files: dict[str, tuple[int, bytes, str]] = {}
        self.exists = False
        self.writes = 0
        self.cut_after: int | None = None
        self.leaves_a_rest = False
        self.before_upload: Callable[[], None] | None = None
        self.sent: list[str] = []
        self.downloaded: list[str] = []
        self.deleted: list[str] = []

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
                self.deleted.append(name)
            case ("release", "create", "market-data", *_):
                self._write(lambda: setattr(self, "exists", True))
            case ("release", "upload", "market-data", *names):
                if action := self.before_upload:
                    self.before_upload = None
                    action()
                for path in (Path(name) for name in names if name != "--clobber"):
                    if path.name in self.files:
                        assert "--clobber" in names, f"{path.name} existe déjà"
                        self._write(lambda name=path.name: self.files.pop(name))
                    self._send(path.name, path.read_bytes())
            case ("release", "download", "market-data", "--dir", folder, "--clobber", *names):
                for name in names[1::2]:
                    if name not in self.files or self.files[name][2] != "uploaded":
                        raise ReleaseError("no assets match the file pattern")
                    (Path(folder) / name).write_bytes(self.files[name][1])
                    self.downloaded.append(name)
            case _:
                raise AssertionError(arguments)
        return ""

    def put(self, name: str, content: bytes, state: str = "uploaded") -> None:
        self.files[name] = (
            1 + max((row[0] for row in self.files.values()), default=0),
            content,
            state,
        )

    def _send(self, name: str, content: bytes) -> None:
        try:
            self._write(lambda: self.put(name, content))
        except ReleaseError:
            if self.leaves_a_rest:
                self.put(name, content[:9], "starter")
            raise
        self.sent.append(name)

    def _write(self, action: Callable[[], Any]) -> None:
        if self.cut_after is not None and self.writes >= self.cut_after:
            raise ReleaseError("coupure")
        self.writes += 1
        action()

    def read_as_the_app(self) -> dict[str, Any]:
        """Lit l'édition en service comme le fera l'application, et vérifie chaque fichier."""
        whole = {name for name, (_, _, state) in self.files.items() if state == "uploaded"}
        name = "manifest.json"
        if name not in whole:
            name = max(name for name in whole if name.startswith("manifest-"))
        return self.read_edition(name)

    def read_edition(self, manifest_name: str) -> dict[str, Any]:
        """Lit une édition, et vérifie que chacun de ses fichiers est là et entier."""
        found: dict[str, Any] = json.loads(self.files[manifest_name][1])
        for file_name, entry in files_of(found).items():
            _, content, state = self.files[file_name]
            assert state == "uploaded"
            assert hashlib.sha256(content).hexdigest() == entry["sha256"]
        return found

    def kept(self) -> list[str]:
        """Éditions gardées, de la plus ancienne à la plus récente, vérifiées en entier."""
        names = sorted(name for name in self.files if name.startswith("manifest-"))
        return [str(self.read_edition(name)["generation"]) for name in names]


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


def _go_back(number: int, after: int, **options: bool) -> str:
    """Remet en service l'édition de ce jour, à midi le jour de la dernière nuit."""
    noon = datetime(2026, 12, after, 12, tzinfo=UTC)
    release.rollback(f"202612{number:02d}T041700Z", noon, **options)
    return f"202612{after:02d}T120000Z"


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
        write_accounts(map(american_years, map(str, range(1, 101))), tmp_path / name)
        staged = _prepare(tmp_path, "20261226T041700Z", 50)
        first = read_manifest(staged / "manifest.json")
        (staged / "manifest.json").replace(tmp_path / "manifest.json")
        few = [str(n) for n in range(1, 80)]
        for write in (
            lambda path: _csv(path, "{"),
            lambda path: _csv(path, "{}"),
            lambda path: _csv(path, json.dumps({str(n): 1 for n in range(100)})),
            lambda path: path.unlink() or write_accounts(map(american_years, few), path),
        ):
            write(tmp_path / name)
            report = SourceReport()
            _prepare(tmp_path, "20261227T041700Z", 50, sec_accounts=report)
            second = read_manifest(staged / "manifest.json")
            assert second["datasets"]["accounts-us"] == first["datasets"]["accounts-us"]
            assert report.status is Status.PARTIAL
            assert second["quality"] == "partial_success"

    def test_a_slow_loss_is_seen_too(self, tmp_path: Path) -> None:
        name, online = "accounts-us.json.gz", tmp_path / "manifest.json"
        count, statuses = 100, []
        for day in range(1, 15):
            (tmp_path / name).unlink(missing_ok=True)
            write_accounts(map(american_years, map(str, range(1, count + 1))), tmp_path / name)
            report = SourceReport()
            staged = _prepare(tmp_path, f"202612{day:02d}T041700Z", 50, sec_accounts=report)
            (staged / "manifest.json").replace(online)
            statuses.append(report.status)
            # Chaque nuit, un peu moins d'un cinquième de moins que la veille.
            count = count * 81 // 100
        assert statuses[:3] == [Status.SUCCESS, Status.SUCCESS, Status.PARTIAL]
        assert set(statuses[2:]) == {Status.PARTIAL}
        entry = read_manifest(online)["datasets"]["accounts-us"]
        assert (entry["records"], entry["recent_records"]) == (81, [81, 100])

    def test_only_recent_editions_say_how_long_a_file_was(self, tmp_path: Path) -> None:
        online = tmp_path / "manifest.json"
        name = "accounts-us.json.gz"
        counts = (100, 85, 86, 85, 86, 85, 86, 85, 75)
        for day, count in enumerate(counts, start=1):
            (tmp_path / name).unlink(missing_ok=True)
            write_accounts(map(american_years, map(str, range(1, count + 1))), tmp_path / name)
            report = SourceReport()
            staged = _prepare(tmp_path, f"202612{day:02d}T041700Z", 50, sec_accounts=report)
            assert report.status is Status.SUCCESS
            (staged / "manifest.json").replace(online)
        found = read_manifest(online)["datasets"]["accounts-us"]["recent_records"]
        assert found == [75, 85, 86, 85, 86, 85, 86]

    def test_ideas_of_an_older_form_are_replaced_and_none_is_ever_lost(
        self, tmp_path: Path
    ) -> None:
        """Une forme nouvelle, avec moins de rubriques, était prise pour un fichier amputé."""
        path = tmp_path / datasets.IDEAS.file_name()
        many = book(tracked=tuple(tracked(str(number)) for number in range(1, 11)))

        def night(day: int, content: Mapping[str, Any]) -> tuple[dict[str, Any], Status]:
            write_json(path, content)
            report = SourceReport()
            staged = _prepare(tmp_path, f"202612{day}T041700Z", 50, ideas=report)
            found = read_manifest(staged / "manifest.json")
            (staged / "manifest.json").replace(tmp_path / "manifest.json")
            return found["datasets"]["ideas"], report.status

        old = night(26, first_version(many))[0]
        # L'édition en ligne le 26 décembre 2026 comptait les six rubriques du fichier.
        online = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
        assert online["datasets"]["ideas"]["records"] == 10
        online["datasets"]["ideas"]["records"] = 6
        del online["datasets"]["ideas"]["recent_records"]
        (tmp_path / "manifest.json").write_text(json.dumps(online), encoding="utf-8")

        both = {Currency.EURO: many, Currency.DOLLAR: many}
        new, status = night(27, write_books(both))
        assert (new["records"], status) == (20, Status.SUCCESS)
        assert new["sha256"] != old["sha256"]
        shorter = {Currency.EURO: many, Currency.DOLLAR: book()}
        assert night(28, write_books(shorter)) == (new, Status.PARTIAL)


def _altered(*path: str, value: Any = None) -> Callable[[dict[str, Any]], None]:
    """Change une valeur d'un manifeste, ou l'enlève si aucune n'est donnée."""

    def alter(found: dict[str, Any]) -> None:
        *parents, name = path
        for parent in parents:
            found = found[parent]
        if value is None:
            del found[name]
        else:
            found[name] = value

    return alter


def _rename_dataset(found: dict[str, Any]) -> None:
    found["datasets"]["accounts"] = found["datasets"].pop("prices-euronext-2026-12")


def _shorten_hash(found: dict[str, Any]) -> None:
    """Le début correspond encore au nom du fichier : seule la longueur est fausse."""
    entry = found["datasets"]["prices-euronext-2026-12"]
    entry["sha256"] = entry["sha256"][:-1]


def _repeat_file(found: dict[str, Any]) -> None:
    found["documents"]["again"] = found["documents"]["notice"]


_ENTRY = ("datasets", "prices-euronext-2026-12")
_OTHER_HASH = "0123456789ab" + "0" * 52
_MALFORMED = {
    "autre version": _altered("schema_version", value=99),
    "version vraie": _altered("schema_version", value=True),
    "version écrite": _altered("schema_version", value="1"),
    "sans édition": _altered("generation"),
    "édition impossible": _altered("generation", value="20261326T041700Z"),
    "édition mal écrite": _altered("generation", value="2026-12-26"),
    "édition piégée": _altered("generation", value="../../x"),
    "édition numérique": _altered("generation", value=20_261_226),
    "sans édition précédente": _altered("previous_generation"),
    "précédente mal écrite": _altered("previous_generation", value="hier"),
    "précédente à venir": _altered("previous_generation", value="20261227T041700Z"),
    "qualité inconnue": _altered("quality", value="perfect"),
    "sans source": _altered("sources"),
    "source inconnue": _altered("sources", "yahoo", value={"status": "success"}),
    "état inconnu": _altered("sources", "euronext_prices", "status", value="fine"),
    "sans documents": _altered("documents"),
    "données en liste": _altered("datasets", value=["a"]),
    "fichier vide": _altered(*_ENTRY, value={}),
    "autre dossier": _altered(*_ENTRY, "file", value="../../a.0123456789ab.csv.gz"),
    "autre disque": _altered(*_ENTRY, "file", value="C:a.0123456789ab.csv.gz"),
    "sans empreinte dans le nom": _altered(*_ENTRY, "file", value="prices-euronext-2026-12.csv.gz"),
    "programme": _altered(*_ENTRY, "file", value="prices-euronext-2026-12.0123456789ab.exe"),
    "document parmi les données": _altered(
        *_ENTRY, "file", value="prices-euronext-2026-12.0123456789ab.txt"
    ),
    "données parmi les documents": _altered(
        "documents", "notice", "file", value="NOTICE.0123456789ab.csv.gz"
    ),
    "sans empreinte": _altered(*_ENTRY, "sha256"),
    "empreinte courte": _shorten_hash,
    "empreinte en majuscules": _altered(*_ENTRY, "sha256", value="A" * 64),
    "empreinte d'un autre": _altered(*_ENTRY, "sha256", value=_OTHER_HASH),
    "taille nulle": _altered(*_ENTRY, "bytes", value=0),
    "taille négative": _altered(*_ENTRY, "bytes", value=-1),
    "taille à virgule": _altered(*_ENTRY, "bytes", value=10.5),
    "taille vraie": _altered(*_ENTRY, "bytes", value=True),
    "lignes négatives": _altered(*_ENTRY, "records", value=-1),
    "lignes écrites": _altered(*_ENTRY, "records", value="1"),
    "anciennes lignes écrites": _altered(*_ENTRY, "recent_records", value=[1, "1"]),
    "sans source du fichier": _altered(*_ENTRY, "source"),
    "source du fichier inconnue": _altered(*_ENTRY, "source", value="yahoo"),
    "non vérifié": _altered(*_ENTRY, "validation", value="unknown"),
    "jour impossible": _altered(*_ENTRY, "last_day", value="2026-13-01"),
    "changé dans le futur": _altered(*_ENTRY, "generation", value="20261227T041700Z"),
    "autre nom": _rename_dataset,
    "fichier cité deux fois": _repeat_file,
}


class TestMalformedManifest:
    """Un manifeste douteux est refusé avant de rien télécharger ni effacer d'après lui."""

    @staticmethod
    def _alter(content: bytes, name: str) -> bytes:
        found = json.loads(content)
        _MALFORMED[name](found)
        return json.dumps(found).encode()

    def test_untouched_one_is_accepted(self, tmp_path: Path) -> None:
        path = _prepare(tmp_path, "20261226T041700Z", 50) / "manifest.json"
        path.write_bytes(json.dumps(json.loads(path.read_bytes())).encode())
        assert read_manifest(path)["generation"] == "20261226T041700Z"

    @pytest.mark.parametrize("name", _MALFORMED)
    def test_strange_manifest_is_refused(self, tmp_path: Path, name: str) -> None:
        path = _prepare(tmp_path, "20261226T041700Z", 50) / "manifest.json"
        path.write_bytes(self._alter(path.read_bytes(), name))
        with pytest.raises(ManifestError):
            read_manifest(path)

    @pytest.mark.parametrize(
        "content",
        [b"", b"{", b"[]", b"null", b"\xff", b"[" * 99_999],
        ids=["rien", "coupé", "liste", "vide", "autre écriture", "sans fond"],
    )
    def test_unreadable_manifest_is_refused(self, tmp_path: Path, content: bytes) -> None:
        path = tmp_path / "manifest.json"
        path.write_bytes(content)
        with pytest.raises(ManifestError, match="illisible"):
            read_manifest(path)

    @pytest.mark.parametrize("name", _MALFORMED)
    def test_nothing_is_downloaded_sent_or_deleted_after_it(
        self, github: _GitHub, tmp_path: Path, name: str
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        staged = _night(tmp_path, 27, 51)
        github.put("manifest.json", self._alter(github.files["manifest.json"][1], name))
        before = dict(github.files)
        github.downloaded.clear()
        with pytest.raises(ManifestError):
            release.fetch(tmp_path / "next", date(2026, 12, 13))
        with pytest.raises(ManifestError):
            release.publish(staged)
        assert set(github.downloaded) == {"manifest.json"}
        assert github.files == before

    def test_archived_manifest_of_another_edition_is_refused(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        for number in (26, 27):
            release.publish(_night(tmp_path, number, 24 + number))
        _, content, _ = github.files["manifest-20261227T041700Z.json"]
        github.put("manifest-20261226T041700Z.json", content)
        before = dict(github.files)
        with pytest.raises(ManifestError, match="autre édition"):
            _go_back(26, after=27)
        assert github.files == before


class TestLicences:
    """Sans droit de redistribuer, vérifié et récent, rien ne part."""

    _FIRST, _SECOND = "20261226T041700Z", "20261227T041700Z"

    def _stage(
        self,
        monkeypatch: pytest.MonkeyPatch,
        directory: Path,
        generation: str,
        close: float,
        **changes: Any,
    ) -> dict[str, Any]:
        """Prépare une édition où la licence d'Euronext est celle-ci."""
        source = replace(sources.EURONEXT_PRICES, **changes)
        others = tuple(s for s in sources.SOURCES if s.name != source.name)
        family = replace(datasets.EURONEXT_PRICES, source=source)
        with monkeypatch.context() as patch:
            patch.setattr(manifest, "SOURCES", (source, *others))
            patch.setattr(
                manifest, "family_of", lambda name: family if family.part_of(name) else None
            )
            self.report = SourceReport()
            staged = _prepare(directory, generation, close, euronext_prices=self.report)
            return read_manifest(staged / "manifest.json")

    def test_uncertain_licence_publishes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        found = self._stage(monkeypatch, tmp_path, self._FIRST, 50, licence=Licence.UNCERTAIN)
        assert found["datasets"] == {}
        assert found["sources"]["euronext_prices"]["licence"] == "uncertain"
        assert self.report.status is Status.PARTIAL
        assert "non confirmé" in self.report.problems[0]
        assert not list((tmp_path / "release").glob("prices*"))

    @pytest.mark.parametrize(
        ("changes", "names"),
        [
            ({"licence": Licence.UNCERTAIN}, []),
            ({"checked": date(2026, 1, 1)}, ["prices-euronext-2026-12"]),
        ],
        ids=["devenue incertaine", "à relire"],
    )
    def test_licence_that_lapses_blocks_the_new_files(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        changes: dict[str, Any],
        names: list[str],
    ) -> None:
        first = self._stage(monkeypatch, tmp_path, self._FIRST, 50)
        (tmp_path / "release" / "manifest.json").replace(tmp_path / "manifest.json")
        second = self._stage(monkeypatch, tmp_path, self._SECOND, 51, **changes)
        assert list(second["datasets"]) == names
        assert all(first["datasets"][name] == second["datasets"][name] for name in names)
        assert len(self.report.problems) == 1

    def test_age_limit_is_counted_in_days_and_can_be_changed(self) -> None:
        source = replace(sources.EURONEXT_PRICES, checked=date(2026, 6, 1))
        assert source.refusal(date(2026, 11, 28), 180) == ""
        assert "181 jours" in source.refusal(date(2026, 11, 29), 180)
        assert source.refusal(date(2026, 11, 29), 181) == ""
        assert "31 jours" in source.refusal(date(2026, 7, 2), 30)

    @pytest.mark.parametrize(
        ("age", "left"),
        [(149, None), (150, 30), (166, 14), (177, 3), (180, 0), (181, None)],
    )
    def test_the_end_of_a_licence_is_announced_a_month_before(
        self, monkeypatch: pytest.MonkeyPatch, age: int, left: int | None
    ) -> None:
        source = replace(sources.EURONEXT_PRICES, checked=_DAY - timedelta(age))
        fresh = replace(sources.SEC_ACCOUNTS, checked=_DAY)
        monkeypatch.setattr(sources, "SOURCES", (source, fresh))
        found = sources.licences_to_read_soon(_DAY, sources.LICENCE_MAX_AGE_DAYS)
        assert found == ({} if left is None else {"euronext_prices": left})

    def test_age_limit_of_the_command_line_reaches_the_edition(self, tmp_path: Path) -> None:
        write_prices([_price()], datasets.EURONEXT_PRICES, tmp_path)
        states = _reports()
        entries = manifest.stage(
            tmp_path, tmp_path / "release", self._FIRST, states, None, licence_max_age=-1
        )
        assert entries == {}
        assert "à refaire" in states["euronext_prices"].problems[0]

    @pytest.mark.parametrize("source", sources.SOURCES, ids=lambda source: source.name)
    def test_each_source_has_its_own_evidence(self, source: sources.Source) -> None:
        page = Path(__file__).parent.parent / "DATA_LICENSES.md"
        licences = page.read_text(encoding="utf-8")
        (section,) = [
            part
            for part in licences.split("\n## ")
            if f"`{source.name}`" in part.partition("\n")[0]
        ]
        assert source.evidence in section
        assert source.checked.isoformat() in section
        assert f"`{source.licence}`" in section
        assert source.checked <= date.today()
        assert source.evidence.startswith("https://")
        # Une politique de confidentialité ne dit rien du droit de redistribuer.
        assert not re.search("privacy|confidentialit", source.evidence, re.I)

    def test_sources_of_paid_offers_are_the_verified_ones_only(self) -> None:
        assert {source.name for source in sources.SOURCES if source.free_use_only} == {
            "euronext_prices",
            "sparcero_prices",
            "sparcero_accounts",
            "sec_releases",
            "esma_securities",
            "ideas",
            "sparcero_etfs",
            "trends",
            "press",
            "news",
            "us_treasury",
            "bls",
            "eia",
            "eia_oil",
            "economy",
            "taiwan_sales",
            "histories",
            "company_directory",
            "index_funds",
            "cordis",
            "young_companies",
        }
        for licence in Licence:
            changed = replace(sources.SEC_ACCOUNTS, licence=licence)
            assert changed.free_use_only is (licence is not Licence.VERIFIED)

    def test_manifest_tells_the_application_what_it_may_do(self, tmp_path: Path) -> None:
        found = read_manifest(_prepare(tmp_path, self._FIRST, 50) / "manifest.json")["sources"]
        for source in sources.SOURCES:
            told = found[source.name]
            assert told["licence"] == source.licence
            assert told["licence_evidence"] == source.evidence
            assert told["licence_checked"] == source.checked.isoformat()
            assert told["free_use_only"] is source.free_use_only
        assert "not a complete daily price history" in found["sec_reference_prices"]["caveat"]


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

    @pytest.mark.parametrize("leaves_a_rest", [False, True], ids=["rien", "un reste"])
    def test_line_cut_at_any_moment_never_breaks_the_reading(
        self, tmp_path: Path, leaves_a_rest: bool
    ) -> None:
        for cut in range(12):
            fake = _GitHub()
            fake.leaves_a_rest = leaves_a_rest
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
                assert not [name for name, row in fake.files.items() if row[2] != "uploaded"]
                fake.kept()
        assert finished

    def test_first_publication_sends_the_manifest_last(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        assert not github.exists
        release.publish(_night(tmp_path, 26, 50))
        assert github.exists
        found = github.read_as_the_app()
        assert found["previous_generation"] is None
        assert github.sent[-2:] == ["manifest-20261226T041700Z.json", "manifest.json"]
        assert set(github.sent[:-2]) == files_of(found).keys()
        assert github.deleted == []

    def test_night_without_anything_new_only_changes_the_manifest(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        first = github.read_as_the_app()
        github.sent.clear()
        release.publish(_night(tmp_path, 27, 50))
        second = github.read_as_the_app()
        assert github.sent == ["manifest-20261227T041700Z.json", "manifest.json"]
        assert (second["datasets"], second["documents"]) == (first["datasets"], first["documents"])
        assert second["generation"] > first["generation"]
        assert github.kept() == ["20261226T041700Z", "20261227T041700Z"]

    @pytest.mark.parametrize("leaves_a_rest", [False, True], ids=["rien", "un reste"])
    @pytest.mark.parametrize("sent", ["prices", "manifest-", "manifest.json"])
    def test_interrupted_upload_is_repaired_the_next_night(
        self, github: _GitHub, tmp_path: Path, sent: str, leaves_a_rest: bool
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        staged = _night(tmp_path, 27, 51)
        github.leaves_a_rest = leaves_a_rest
        # Prix, puis manifeste archivé, puis l'ancien manifeste effacé et le nouveau envoyé.
        github.writes, github.cut_after = 0, {"prices": 0, "manifest-": 1, "manifest.json": 3}[sent]
        with pytest.raises(ReleaseError, match="coupure"):
            release.publish(staged)
        rests = [name for name, row in github.files.items() if row[2] != "uploaded"]
        assert len(rests) == leaves_a_rest
        assert all(name.startswith(sent) for name in rests)
        seen = github.read_as_the_app()["generation"]
        assert seen == ("20261227T041700Z" if sent == "manifest.json" else "20261226T041700Z")
        github.cut_after = None
        release.publish(_night(tmp_path, 28, 52))
        assert github.read_as_the_app()["previous_generation"] == seen
        assert {row[2] for row in github.files.values()} == {"uploaded"}
        assert "20261226T041700Z" in github.kept()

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

    def test_edition_published_during_the_upload_wins(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        release.publish(_night(tmp_path, 25, 49))
        slow, fast = _night(tmp_path, 26, 50), _night(tmp_path, 27, 51)
        # L'autre passe en entier, ménage compris, pendant que celle-ci envoie ses fichiers.
        github.before_upload = lambda: release.publish(fast)
        with pytest.raises(ReleaseError, match="entre-temps"):
            release.publish(slow)
        assert github.read_as_the_app()["generation"] == "20261227T041700Z"
        assert github.kept() == ["20261225T041700Z", "20261227T041700Z"]
        # Les fichiers de l'édition refusée partent au prochain ménage.
        release.publish(_night(tmp_path, 28, 52))
        assert len([name for name in github.files if name.startswith("prices")]) == 3

    def test_rollback_during_the_upload_wins(self, github: _GitHub, tmp_path: Path) -> None:
        for number in (25, 26):
            release.publish(_night(tmp_path, number, number))
        staged = _night(tmp_path, 27, 51)
        github.before_upload = lambda: _go_back(25, after=26)
        with pytest.raises(ReleaseError, match="entre-temps"):
            release.publish(staged)
        found = github.read_as_the_app()
        assert found["generation"] == "20261226T120000Z"
        assert (
            found["datasets"] == github.read_edition("manifest-20261225T041700Z.json")["datasets"]
        )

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
        # Chacune des sept éditions gardées peut vraiment être remise en service.
        assert len(github.kept()) == 7
        for number in range(13, 20):
            before = dict(github.files)
            _go_back(number, after=20)
            wanted = github.read_edition(f"manifest-202612{number}T041700Z.json")
            assert github.read_as_the_app()["datasets"] == wanted["datasets"]
            github.files = before

    def test_cleaning_after_a_rollback_keeps_what_the_active_edition_uses(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        for number in range(10, 17):
            release.publish(_night(tmp_path, number, 50 + number))
        oldest = github.kept()[0]
        again = _go_back(10, after=16)
        # La nuit suivante reprend les prix de la plus ancienne, que plus aucune autre ne cite.
        release.publish(_night(tmp_path, 17, 60))
        active = github.read_as_the_app()
        assert active["previous_generation"] == again
        assert oldest not in github.kept()
        assert f"manifest-{oldest}.json" in github.deleted
        assert active["datasets"]["prices-euronext-2026-12"]["generation"] == oldest

    def test_failed_cleaning_does_not_fail_the_night(
        self, github: _GitHub, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        for number in range(10, 17):
            release.publish(_night(tmp_path, number, 50 + number))
        staged = _night(tmp_path, 17, 67)
        # Un fichier, deux manifestes : la ligne se coupe pendant le ménage qui suit.
        github.writes, github.cut_after = 0, 5
        release.publish(staged)
        assert "pas effacées" in caplog.text
        assert github.read_as_the_app()["generation"] == "20261217T041700Z"
        assert len(github.kept()) == 7
        github.cut_after = None
        release.publish(_night(tmp_path, 18, 68))
        assert len(github.kept()) == 7
        assert sum(name.startswith("prices-euronext") for name in github.files) == 7

    def test_doubtful_kept_manifest_stops_the_cleaning(
        self, github: _GitHub, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        for number in range(10, 17):
            release.publish(_night(tmp_path, number, 50 + number))
        github.put("manifest-20261214T041700Z.json", b"{}")
        github.deleted.clear()
        # On ne sait plus ce que cette édition cite : mieux vaut ne rien effacer du tout.
        release.publish(_night(tmp_path, 17, 67))
        assert github.deleted == []
        assert "pas effacées" in caplog.text
        github.read_as_the_app()

    def test_going_back_to_an_earlier_edition(self, github: _GitHub, tmp_path: Path) -> None:
        release.publish(_night(tmp_path, 26, 50))
        first = github.read_as_the_app()
        release.publish(_night(tmp_path, 27, 9_999))
        again = _go_back(26, after=27)
        found = github.read_as_the_app()
        assert (found["generation"], found["previous_generation"]) == (again, "20261227T041700Z")
        assert found["datasets"] == first["datasets"]
        assert found["documents"] == first["documents"]
        # Archivée d'abord, comme n'importe quelle nuit.
        assert github.sent[-2:] == [f"manifest-{again}.json", "manifest.json"]
        # La nuit suivante repart de l'édition remise en service.
        release.publish(_night(tmp_path, 28, 51))
        assert github.read_as_the_app()["previous_generation"] == again

    def _publish_ideas(self, folder: Path, number: int, count: int) -> None:
        """Une nuit dont le bilan public compte ces idées."""
        directory = folder / f"night{number}"
        release.fetch(directory, date(2026, 12, 13))
        path = directory / datasets.IDEAS.file_name()
        known = tuple(tracked(str(name)) for name in range(count))
        write_json(path, write_books({Currency.EURO: book(tracked=known)}))
        release.publish(_prepare(directory, f"202612{number}T041700Z", number))

    def _count_ideas(self, folder: Path, number: int) -> int:
        """Idées que la nuit de ce jour reprend de l'édition en ligne."""
        directory = folder / f"night{number}"
        release.fetch(directory, date(2026, 12, 13))
        found = json.loads(gzip.decompress((directory / "ideas.json.gz").read_bytes()))
        return sum(len(content["tracked"]) for content in found["books"].values())

    @pytest.mark.parametrize(("with_its_ideas", "kept"), [(False, 13), (True, 10)])
    def test_no_followed_company_is_lost_by_going_back(
        self, github: _GitHub, tmp_path: Path, with_its_ideas: bool, kept: int
    ) -> None:
        self._publish_ideas(tmp_path, 26, 10)
        first = github.read_as_the_app()["datasets"]
        self._publish_ideas(tmp_path, 27, 13)
        _go_back(26, after=27, with_its_ideas=with_its_ideas)
        found = github.read_as_the_app()["datasets"]
        prices = "prices-euronext-2026-12"
        assert found[prices] == first[prices]
        assert self._count_ideas(tmp_path, 28) == kept

    def test_going_back_keeps_the_sources_that_the_ideas_mention(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        """L'édition reprise a pu être faite avant l'arrivée d'une source citée depuis."""
        self._publish_ideas(tmp_path, 26, 10)
        self._publish_ideas(tmp_path, 27, 13)
        latest = github.read_as_the_app()
        name = "manifest-20261226T041700Z.json"
        former = json.loads(github.files[name][1])
        missing = next(iter(former["sources"]))
        del former["sources"][missing]
        github.put(name, json.dumps(former).encode())
        _go_back(26, after=27)
        found = github.read_as_the_app()
        assert found["datasets"]["ideas"] == latest["datasets"]["ideas"]
        assert found["sources"][missing] == latest["sources"][missing]

    @pytest.mark.parametrize("with_its_ideas", [False, True])
    def test_no_month_of_taiwanese_sales_is_lost_by_going_back(
        self, github: _GitHub, tmp_path: Path, with_its_ideas: bool
    ) -> None:
        """Les bourses ne redonnent pas un mois passé."""
        release.publish(_night(tmp_path, 26, 50))
        name = "manifest-20261226T041700Z.json"
        former = json.loads(github.files[name][1])
        # Cette édition a pu être faite avant l'arrivée de la source.
        del former["sources"]["taiwan_sales"]
        github.put(name, json.dumps(former).encode())
        directory = tmp_path / "night27"
        release.fetch(directory, date(2026, 12, 13))
        november = MonthlySales(date(2026, 11, 1), "twse", "1001", "虛構", "其他", 7, None)
        path = write_taiwan_sales([november], directory)
        release.publish(_prepare(directory, "20261227T041700Z", 51))
        latest = github.read_as_the_app()
        _go_back(26, after=27, with_its_ideas=with_its_ideas)
        found = github.read_as_the_app()
        assert found["datasets"]["taiwan-sales"] == latest["datasets"]["taiwan-sales"]
        assert found["sources"]["taiwan_sales"] == latest["sources"]["taiwan_sales"]
        release.fetch(tmp_path / "night28", date(2026, 12, 13))
        assert (tmp_path / "night28" / path.name).read_bytes() == path.read_bytes()

    @pytest.mark.parametrize("leaves_a_rest", [False, True], ids=["rien", "un reste"])
    def test_line_cut_while_going_back_never_breaks_the_reading(
        self, tmp_path: Path, leaves_a_rest: bool
    ) -> None:
        for cut in range(5):
            fake = _GitHub()
            fake.leaves_a_rest = leaves_a_rest
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(release, "_gh", fake)
                folder = tmp_path / str(cut)
                self._publish_ideas(folder, 26, 10)
                self._publish_ideas(folder, 27, 13)
                fake.writes, fake.cut_after = 0, cut
                try:
                    _go_back(26, after=27)
                    finished = True
                except ReleaseError:
                    finished = False
                seen = fake.read_as_the_app()
                again = seen["generation"] == "20261227T120000Z"
                assert again or seen["generation"] == "20261227T041700Z"
                assert again or not finished
                # La nuit suivante repart de ce que l'application lisait, sans perdre une idée.
                fake.cut_after = None
                assert self._count_ideas(folder, 28) == 13
                release.publish(_prepare(folder / "night28", "20261228T041700Z", 28))
                last = fake.read_as_the_app()
                assert last["previous_generation"] == seen["generation"]
                assert not [name for name, row in fake.files.items() if row[2] != "uploaded"]
        assert finished

    def test_going_back_before_the_last_edition_is_refused(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        for number in (26, 27):
            release.publish(_night(tmp_path, number, number))
        before = dict(github.files)
        with pytest.raises(ReleaseError, match="précède"):
            _go_back(26, after=26)
        assert github.files == before

    @pytest.mark.parametrize("content", [b"{", b"{}", b"[]"])
    def test_going_back_repairs_a_corrupted_current_manifest(
        self, github: _GitHub, tmp_path: Path, content: bytes
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        first = github.read_as_the_app()
        staged = _night(tmp_path, 27, 51)
        github.put("manifest.json", content)
        before = dict(github.files)
        with pytest.raises(ManifestError):
            release.publish(staged)
        assert github.files == before
        again = _go_back(26, after=27)
        assert github.read_as_the_app()["datasets"] == first["datasets"]
        release.publish(_night(tmp_path, 28, 52))
        assert github.read_as_the_app()["previous_generation"] == again

    def test_going_back_to_an_incomplete_edition_changes_nothing(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        lost = github.read_as_the_app()["datasets"]["prices-euronext-2026-12"]["file"]
        release.publish(_night(tmp_path, 27, 51))
        del github.files[lost]
        before = dict(github.files)
        with pytest.raises(ReleaseError, match="absent"):
            _go_back(26, after=27)
        assert github.files == before

    @pytest.mark.parametrize("name", ["20261201T041700Z", "../x", ""])
    def test_unknown_edition_changes_nothing(
        self, github: _GitHub, tmp_path: Path, name: str
    ) -> None:
        release.publish(_night(tmp_path, 26, 50))
        before = dict(github.files)
        with pytest.raises(ReleaseError, match="introuvable"):
            release.rollback(name, datetime(2026, 12, 26, 12, tzinfo=UTC))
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
        days = date(2025, 10, 1), date(2026, 1, 5)
        write_prices([_price(40, day=day) for day in days], datasets.EURONEXT_PRICES, first)
        release.publish(_prepare(first, "20261226T041700Z", 50))
        release.fetch(tmp_path / "next", date(2026, 12, 13))
        names = {path.name for path in (tmp_path / "next").iterdir()}
        # Le bilan des idées relit un an de cours : janvier revient, octobre 2025 est trop vieux.
        months = ("2026-01", "2026-12")
        assert names == {"manifest.json", *(f"prices-euronext-{m}.csv.gz" for m in months)}
        # Il n'a pas été rapporté : il reste pourtant dans l'édition suivante.
        staged = _prepare(tmp_path / "next", "20261227T041700Z", 51)
        assert "prices-euronext-2025-10" in read_manifest(staged / "manifest.json")["datasets"]


class TestLegacy:
    """Les fichiers déposés avant le manifeste sont repris, sans être touchés."""

    def test_old_files_are_sorted_by_source_and_month(
        self, github: _GitHub, tmp_path: Path
    ) -> None:
        github.exists = True
        header = "isin,close,currency,venue,turnover"
        rows_of = {}
        for number, (day, close) in enumerate((("2026-12-23", 50), ("2026-12-24", 51))):
            rows = (
                f"{header}\n{_TOTAL},{close},EUR,XPAR,9000\n{_APPLE},321,EUR,TGAT,500\n"
                f"US5949181045,400,EUR,XMUN,700\nUS0231351067,190,EUR,XAMS,800\n"
                f"NL0010273215,980,EUR,XAMS,5000\n"
            )
            github.put(f"prices-{day}.csv.gz", gzip.compress(rows.encode()))
            rows_of[day] = [release_row(date.fromisoformat(day), number)]
            content = gzip.compress(json.dumps(rows_of[day]).encode())
            github.put(f"results-us-{day}.json.gz", content)
        github.put("accounts.json.gz", gzip.compress(b'{"FR": {"source": "a"}}'))
        github.put("quarters-us.json.gz", gzip.compress(b"{}"))
        before = dict(github.files)
        release.fetch(tmp_path, date(2026, 12, 13))
        assert github.files == before
        assert {path.name for path in tmp_path.iterdir()} == {
            "prices-euronext-2026-12.csv.gz",
            "prices-sparcero-2026-12.csv.gz",
            "results-us-2026-12.json.gz",
        }
        for path in tmp_path.iterdir():
            family = family_of(path.name)
            assert family is not None
            check_dataset(path, family, date(2026, 12, 26))
        fresh = gzip.decompress((tmp_path / "prices-sparcero-2026-12.csv.gz").read_bytes()).decode()
        # Ni une bourse qui ne permet pas de redistribuer, ni un cours dont l'origine est inconnue.
        assert (fresh.count("TGAT"), fresh.count("XMUN"), fresh.count("XAMS")) == (2, 0, 0)
        ours = gzip.decompress((tmp_path / "prices-euronext-2026-12.csv.gz").read_bytes())
        assert ours.decode().count(_TOTAL) == 2
        assert _APPLE not in ours.decode()
        assert (ours.decode().count("NL0010273215"), ours.decode().count("US0231351067")) == (2, 0)
        releases = json.loads(
            gzip.decompress((tmp_path / "results-us-2026-12.json.gz").read_bytes())
        )
        assert list(releases) == ["2026-12-23", "2026-12-24"]
        assert {day: found["releases"] for day, found in releases.items()} == rows_of

    def test_new_names_are_not_old_ones(self) -> None:
        for name in ("prices-euronext-2026-12.csv.gz", "accounts.0123456789ab.json.gz"):
            assert not legacy.is_legacy(name)


class TestJob:
    """Une source en panne se voit, sans effacer ce que l'autre a donné."""

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        directory: Path,
        *,
        down: tuple[str, ...] = (),
        contact: str = "iris@example.com",
        key: str = "cle",
        error: Exception | None = None,
        wrong: tuple[str, ...] = (),
        licence_max_age: int = 36_500,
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
            {"CMP": (ShareKind.SHARE, date(2026, 11, 18))},
            frozenset({"PLC"}),
        )
        profile = CompanyProfile(1, "7372", "US", date(2026, 11, 2))
        proof = SplitEvidence([(date(2026, 12, 1), 10.0)])
        years = [american_years("1"), *map(american_years, wrong)]
        for report in years[1:]:
            report.accounts.periods[0].figures[Figure.ASSETS] = -1  # type: ignore[index]
        accounts = AmericanAccounts(years, [american_quarters("1")], {1: proof})
        fresh = DailyPrice(_APPLE, _DAY, 321.0, "EUR", "TGAT", 9_000)
        registers = Registers((DEBUT,), frozenset({1}))
        monthly = MonthlySales(date(2026, 11, 1), "twse", "1001", "虛構電子", "其他", 1500, None)

        def write_prices_of_the_week(*_: Any) -> None:
            source("histories", None)()
            week = date(2026, 12, 25)
            known = {_ETF.isin: PriceHistory(_DAY, 100.0, (100.0,))}
            book = HistoryBook(_DAY, (week,), known)
            write_json(directory / datasets.HISTORIES.file_name(), write_histories(book))

        def read_candidates(*arguments: Any) -> Any:
            *_, without_isin, new_york = arguments
            new_york.update({"77": Listing(code, "IE00TEST0000", {}) for code in without_isin})
            return source("world", [])()

        def prepare_ideas(*arguments: Any) -> None:
            source("ideas", None)()
            *_, read_events, self.new_york = arguments
            assert read_events({"1"}) == ({} if "events" in down else {"1": ()})

        def update_events(*arguments: Any) -> Any:
            # La SEC refuse un programme qui ne dit pas qui il est.
            assert arguments[0] == contact
            arguments[-1].measure(companies_expected=1)
            return source("events", {"1": ()})()

        fakes = (
            (euronext_prices, "download_closing_prices", source("euronext", [_price()])),
            (french_accounts, "list_filings", source("france", [])),
            (french_accounts, "read_companies", source("france", [french_years()])),
            (sec, "download_companies", source("sec", {1: ("CMP",)})),
            (american_accounts, "download_accounts", source("accounts", accounts)),
            (american_companies, "download_profiles", source("companies", [profile])),
            (american_prices, "download_prices", source("prices", prices)),
            (sparcero_prices, "download_prices", source("sparcero", [fresh])),
            (american_results, "download_releases", source("releases", [ReleaseDay(_DAY, ())])),
            (ecb_rates, "download_rates", source("rates", {_DAY: dict.fromkeys(Currency, 1.05)})),
            (world_companies, "read_candidates", read_candidates),
            (american_events, "update_events", update_events),
            (ideas, "prepare_ideas", prepare_ideas),
            (sparcero_etfs, "download_fees", source("fees", {})),
            (trends, "prepare_trends", source("trends", None)),
            (press, "read_press", source("press", None)),
            (news, "prepare_news", source("news", None)),
            (state_rates, "read_euro_rates", source("ecb_yields", euro_rates())),
            (state_rates, "read_dollar_rates", source("us_treasury", dollar_rates())),
            (living_costs, "read_euro_inflation", source("eurostat", ())),
            (living_costs, "read_american_inflation", source("bls", ())),
            (living_costs, "read_countries", source("world_bank", ())),
            (futures_positions, "read_positions", source("cftc", ())),
            (gas_storage, "read_gas_storage", source("eia", None)),
            (oil_storage, "read_oil_storage", source("eia_oil", EconomyBook())),
            (economy, "prepare_economy", source("economy", None)),
            (taiwan_sales, "read_sales", source("taiwan", [monthly])),
            (listed_securities, "download_securities", source("securities", (_DAY, [_ETF]))),
            (histories, "prepare_histories", write_prices_of_the_week),
            (fund_contents, "update_contents", source("funds", None)),
            (insiders, "update_insiders", source("insiders", None)),
            (big_holders, "update_holders", source("holders", None)),
            (index_funds, "prepare_index_funds", source("index_funds", None)),
            (stock_debuts, "read_registers", source("registers", registers)),
            (private_raises, "read_raises", source("raises", Raises((raised(),), _DAY))),
            (european_startups, "read_startups", source("startups", (aided(),))),
            (young_companies, "measure_arrivals", source("arrivals", (arrival(),))),
            (young_companies, "prepare_young_companies", source("young", None)),
        )
        for module, name, fake in fakes:
            monkeypatch.setattr(module, name, fake)
        monkeypatch.setattr(company_files, "_FEWEST_QUOTED", 1)
        monkeypatch.setenv("SEC_CONTACT", contact)
        monkeypatch.setenv("SPARCERO_API_KEY", key)
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        # Ces tests tourneront encore quand les licences seront à relire.
        age = f"--licence-max-age={licence_max_age}"
        monkeypatch.setattr("sys.argv", ["market_data", str(directory), age])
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
            "accounts-us-73",
            "companies-us",
            "company-directory",
            "exchange-rates",
            "histories",
            "price-jumps-us",
            "prices-euronext-2026-12",
            "prices-sparcero-2026-12",
            "quarters-us",
            "results-us-2026-12",
            "sec-ftd-prices-2026-11b",
            "securities",
            "share-kinds-us",
            "taiwan-sales",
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
        assert "sparse reference dataset, not a complete daily price history" in notice
        assert "{" not in notice
        # Sans elle, la licence de Taïwan est réputée n'avoir jamais été accordée.
        mention = found["sources"]["taiwan_sales"]["attribution"]
        assert mention == taiwan_sales.NOTICE.format(year=found["generation"][:4])
        assert "Open Government Data License" in mention and mention in notice

    @pytest.mark.parametrize("down", [(), ("world",)])
    def test_titles_whose_isin_the_sec_does_not_give_reach_the_search(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, down: tuple[str, ...]
    ) -> None:
        """Même quand les comptes du reste du monde ont manqué ensuite."""
        self._run(monkeypatch, tmp_path, down=down)
        assert {company: known.ticker for company, known in self.new_york.items()} == {"77": "PLC"}
        # Ni leur code ni leur ISIN ne rejoignent les fichiers publiés.
        for path in (tmp_path / "release").iterdir():
            content = path.read_bytes()
            text = gzip.decompress(content) if path.suffix == ".gz" else content
            assert b"IE00TEST0000" not in text and b"PLC" not in text, path.name

    def test_wrong_company_does_not_block_the_others(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        assert self._run(monkeypatch, tmp_path, wrong=("77",)) == 0
        accounts = json.loads(gzip.decompress((tmp_path / "accounts-us.json.gz").read_bytes()))
        assert set(accounts) == {"1"}
        quality = json.loads((tmp_path / "quality.json").read_bytes())["sources"]["sec_accounts"]
        assert "négatif" in quality["rejected"]["77"]
        assert quality["status"] == "success"

    def test_licences_to_read_again_stop_everything_before_any_download(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        # Une source lue quand même planterait ici, au lieu d'être notée comme bloquée.
        everything = (
            "euronext france companies accounts prices sparcero releases rates press "
            "ecb_yields us_treasury eurostat bls world_bank cftc eia eia_oil economy taiwan "
            "histories funds registers raises startups young".split()
        )
        blocked = {
            "down": (*everything, "securities"),
            "error": AssertionError("source lue"),
            "licence_max_age": -1,
        }
        assert self._run(monkeypatch, tmp_path, **blocked) == 1  # type: ignore[arg-type]
        # Les cours frais, les fiches, les idées, les tendances et ce qui ne sert qu'à elles
        # dépendent des autres : ils sont laissés de côté avant.
        assert caplog.text.count("à refaire") == len(sources.SOURCES) - 11
        assert not (tmp_path / "release" / "manifest.json").exists()

    @pytest.mark.parametrize(
        ("left", "code"), [(30, job.INCOMPLETE), (29, 0), (14, job.INCOMPLETE), (0, 0)]
    )
    def test_licences_soon_to_read_again_are_announced(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
        left: int,
        code: int,
    ) -> None:
        """Chaque nuit dans le tableau, et en rouge, donc par e-mail, trois fois seulement."""
        caplog.set_level("INFO")
        found = {"euronext_prices": left}
        monkeypatch.setattr(job, "licences_to_read_soon", lambda *_: found)
        assert self._run(monkeypatch, tmp_path) == code
        assert f"À faire avant {left} jours** : relire les licences de euronext" in caplog.text
        assert (tmp_path / "release" / "manifest.json").exists()

    def test_uncertain_source_is_not_even_read(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        source = replace(sources.EURONEXT_PRICES, licence=Licence.UNCERTAIN)
        monkeypatch.setattr(sources, "EURONEXT_PRICES", source)
        stop = AssertionError("source lue")
        assert self._run(monkeypatch, tmp_path, down=("euronext",), error=stop) == job.INCOMPLETE
        assert self._states(tmp_path)["euronext_prices"] == "failed"

    @pytest.mark.parametrize(
        ("today", "first_night", "days"),
        [
            (date(2026, 12, 26), True, 400),
            (date(2026, 12, 26), False, 60),
            (date(2026, 12, 27), False, 400),
        ],
        ids=["première nuit", "samedi", "dimanche"],
    )
    def test_french_reports_of_the_whole_year_are_read_first_and_every_sunday(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        today: date,
        first_night: bool,
        days: int,
    ) -> None:
        if not first_night:
            write_accounts([french_years()], tmp_path / "accounts.json.gz")
        asked: list[date] = []
        monkeypatch.setattr(french_accounts, "list_filings", lambda since: asked.append(since))
        monkeypatch.setattr(french_accounts, "read_companies", lambda *_: [french_years()])
        night = job._Night(today, today - timedelta(10), today - timedelta(10), tmp_path)
        report = SourceReport()
        job._update_french_accounts(night, report)
        assert asked == [today - timedelta(days)]
        assert report.coverage["companies_published"] == 1

    def test_split_of_a_warrant_needs_the_one_of_the_share(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        days = date(2026, 11, 16), date(2026, 11, 17)
        prices = [
            ReferencePrice(ticker, day, price)
            for ticker, both in (("CMP", (65.0, 6.5)), ("CMPW", (1.0, 0.1)), ("OTHW", (1.0, 0.1)))
            for day, price in zip(days, both, strict=True)
        ]
        companies = {1: ("CMP", "CMPW"), 2: ("OTH", "OTHW")}
        proof = SplitEvidence([(date(2026, 12, 1), 10.0)])
        night = job._Night(_DAY, _DAY, _DAY, tmp_path)
        report = SourceReport()
        job._update_price_jumps(night, companies, {1: proof, 2: proof}, prices, report)
        assert (report.coverage["jumps_split"], report.coverage["jumps_unknown"]) == (2, 1)
        table = gzip.decompress((tmp_path / "price-jumps-us.csv.gz").read_bytes()).decode()
        assert "OTHW,2,2026-11-16,2026-11-17,unknown,1.0," in table

    @pytest.mark.parametrize(
        ("down", "failed", "skipped"),
        [
            (("euronext",), {"euronext_prices"}, _IDEAS_AND_SHEETS),
            (("france",), {"french_accounts"}, set()),
            (("accounts",), {"sec_accounts"}, _IDEAS_AND_SHEETS),
            (
                ("prices",),
                {"sec_reference_prices"},
                {"sparcero_prices", *_IDEAS_AND_SHEETS},
            ),
            (("sparcero",), {"sparcero_prices"}, _IDEAS_AND_SHEETS),
            (("releases",), {"sec_releases"}, _IDEAS_AND_THEIR_OWN_SOURCES),
            # Sans le reste du monde, les idées américaines sortent quand même.
            (
                ("rates",),
                {"ecb_rates"},
                {"sparcero_accounts", "sparcero_etfs", "trends", *_SHEETS_AND_FUNDS},
            ),
            (("world",), {"sparcero_accounts"}, set()),
            (("companies",), {"sec_companies"}, _IDEAS_AND_SHEETS),
            (("ideas",), {"ideas"}, {"sec_events"}),
            # Les idées sortent, et leur carte dit que ces déclarations n'ont pas été lues.
            (("events",), {"sec_events"}, set()),
            # Sans les frais, les tendances sortent quand même.
            (("fees",), {"sparcero_etfs"}, set()),
            (("trends",), {"trends"}, set()),
            (("taiwan",), {"taiwan_sales"}, set()),
            # Sans elle, une société cotée passerait pour une société qui ne l'est pas, et l'action
            # d'un groupe étranger resterait sans nom.
            (("securities",), {"esma_securities"}, {"cordis", *_SHEETS_AND_FUNDS}),
            (("histories",), {"histories"}, _SHEETS_AND_FUNDS),
            # La comparaison des ETF attend le contenu des indices : celle d'hier reste en ligne.
            (("funds",), {"sec_funds"}, {"index_funds"}),
            (("index_funds",), {"index_funds"}, set()),
            (("insiders",), {"sec_insiders"}, set()),
            (("holders",), {"sec_holders"}, set()),
            (("registers",), {"sec_registers"}, {"sec_raises"}),
            (("raises",), {"sec_raises"}, set()),
            (("startups",), {"cordis"}, set()),
            (("young",), {"young_companies"}, set()),
            (
                ("sec", "france"),
                {"french_accounts", "sec_accounts", "sec_reference_prices", "sec_releases"},
                {"sparcero_prices", *_IDEAS_AND_SHEETS},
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
        # Les deux nuits du test se suivent en moins d'une seconde, la précision d'un nom d'édition.
        names = iter(("20261226T041700Z", "20261227T041700Z"))
        monkeypatch.setattr(job, "generation_name", lambda _: next(names))
        self._run(monkeypatch, tmp_path / "a")
        before = read_manifest(tmp_path / "a" / "release" / "manifest.json")
        # La nuit suivante ne rapporte que le manifeste : tout le reste est en panne.
        (tmp_path / "b").mkdir()
        (tmp_path / "a" / "release" / "manifest.json").replace(tmp_path / "b" / "manifest.json")
        self._run(monkeypatch, tmp_path / "b", down=("france", "companies", "sec"))
        after = read_manifest(tmp_path / "b" / "release" / "manifest.json")
        assert after["datasets"] == before["datasets"]
        assert after["sources"]["sec_accounts"]["last_update"] == before["generation"]
        assert after["sources"]["euronext_prices"]["last_update"] == after["generation"]

    def test_everything_down_publishes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        everything = (
            "euronext france companies sec rates securities press "
            "ecb_yields us_treasury eurostat bls world_bank cftc eia eia_oil economy taiwan "
            "histories funds registers young insiders holders".split()
        )
        assert self._run(monkeypatch, tmp_path, down=tuple(everything)) == 1
        assert not (tmp_path / "release" / "manifest.json").exists()

    def test_a_table_that_cannot_be_read_only_loses_its_source(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Un guillemet de trop, ou un retour à la ligne perdu dans un nom de société."""
        error = csv.Error("field larger than field limit (131072)")
        assert self._run(monkeypatch, tmp_path, down=("rates",), error=error) == job.INCOMPLETE
        assert self._states(tmp_path)["ecb_rates"] == "failed"
        assert (tmp_path / "release" / "manifest.json").exists()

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
                {
                    "sec_companies",
                    "sec_accounts",
                    "sec_reference_prices",
                    "sec_releases",
                    "sec_registers",
                    "sec_funds",
                    "sec_insiders",
                    "sec_holders",
                },
            ),
            (
                {"key": ""},
                "secret SPARCERO_API_KEY absent",
                {"sparcero_prices", "sparcero_etfs", "trends", "histories"},
            ),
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
