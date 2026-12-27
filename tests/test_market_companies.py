"""Ce que la nuit prépare pour les fiches : les comptes par métier, et où ils sont."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_quotes import read_directory
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.listed_company import CompanyDirectory
from modules.portfolio.entities.quote import ShareKind
from scripts.market_data import company_files, datasets
from scripts.market_data.american_companies import CompanyProfile
from scripts.market_data.datasets import (
    COMPANY_DIRECTORY,
    COMPANY_GROUPS,
    InvalidDataset,
    check_dataset,
)
from scripts.market_data.manifest import stage, write_manifest
from scripts.market_data.publish import (
    read_json,
    write_accounts,
    write_american_companies,
    write_american_tickers,
    write_json,
    write_price_jumps,
    write_prices,
    write_quarters,
    write_share_kinds,
)
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sources import SOURCES
from tests._companies import COMPANIES as REFERENCES
from tests._companies import RATES, group_files
from tests._market_samples import ISIN, TODAY, american_quarters, american_years, french_years

_DAY = date(2026, 12, 23)
# Sociétés inventées, et des codes ISIN dont le chiffre de contrôle est juste.
_SOFTWARE, _RIVAL, _DRUGS, _UNKNOWN = "11", "12", "13", "14"
_SHARE, _SECOND_SHARE, _RIVAL_SHARE = "US0378331005", "US67066G1040", "US5949181045"
_CERTIFICATE = "US46625H1005"


def _price(isin: str, price: float, day: date = _DAY, turnover: float = 1_000.0) -> DailyPrice:
    return DailyPrice(isin, day, price, "EUR", "TGAT", turnover)


def _inputs(directory: Path) -> None:
    """Les fichiers d'une nuit réussie, avant cette étape."""
    write_accounts(
        [american_years(company) for company in (_SOFTWARE, _RIVAL, _UNKNOWN)],
        directory / datasets.AMERICAN_ACCOUNTS.file_name(),
    )
    write_quarters(
        [american_quarters(company) for company in (_SOFTWARE, _DRUGS)],
        directory / datasets.AMERICAN_QUARTERS.file_name(),
    )
    write_accounts([french_years()], directory / datasets.FRENCH_ACCOUNTS.file_name())
    write_american_companies(
        [
            CompanyProfile(11, "7372", "US", _DAY),
            CompanyProfile(12, "7372", "GB", _DAY),
            CompanyProfile(13, "2834", "US", _DAY),
        ],
        directory,
    )
    write_american_tickers(
        {
            _SHARE: ("SOFA", _SOFTWARE),
            _SECOND_SHARE: ("SOFB", _SOFTWARE),
            _RIVAL_SHARE: ("RIV", _RIVAL),
            _CERTIFICATE: ("NOPE", "99"),
        },
        TODAY,
        directory,
    )
    write_share_kinds(
        {
            "SOFA": (ShareKind.SHARE, _DAY),
            "SOFB": (ShareKind.SHARE, _DAY),
            "RIV": (ShareKind.CERTIFICATE, _DAY),
        },
        directory,
    )
    split = PriceJump(date(2026, 6, 9), date(2026, 6, 10), Verdict.SPLIT, 10.0, "sec")
    crash = PriceJump(date(2026, 7, 9), date(2026, 7, 10), Verdict.MARKET_MOVE)
    write_price_jumps({"SOFA": (_SOFTWARE, [split, crash])}, directory)
    write_prices(
        [
            _price(_SHARE, 100),
            _price(_SHARE, 90, _DAY - timedelta(days=1)),
            _price(_SECOND_SHARE, 95, turnover=5_000),
            _price(_RIVAL_SHARE, 40, date(2026, 11, 20)),
            _price(_CERTIFICATE, 10),
        ],
        datasets.SPARCERO_PRICES,
        directory,
    )
    write_prices([_price(ISIN, 55)], datasets.EURONEXT_PRICES, directory)


@pytest.fixture
def night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], CompanyDirectory]:
    """Lance l'étape, puis relit le répertoire comme le fera l'application."""
    _inputs(tmp_path)
    monkeypatch.setattr(company_files, "_FEWEST_QUOTED", 1)

    def run() -> CompanyDirectory:
        company_files.prepare_company_files(tmp_path, TODAY, SourceReport(), RATES)
        return read_directory(read_json(tmp_path / COMPANY_DIRECTORY.file_name()), TODAY)

    return run


