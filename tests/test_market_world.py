"""Tests des sociétés hors des États-Unis : plusieurs sources réunies, et contrôlées entre elles."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from modules.portfolio.adapters.published_ideas import write_books
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.idea import Candidate, Listing, Market, Region, Theme
from modules.portfolio.use_cases.find_ideas import find_ideas
from scripts.market_data import ecb_rates, french_accounts, sparcero_accounts, world_companies
from scripts.market_data.publish import write_accounts, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sparcero_accounts import Profile
from scripts.market_data.web import DownloadError
from tests._ideas import FRENCH_DOCUMENT, LAST_DAY, book, prices, tracked
from tests._market_samples import DAMAGED_GZIP, american_years, french_years
from tests._statements import TODAY

_KEY = "cle-de-test"
_TOTAL, _SAP, _TOYOTA, _APPLE = "FR0000120271", "DE0007164600", "JP3633400001", "US0378331005"
# Une société inventée, cotée à New York et enregistrée en Irlande.
_IRISH, _OTHER_IRISH = "IE00TEST0000", "IE00TEST0018"
_M = 1e6


class TestRates:
    """Un taux faux déplacerait en silence le seuil de taille de toutes les sociétés."""

    @staticmethod
    def _archive(*days: str, count: int = 30, rate: str = "1.1723") -> bytes:
        codes = [f"A{chr(65 + n // 26)}{chr(65 + n % 26)}" for n in range(count - 1)]
        # Une devise abandonnée reste dans le fichier, et chaque ligne finit par une virgule.
        lines = [",".join(["Date", "USD", *codes, "BGN"]) + ","]
        lines += [",".join([day, rate, *["2.5"] * len(codes), "N/A"]) + "," for day in days]
        content = io.BytesIO()
        with zipfile.ZipFile(content, "w") as files:
            files.writestr("eurofxref-hist.csv", "\n".join(lines))
        return content.getvalue()

    @staticmethod
    def _read(
        monkeypatch: pytest.MonkeyPatch, content: bytes
    ) -> tuple[dict[date, dict[str, float]], SourceReport]:
        def download(url: str, host: str, max_bytes: int) -> io.BytesIO:
            assert urlsplit(url).hostname == host == "www.ecb.europa.eu"
            assert max_bytes > len(content)
            return io.BytesIO(content)

        monkeypatch.setattr(ecb_rates, "download", download)
        report = SourceReport()
        return ecb_rates.download_rates(TODAY, report), report

    def test_units_for_one_euro_each_day(self, monkeypatch: pytest.MonkeyPatch) -> None:
        days = ("2026-12-24", "2026-12-23", "2025-09-01", "2025-08-29", "1999-01-04")
        rates, report = self._read(monkeypatch, self._archive(*days))
        # Un achat peut dater de plusieurs années : tout est gardé, depuis la naissance de l'euro.
        assert set(rates) == set(map(date.fromisoformat, days))
        last = rates[date(2026, 12, 24)]
        assert (last["EUR"], last["USD"], len(last)) == (1.0, 1.1723, 31)
        assert report.coverage == {"days": 5, "currencies": 30, "last_day": "2026-12-24"}

    @pytest.mark.parametrize(
        ("days", "count", "rate"),
        [
            ((), 30, "1.1"),
            (("2025-12-24",), 30, "1.1"),
            (("2026-12-18",), 30, "1.1"),
            (("2026-12-27",), 30, "1.1"),
            (("2026-12-24",), 19, "1.1"),
            (("2026-12-24",), 30, "0"),
            (("2026-12-24",), 30, "inf"),
            (("2026-12-24",), 30, "N/A"),
        ],
        ids=[
            "sans date",
            "un an",
            "ancien",
            "à venir",
            "coupé",
            "nul",
            "infini",
            "sans le dollar",
        ],
    )
    def test_doubtful_file_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, days: tuple[str, ...], count: int, rate: str
    ) -> None:
        with pytest.raises(ValueError, match="taux de la BCE"):
            self._read(monkeypatch, self._archive(*days, count=count, rate=rate))

    def test_damaged_archive_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        whole = self._archive("2026-12-24")
        for content in (b"<html>", whole[: len(whole) // 2]):
            with pytest.raises(ValueError, match="archive abîmée"):
                self._read(monkeypatch, content)

    def test_huge_content_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(ecb_rates, "_MAX_FILE_BYTES", 10)
        with pytest.raises(ValueError, match="trop gros"):
            self._read(monkeypatch, self._archive("2026-12-24"))


def _row(end: str, **changes: Any) -> dict[str, Any]:
    start = f"{end[:4]}-01-01" if end.endswith("06-30") else f"{end[:4]}-07-01"
    return {"period_start": start, "period_end": end, "currency": "EUR"} | changes


def _income(end: str = "2026-06-30", **changes: Any) -> dict[str, Any]:
    figures = {"revenue": 300, "income_before_tax": 40, "interest_expenses": 5}
    return _row(end, **(figures | changes))


def _balance(end: str = "2026-06-30", **changes: Any) -> dict[str, Any]:
    figures = {"total_assets": 1_000, "total_liabilities": 600, "total_equity": 400}
    return _row(end, **(figures | changes))


def _cash(end: str = "2026-06-30", **changes: Any) -> dict[str, Any]:
    figures = {"net_cash_provided_by_operating_activities": 30, "acquisitions_net": 7}
    return _row(end, **(figures | changes))


class TestHalfYears:
    """Trois états réunis en semestres. Un chiffre douteux est écarté, jamais corrigé."""

    def _ask(
        self, monkeypatch: pytest.MonkeyPatch, companies: Mapping[str, tuple[Any, Any, Any]]
    ) -> dict[str, FiledAccounts]:
        self.asked: list[str] = []
        order = ("income-statement", "balance-sheet", "cash-flow")

        def download(
            url: str, host: str, _size: int, *, key: str, key_parameter: str
        ) -> io.BytesIO:
            assert (host, key, key_parameter) == ("fundamentals.sparcero.com", _KEY, "api_key")
            assert _KEY not in url
            self.asked.append(url)
            name = urlsplit(url).path.strip("/").rpartition("/")[2]
            data = [
                {"company": {"isin": isin}, "data": tables[order.index(name)]}
                for isin, tables in companies.items()
            ]
            return io.BytesIO(json.dumps({"data": data}).encode())

        monkeypatch.setattr(sparcero_accounts, "download", download)
        self.report = SourceReport()
        return sparcero_accounts.download_half_years(_KEY, {_SAP, _TOTAL}, TODAY, self.report)

    def _read(
        self, monkeypatch: pytest.MonkeyPatch, income: Any, balance: Any = (), cash: Any = ()
    ) -> CompanyAccounts:
        found = self._ask(monkeypatch, {_SAP: (income, balance, cash)})
        return found[_SAP].accounts if found else CompanyAccounts("", ())

    def test_three_requests_for_everyone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = self._ask(monkeypatch, {_SAP: ([_income()], [_balance()], [_cash()])})
        assert len(self.asked) == 3
        for url in self.asked:
            question = parse_qs(urlsplit(url).query)
            assert question == {
                "isins": [f"{_SAP},{_TOTAL}"],
                "period": ["semi_annual"],
                "from": ["2023"],
            }
        # Ni jour de sortie ni adresse : la source n'en donne pas, et rien n'est inventé.
        assert found[_SAP].filing == Filing(TODAY, "")
        assert self.report.coverage == {"accounts_asked": 2, "accounts_received": 1}

    def test_figures_of_the_three_statements(self, monkeypatch: pytest.MonkeyPatch) -> None:
        accounts = self._read(monkeypatch, [_income()], [_balance()], [_cash()])
        (half,) = accounts.periods
        assert (half.start, half.end) == (date(2026, 1, 1), date(2026, 6, 30))
        assert accounts.currency == "EUR"
        assert half.figures == {
            Figure.REVENUE: 300,
            Figure.PRETAX_INCOME: 40,
            Figure.OPERATING_PROFIT: 45,
            Figure.ASSETS: 1_000,
            Figure.OPERATING_CASH_FLOW: 30,
            Figure.ACQUISITIONS: 7,
        }
        assert not half.rejected

    @pytest.mark.parametrize("interest", [None, -5, "5", True])
    def test_profit_without_interest_says_so(
        self, monkeypatch: pytest.MonkeyPatch, interest: object
    ) -> None:
        """Le nom change : deux semestres calculés autrement ne sont pas comparés."""
        rows = [_income(), _income("2025-06-30", interest_expenses=interest)]
        now, before = self._read(monkeypatch, rows).periods
        assert before.figures[Figure.OPERATING_PROFIT] == 40
        assert now.origins[Figure.OPERATING_PROFIT] != before.origins[Figure.OPERATING_PROFIT]

    @pytest.mark.parametrize("value", [None, "300", True, float("nan"), float("inf")])
    def test_missing_or_odd_figure_is_not_a_zero(
        self, monkeypatch: pytest.MonkeyPatch, value: object
    ) -> None:
        (half,) = self._read(monkeypatch, [_income(revenue=value)]).periods
        assert Figure.REVENUE not in half.figures and Figure.REVENUE not in half.rejected

    @pytest.mark.parametrize(
        ("changes", "figure", "reason"),
        [
            ({"revenue": -300}, Figure.REVENUE, Rejection.NEGATIVE_SALES),
            ({"total_assets": -1_000}, Figure.ASSETS, None),
            ({"total_assets": 1_011}, Figure.ASSETS, Rejection.SELF_CONTRADICTED),
            ({"total_assets": 1_009}, Figure.ASSETS, None),
        ],
    )
    def test_impossible_figure_is_set_aside(
        self,
        monkeypatch: pytest.MonkeyPatch,
        changes: dict[str, float],
        figure: Figure,
        reason: Rejection | None,
    ) -> None:
        rows = [row(**changes) for row in (_income, _balance)]
        (half,) = self._read(monkeypatch, [rows[0]], [rows[1]]).periods
        is_kept = changes.get("total_assets") == 1_009
        assert (figure in half.figures) is is_kept
        assert (figure in half.rejected) is not is_kept
        if reason:
            assert half.rejected[figure] is reason

    def test_only_true_half_years_of_one_currency(self, monkeypatch: pytest.MonkeyPatch) -> None:
        rows = [
            _income("2024-06-30"),
            _income("2026-06-30"),
            _income("2025-12-31", currency="USD"),
            _income("2025-06-30", period_start="2024-07-01"),
            _income("2024-12-31", period_start=None),
            _income("2026-12-31"),
        ]
        accounts = self._read(monkeypatch, rows)
        # La fin du 31 décembre 2026 n'est pas encore passée ; sa devise sert quand même de repère.
        assert [half.end.isoformat() for half in accounts.periods] == ["2026-06-30", "2024-06-30"]

    def test_statement_of_another_period_is_not_mixed_in(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        nine_months = _cash(period_start="2025-10-01")
        balance = _balance("2025-12-31")
        (half,) = self._read(monkeypatch, [_income()], [balance], [nine_months]).periods
        assert not {Figure.ASSETS, Figure.OPERATING_CASH_FLOW} & half.figures.keys()

    def test_one_unreadable_company_does_not_stop_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = ([_income() | {"period_end": "juin 2026"}], [], [])
        found = self._ask(monkeypatch, {_SAP: broken, _TOTAL: ([_income()], [], [])})
        assert set(found) == {_TOTAL}
        assert "illisibles" in str(self.report.rejected)

    def test_company_nobody_asked_for_is_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert not self._ask(monkeypatch, {_TOYOTA: ([_income()], [], [])})

    @pytest.mark.parametrize("answer", [b"{}", b"[]", b'{"data": [{}]}', b'{"data": 3}', b"<html>"])
    def test_unexpected_answer(self, monkeypatch: pytest.MonkeyPatch, answer: bytes) -> None:
        monkeypatch.setattr(sparcero_accounts, "download", lambda *_, **__: io.BytesIO(answer))
        with pytest.raises(ValueError):
            sparcero_accounts.download_half_years(_KEY, {_SAP}, TODAY, SourceReport())


class TestProfiles:
    """La liste des sociétés : une ligne incomplète est ignorée, une autre forme est refusée."""

    @staticmethod
    def _read(monkeypatch: pytest.MonkeyPatch, content: bytes) -> list[Profile]:
        def download(url: str, _h: str, _s: int, *, key: str, key_parameter: str) -> io.BytesIO:
            assert (key, key_parameter) == (_KEY, "api_key") and _KEY not in url
            return io.BytesIO(content)

        monkeypatch.setattr(sparcero_accounts, "download", download)
        return sparcero_accounts.download_profiles(_KEY)

    def test_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        good = {
            "isin": _TOTAL,
            "name": "TotalEnergies   SE",
            "ticker": "TTE.PA",
            "cik": "0000879764",
            "country": "France",
            "gics": {"sector": "Energy", "industry": "Oil, Gas & Consumable Fuels"},
        }
        rows = [
            good,
            good | {"isin": None},
            good | {"isin": "FR0000120272"},
            good | {"gics": None},
            good | {"isin": _SAP, "cik": None, "ticker": None},
        ]
        found = self._read(monkeypatch, gzip.compress(json.dumps(rows).encode()))
        assert found == [
            Profile(
                _TOTAL,
                "TotalEnergies SE",
                "TTE",
                879764,
                "France",
                "Energy",
                "Oil, Gas & Consumable Fuels",
            ),
            replace(found[0], isin=_SAP, ticker="", cik=None),
        ]

    @pytest.mark.parametrize(
        "content",
        [
            b"x",
            gzip.compress(b"[]")[:-9],
            DAMAGED_GZIP,
            gzip.compress(b"[{}]"),
            gzip.compress(b"[3]"),
        ],
        ids=["page web", "coupé", "abîmé", "sans champ", "un nombre"],
    )
    def test_unexpected_answer(self, monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
        with pytest.raises(ValueError, match="illisible"):
            self._read(monkeypatch, content)


class TestFrenchDocuments:
    """Les liens vers les documents français viennent du site de l'État, et de lui seul."""

    def _list(
        self, monkeypatch: pytest.MonkeyPatch, *addresses: str, isins: Collection[str] = (_TOTAL,)
    ) -> list[french_accounts.Filing]:
        self.asked: list[str] = []
        rows = [
            {
                "identificationsociete_iso_cd_isi": _TOTAL,
                "identificationsociete_iso_nom_soc": "TOTAL",
                "informationdeposee_inf_dat_emt": "2026-09-15T08:00:00+00:00",
                "url_de_recuperation": address,
            }
            for address in addresses
        ]

        def download(url: str, *_: object) -> io.BytesIO:
            self.asked.append(parse_qs(urlsplit(url).query)["where"][0])
            return io.BytesIO(json.dumps({"total_count": len(rows), "results": rows}).encode())

        monkeypatch.setattr(french_accounts, "download", download)
        since = date(2026, 3, 1)
        return french_accounts.list_documents(isins, french_accounts.HALF_YEAR_REPORTS, since)

    def test_only_addresses_that_can_be_shown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = self._list(
            monkeypatch,
            FRENCH_DOCUMENT,
            FRENCH_DOCUMENT + '" onclick="x',
            FRENCH_DOCUMENT.replace("https", "http"),
            "https://example.com/datadila/rapport.pdf",
            "javascript:alert(1)",
        )
        assert [(filing.isin, filing.url) for filing in found] == [(_TOTAL, FRENCH_DOCUMENT)]
        assert found[0].published == date(2026, 9, 15)
        assert _TOTAL in self.asked[0] and "2026-03-01" in self.asked[0]

    def test_nobody_to_ask_about(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Sans ce contrôle, la demande porterait sur toutes les sociétés de France."""
        assert self._list(monkeypatch, FRENCH_DOCUMENT, isins=()) == []
        assert not self.asked


def _profile(isin: str, country: str, **changes: Any) -> Profile:
    base = Profile(isin, f"Société {isin}", isin[:4], None, country, "Industrials", "Machinery")
    return replace(base, **changes)


def _halves(revenue: float = 300 * _M, currency: str = "EUR") -> FiledAccounts:
    """Quatre semestres de ventes égales : l'exercice 2025 en vaut deux."""
    ends = [date(2026, 6, 30), date(2025, 12, 31), date(2025, 6, 30), date(2024, 12, 31)]
    periods = tuple(
        FiscalPeriod(
            date(end.year, 1 if end.month == 6 else 7, 1),
            end,
            {Figure.REVENUE: revenue},
            {Figure.REVENUE: Origin("revenue")},
        )
        for end in ends
    )
    return FiledAccounts(CompanyAccounts(currency, periods, "sparcero"), Filing(TODAY, ""))


class _Night:
    """Sources simulées. Chaque test change ce que l'une d'elles répond."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.profiles = [
            _profile(_TOTAL, "France"),
            _profile(_SAP, "Germany"),
            _profile(_TOYOTA, "Japan"),
        ]
        self.falls = {_TOTAL: 60.0, _SAP: 60.0, _TOYOTA: 60.0}
        self.turnover: dict[str, float] = {}
        self.dollars: dict[date, float] = {}
        self.accounts: dict[str, FiledAccounts] = {}
        self.documents: dict[tuple[str, ...], list[french_accounts.Filing]] = {}
        self.without_isin: set[str] = set()
        self.new_york: dict[str, Listing] = {}
        self.lists_asked = 0
        self.priced: list[str] = []
        self.asked: list[str] = []
        self.asked_documents: list[list[str]] = []
        self.report = SourceReport()

    def download_profiles(self, key: str) -> list[Profile]:
        assert key == _KEY
        self.lists_asked += 1
        return self.profiles

    def download_prices(
        self, key: str, codes: Mapping[str, Any], since: date, today: date, _: SourceReport
    ) -> list[DailyPrice]:
        assert (key, today) == (_KEY, TODAY) and today - since >= timedelta(365)
        self.priced = sorted(codes)
        return [
            DailyPrice(isin, day, price.close, "EUR", "XPAR", self.turnover.get(isin, 5_000.0))
            for isin in codes
            if isin in self.falls
            for day, price in prices(1, self.falls[isin]).items()
        ]

    def download_half_years(
        self, key: str, isins: Collection[str], today: date, _: SourceReport
    ) -> dict[str, FiledAccounts]:
        assert (key, today) == (_KEY, TODAY)
        self.asked = list(isins)
        return {isin: self.accounts.get(isin, _halves()) for isin in isins}

    def list_documents(
        self, isins: Iterable[str], kinds: tuple[str, ...], _: date
    ) -> list[french_accounts.Filing]:
        self.asked_documents.append(list(isins))
        return self.documents.get(kinds, [])

    def run(self) -> dict[str, Candidate]:
        found = world_companies.read_candidates(
            _KEY,
            self.directory,
            TODAY,
            self.report,
            self.dollars,
            self.without_isin,
            self.new_york,
        )
        companies = {candidate.company: candidate for candidate in found}
        assert len(companies) == len(found)
        # Une société n'est jamais jugée deux fois, ici et avec les américaines.
        assert companies.keys().isdisjoint(known.isin for known in self.new_york.values())
        return companies


@pytest.fixture
def night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Night:
    """Trois sociétés, toutes en chute, sans aucun compte officiel pour les contredire."""
    made = _Night(tmp_path)
    monkeypatch.setattr(world_companies, "_FEWEST_PRICED", 1)
    for name in ("download_profiles", "download_prices", "download_half_years"):
        monkeypatch.setattr(world_companies, name, getattr(made, name))
    monkeypatch.setattr(french_accounts, "list_documents", made.list_documents)
    return made


class TestCandidates:
    """Qui est cherché, avec quels comptes, et dans quel ordre."""

    def test_american_companies_and_banks_are_left_to_others(self, night: _Night) -> None:
        write_json(night.directory / "quarters-us.json.gz", {"1094517": {}})
        night.profiles += [
            _profile(_APPLE, "United States"),
            _profile("FR0000131104", "France", sector="Financials"),
            _profile("FR0013326246", "France", sector="Real Estate"),
        ]
        night.profiles[2] = replace(night.profiles[2], cik=1094517)
        assert set(night.run()) == {_TOTAL, _SAP}
        assert night.priced == sorted((_TOTAL, _SAP))

    @pytest.mark.parametrize(
        ("country", "region"),
        [
            ("France", Region.FRANCE),
            ("Germany", Region.EUROPE),
            ("Norway", Region.EUROPE),
            ("Japan", Region.ASIA),
            ("Taiwan", Region.ASIA),
            ("Canada", Region.ELSEWHERE),
            ("Atlantis", Region.ELSEWHERE),
        ],
    )
    def test_part_of_the_world(self, night: _Night, country: str, region: Region) -> None:
        night.profiles = [_profile(_SAP, country)]
        abroad = night.run()[_SAP].abroad
        assert abroad is not None and (abroad.region, abroad.country) == (region, country)

    @pytest.mark.parametrize(
        ("sector", "industry", "theme"),
        [
            ("Information Technology", "Software", Theme.SOFTWARE),
            ("Information Technology", "Semiconductors", Theme.ELECTRONICS),
            ("Industrials", "Passenger Airlines", Theme.TRANSPORT),
            ("Industrials", "Machinery", Theme.INDUSTRY),
            ("New Sector", "New Industry", Theme.OTHER),
        ],
    )
    def test_theme(self, night: _Night, sector: str, industry: str, theme: Theme) -> None:
        night.profiles = [_profile(_SAP, "Germany", sector=sector, industry=industry)]
        abroad = night.run()[_SAP].abroad
        assert abroad is not None and (abroad.sector, abroad.theme) == (industry, theme)

    def test_accounts_are_asked_only_after_a_fall(self, night: _Night) -> None:
        night.falls[_SAP] = 80.0
        found = night.run()
        assert set(night.asked) == {_TOTAL, _TOYOTA}
        # La société reste là : elle sert à juger ses voisines.
        assert found[_SAP].listings and not found[_SAP].history.quarters
        assert len(found[_TOTAL].history.quarters) == 4

    def test_a_fall_in_dollars_only_is_asked_too(self, night: _Night) -> None:
        night.falls = {_TOTAL: 72.0, _SAP: 60.0, _TOYOTA: 90.0}
        days = (TODAY - timedelta(back) for back in range(400))
        night.dollars = {day: 0.9 if day >= date(2026, 10, 1) else 1.0 for day in days}
        found = night.run()
        assert set(night.asked) == {_TOTAL, _SAP}
        # Les cours rendus restent en euros : la conversion vient au moment de chercher.
        last = max(found[_TOTAL].listings[0].prices)
        assert found[_TOTAL].listings[0].prices[last].close == pytest.approx(72.0, rel=0.05)

    def test_most_traded_first_when_there_are_too_many(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(world_companies, "MOST_COMPANIES", 2)
        night.turnover = {_TOTAL: 2_000.0, _SAP: 9_000.0, _TOYOTA: 5_000.0}
        night.run()
        assert night.asked == [_SAP, _TOYOTA]

    def test_ideas_that_wait_for_an_answer_come_first(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sans cela, une idée dont l'action remonte n'aurait jamais sa réponse."""
        monkeypatch.setattr(world_companies, "MOST_COMPANIES", 2)
        night.falls[_SAP] = 95.0
        answered = {"next_period_end": date(2026, 6, 30)}
        known = book(
            tracked=(
                tracked(_TOYOTA, isin=_TOYOTA, **answered),
                tracked("1"),
                tracked("FR0000131104", isin="FR0000131104"),
            )
        )
        # Une idée peut n'être suivie que dans l'une des deux devises.
        in_dollars = book(tracked=(tracked(_SAP, isin=_SAP),))
        books = {Currency.EURO: known, Currency.DOLLAR: in_dollars}
        write_json(night.directory / "ideas.json.gz", write_books(books))
        night.turnover = {_TOTAL: 9_000.0}
        night.run()
        assert night.asked == [_SAP, _TOTAL]

    def test_damaged_record_stops_the_search(self, night: _Night) -> None:
        write_json(night.directory / "ideas.json.gz", {"version": 2})
        with pytest.raises(ValueError):
            night.run()
        assert not night.asked

    def test_too_few_prices_is_a_breakdown(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(world_companies, "_FEWEST_PRICED", 4)
        with pytest.raises(ValueError, match="3 sociétés avec un cours"):
            night.run()
        assert not night.asked


class TestListedInNewYork:
    """La SEC a les comptes de ces sociétés enregistrées ailleurs, mais ne dit pas leur ISIN."""

    @pytest.fixture(autouse=True)
    def _irish_company(self, night: _Night) -> None:
        self._filed(night, {"1234": {"tickers": ["ABC", "ABC-PA"]}})
        night.profiles.append(_profile(_IRISH, "Ireland", ticker="ABC", cik=1234))
        night.without_isin = {"ABC", "XYZ"}
        night.falls[_IRISH] = night.falls[_OTHER_IRISH] = 60.0

    @staticmethod
    def _filed(night: _Night, quarters: dict[str, Any]) -> None:
        write_json(night.directory / "quarters-us.json.gz", quarters)

    def test_the_list_gives_its_title_and_its_prices(self, night: _Night) -> None:
        found = night.run()
        listing = night.new_york.pop("1234")
        assert (listing.ticker, listing.isin) == ("ABC", _IRISH)
        assert max(listing.prices) == LAST_DAY
        assert not night.new_york
        # Elle a déjà ses comptes : ni une seconde société, ni une demande de plus, qui sont rares.
        assert set(found) == set(night.asked) == {_TOTAL, _SAP, _TOYOTA}
        assert night.lists_asked == 1
        assert night.report.coverage == {"new_york_asked": 1, "new_york_priced": 1}

    def test_a_bank_is_left_to_the_same_rules_as_the_american_ones(self, night: _Night) -> None:
        night.profiles[-1] = replace(night.profiles[-1], sector="Financials")
        night.run()
        assert set(night.new_york) == {"1234"}

    @pytest.mark.parametrize(
        "changes",
        [{"ticker": "XYZ"}, {"ticker": "ABC-PA"}, {"ticker": ""}, {"cik": 99}, {"cik": None}],
        ids=["autre code", "numéro américain", "sans code", "inconnue", "sans numéro"],
    )
    def test_a_doubt_on_the_title_leaves_it_out(
        self, night: _Night, changes: dict[str, Any]
    ) -> None:
        night.profiles[-1] = replace(night.profiles[-1], **changes)
        night.run()
        assert not night.new_york

    @pytest.mark.parametrize("changes", [{"isin": _OTHER_IRISH}, {"cik": None}, {"cik": 99}])
    def test_a_company_or_a_title_listed_twice_is_left_out(
        self, night: _Night, changes: dict[str, Any]
    ) -> None:
        night.profiles.append(replace(night.profiles[-1], **changes))
        night.run()
        assert not night.new_york

    def test_without_quarters_it_stays_with_the_rest_of_the_world(self, night: _Night) -> None:
        self._filed(night, {})
        assert _IRISH in night.run()
        assert not night.new_york

    def test_no_price_in_europe(self, night: _Night) -> None:
        del night.falls[_IRISH]
        assert len(night.run()) == 3
        assert not night.new_york
        assert night.report.coverage == {"new_york_asked": 1, "new_york_priced": 0}

    def test_accounts_refused_tonight_do_not_lose_its_prices(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Une seconde nuit le même jour n'a plus droit aux comptes. Elle n'en demande pas ici."""

        def refuse(*_: object) -> dict[str, FiledAccounts]:
            raise DownloadError("demandes du jour épuisées")

        monkeypatch.setattr(world_companies, "download_half_years", refuse)
        with pytest.raises(DownloadError):
            night.run()
        assert set(night.new_york) == {"1234"}

    def test_it_does_not_hide_that_prices_are_missing(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(world_companies, "_FEWEST_PRICED", 4)
        with pytest.raises(ValueError, match="3 sociétés avec un cours"):
            night.run()
        assert not night.new_york


class TestOfficialCheck:
    """Les comptes officiels, quand Iris les a, passent avant ceux de Sparcero."""

    @staticmethod
    def _official(night: _Night, sales: float) -> None:
        # Un exercice civil 2025 dont les ventes valent neuf fois le bénéfice.
        write_accounts([french_years(_TOTAL, sales / 9)], night.directory / "accounts.json.gz")

    @pytest.mark.parametrize(
        ("sales", "is_kept"), [(600, True), (611, True), (613, False), (300, False)]
    )
    def test_two_halves_must_make_the_official_year(
        self, night: _Night, sales: float, is_kept: bool
    ) -> None:
        self._official(night, sales * _M)
        found = night.run()
        assert bool(found[_TOTAL].history.quarters) is is_kept
        assert found[_SAP].history.quarters
        assert ("ventes officielles" in str(night.report.rejected)) is not is_kept

    def test_refusal_does_not_give_away_the_figures(self, night: _Night) -> None:
        """Le motif est publié dans le rapport de qualité ; les comptes de Sparcero, jamais."""
        self._official(night, 400 * _M)
        night.run()
        reason = night.report.rejected[_TOTAL]
        assert reason == "exercice 2025-12-31 : plus de 2% d'écart avec les ventes officielles"

    def test_american_filings_check_foreign_companies_too(self, night: _Night) -> None:
        night.profiles[1] = replace(night.profiles[1], cik=1234)
        night.accounts[_SAP] = _halves(currency="USD")
        write_accounts([american_years(profit=1e6)], night.directory / "accounts-us.json.gz")
        assert not night.run()[_SAP].history.quarters

    def test_nothing_to_compare(self, night: _Night) -> None:
        self._official(night, 1.0)
        night.accounts[_TOTAL] = _halves(currency="USD")
        assert night.run()[_TOTAL].history.quarters
        half = _halves()
        only_one = replace(half.accounts, periods=half.accounts.periods[:2])
        night.accounts[_TOTAL] = replace(half, accounts=only_one)
        assert night.run()[_TOTAL].history.quarters

    def test_damaged_official_file_stops_the_search(self, night: _Night) -> None:
        write_json(night.directory / "accounts.json.gz", {_TOTAL: {"name": "x"}})
        with pytest.raises(ValueError):
            night.run()


class TestFrenchLinks:
    """Le site de l'État donne le jour et la page d'un rapport, que Sparcero ne donne pas."""

    @staticmethod
    def _filed(day: date, name: str) -> french_accounts.Filing:
        url = FRENCH_DOCUMENT.replace("rapport", name)
        return french_accounts.Filing(_TOTAL, "TOTAL", day, url)

    def test_first_report_out_after_the_half_year(self, night: _Night) -> None:
        night.documents[french_accounts.HALF_YEAR_REPORTS] = [
            self._filed(date(2026, 11, 2), "reprise"),
            self._filed(date(2026, 8, 1), "semestre"),
            self._filed(date(2026, 3, 1), "ancien"),
        ]
        news = self._filed(date(2026, 10, 20), "annonce")
        night.documents[french_accounts.ANNOUNCEMENTS] = [news]
        found = night.run()
        filing = found[_TOTAL].history.quarters[0].filing
        assert (filing.published, "semestre" in filing.source) == (date(2026, 8, 1), True)
        (said,) = found[_TOTAL].announcements
        assert (said.day, said.source, said.text) == (news.published, news.url, "")
        assert not found[_SAP].announcements
        assert night.asked_documents == [[_TOTAL], [_TOTAL]]

    def test_report_not_found_is_not_replaced_by_another(self, night: _Night) -> None:
        early = self._filed(date(2026, 6, 30), "ancien")
        night.documents[french_accounts.HALF_YEAR_REPORTS] = [early]
        assert night.run()[_TOTAL].history.quarters[0].filing == Filing(TODAY, "")

    @pytest.mark.parametrize("error", [DownloadError("panne"), ValueError("liste illisible")])
    def test_site_down_keeps_the_company_without_its_link(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        def fail(*_: object) -> list[french_accounts.Filing]:
            raise error

        monkeypatch.setattr(french_accounts, "list_documents", fail)
        assert night.run()[_TOTAL].history.quarters
        assert "documents français absents" in str(night.report.problems)


def test_candidates_go_through_the_search(night: _Night) -> None:
    """Des ventes stables n'ont rien d'une idée : elles sont lues, comptées, et écartées."""
    steps = find_ideas(night.run().values(), TODAY, {"EUR": 1.0}).steps[Market.WORLD]
    assert (steps.examined, steps.fallen, steps.growing) == (3, 3, 0)