class TestNight:
    def test_accounts_are_split_by_business(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        night()
        groups = {
            part: set(read_json(path))
            for path in tmp_path.iterdir()
            if (part := COMPANY_GROUPS.part_of(path.name)) is not None
        }
        # Une société dont le métier manque a quand même ses comptes quelque part.
        assert groups == {"73": {_SOFTWARE, _RIVAL}, "28": {_DRUGS}, "00": {_UNKNOWN}}
        entry = read_json(tmp_path / "accounts-us-28.json.gz")[_DRUGS]
        assert (entry["sic"], entry["years"]) == ("2834", None)
        quarters = read_json(tmp_path / datasets.AMERICAN_QUARTERS.file_name())
        assert entry["quarters"] == quarters[_DRUGS]

    def test_every_file_passes_its_own_check(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        night()
        reports = {source.name: SourceReport() for source in SOURCES}
        entries = stage(tmp_path, tmp_path / "release", "20261226T041700Z", reports, None)
        assert {"accounts-us-73", "accounts-us-28", "accounts-us-00", "company-directory"} <= set(
            entries
        )
        write_manifest(tmp_path / "release", "20261226T041700Z", entries, reports, None, {})

    def test_the_most_traded_title_comes_first(self, night: Callable[[], CompanyDirectory]) -> None:
        known = night().find(_SOFTWARE)
        assert known is not None and known.group == "73"
        assert list(known.quotes) == [_SECOND_SHARE, _SHARE]
        assert (float(known.quotes[_SHARE].price), known.quotes[_SHARE].day) == (100, _DAY)

    def test_only_jumps_that_change_the_number_of_shares_are_kept(
        self, night: Callable[[], CompanyDirectory]
    ) -> None:
        known = night().find(_SHARE)
        assert known is not None
        jumps = known.quotes[_SHARE].jumps
        assert jumps is not None and [jump.verdict for jump in jumps] == [Verdict.SPLIT]
        assert known.quotes[_SECOND_SHARE].jumps == ()

    def test_a_certificate_is_not_one_share(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        write_prices([_price(_RIVAL_SHARE, 41)], datasets.SPARCERO_PRICES, tmp_path)
        known = night().find(_RIVAL_SHARE)
        assert known is not None and not known.quotes[_RIVAL_SHARE].one_share

    def test_a_price_older_than_a_month_is_left_out(
        self, night: Callable[[], CompanyDirectory]
    ) -> None:
        assert night().find(_RIVAL_SHARE) is None

    def test_a_company_without_accounts_has_no_sheet(
        self, night: Callable[[], CompanyDirectory]
    ) -> None:
        assert night().find(_CERTIFICATE) is None

    def test_a_french_company_says_nobody_looked_for_its_splits(
        self, night: Callable[[], CompanyDirectory]
    ) -> None:
        known = night().find(ISIN)
        assert known is not None and known.group == "fr"
        assert (float(known.quotes[ISIN].price), known.quotes[ISIN].jumps) == (55, None)

    def test_only_recent_rates_are_kept(
        self,
        tmp_path: Path,
        night: Callable[[], CompanyDirectory],
    ) -> None:
        night()
        old = {date(2026, 9, 1): RATES[_DAY], **RATES}
        company_files.prepare_company_files(tmp_path, TODAY, SourceReport(), old)
        directory = read_directory(read_json(tmp_path / COMPANY_DIRECTORY.file_name()), TODAY)
        assert directory.rates.days == tuple(sorted(RATES))
        assert directory.rates.change(Currency.EURO, Currency.DOLLAR, _DAY) == 1.25

    def test_a_replaced_title_is_forgotten(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        path = tmp_path / datasets.AMERICAN_TICKERS.file_name()
        text = gzip.decompress(path.read_bytes()).decode()
        line = next(row for row in text.splitlines() if row.startswith(_SECOND_SHARE))
        assert line.endswith(",")
        path.write_bytes(gzip.compress(text.replace(line, f"{line}2026-12-01").encode()))
        assert night().find(_SECOND_SHARE) is None


class TestMissing:
    """S'il manque quelque chose, les fichiers de la veille restent en ligne."""

    @pytest.mark.parametrize(
        ("family", "reason"),
        [
            (datasets.AMERICAN_ACCOUNTS, "comptes américains"),
            (datasets.AMERICAN_QUARTERS, "comptes américains"),
            (datasets.AMERICAN_COMPANIES, "absent"),
            (datasets.AMERICAN_TICKERS, "absent"),
        ],
    )
    def test_a_missing_file_stops_the_step(
        self,
        night: Callable[[], CompanyDirectory],
        tmp_path: Path,
        family: datasets.Family,
        reason: str,
    ) -> None:
        (tmp_path / family.file_name()).unlink()
        with pytest.raises(ValueError, match=reason):
            night()
        assert not (tmp_path / COMPANY_DIRECTORY.file_name()).exists()

    def test_without_rates_nothing_is_written(self, tmp_path: Path) -> None:
        _inputs(tmp_path)
        with pytest.raises(ValueError, match="taux"):
            company_files.prepare_company_files(tmp_path, TODAY, SourceReport(), {})

    def test_far_fewer_prices_than_usual_stop_the_step(self, tmp_path: Path) -> None:
        _inputs(tmp_path)
        with pytest.raises(ValueError, match="sociétés seulement"):
            company_files.prepare_company_files(tmp_path, TODAY, SourceReport(), RATES)
        assert not list(tmp_path.glob("accounts-us-*"))

    def test_without_french_accounts_american_companies_are_there(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        (tmp_path / datasets.FRENCH_ACCOUNTS.file_name()).unlink()
        directory = night()
        assert directory.find(ISIN) is None and directory.find(_SHARE) is not None


class TestChecks:
    """Les deux fichiers sont relus comme le fera l'application avant d'être publiés."""

    def test_one_damaged_company_refuses_its_group(self, tmp_path: Path) -> None:
        content: dict[str, Any] = json.loads(json.dumps(group_files(REFERENCES)["35"]))
        path = tmp_path / COMPANY_GROUPS.file_name("35")
        write_json(path, content)
        assert check_dataset(path, COMPANY_GROUPS, TODAY).records == 1
        content["320193"]["years"] = None
        write_json(path, content)
        with pytest.raises(InvalidDataset, match="320193"):
            check_dataset(path, COMPANY_GROUPS, TODAY)

    def test_a_damaged_directory_is_refused(
        self, night: Callable[[], CompanyDirectory], tmp_path: Path
    ) -> None:
        night()
        path = tmp_path / COMPANY_DIRECTORY.file_name()
        content = read_json(path)
        check_dataset(path, COMPANY_DIRECTORY, TODAY)
        write_json(path, content | {"version": 9})
        with pytest.raises(InvalidDataset, match="version plus récente"):
            check_dataset(path, COMPANY_DIRECTORY, TODAY)

    def test_a_business_may_lose_many_companies_at_once_but_not_the_whole_file(
        self, tmp_path: Path
    ) -> None:
        """La SEC change parfois le métier de plusieurs sociétés d'un petit groupe le même jour."""
        reports = {source.name: SourceReport() for source in SOURCES}

        def publish(name: str, night: str, companies: int, previous: Any) -> Any:
            folder = tmp_path / night
            folder.mkdir(exist_ok=True)
            years = [american_years(str(number)) for number in range(1, companies + 1)]
            path = write_accounts(years, folder / datasets.AMERICAN_ACCOUNTS.file_name())
            if name == COMPANY_GROUPS.file_name("73"):
                content = {
                    company: {"sic": "7372", "years": entry, "quarters": None}
                    for company, entry in read_json(path).items()
                }
                path.unlink()
                write_json(folder / name, content)
            entries = stage(folder, folder / "release", night, reports, previous)
            write_manifest(folder / "release", night, entries, reports, previous, {})
            return json.loads((folder / "release" / "manifest.json").read_bytes())

        for name, is_refused in (
            (COMPANY_GROUPS.file_name("73"), False),
            (datasets.AMERICAN_ACCOUNTS.file_name(), True),
        ):
            before = publish(name, "20261226T041700Z", 9, None)
            after = publish(name, "20261227T041700Z", 2, before)
            key = name.removesuffix(".json.gz")
            assert (after["datasets"][key] == before["datasets"][key]) is is_refused
            for folder in ("20261226T041700Z", "20261227T041700Z"):
                for path in (tmp_path / folder).glob("*.gz"):
                    path.unlink()
