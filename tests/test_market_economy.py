"""Tests des chiffres officiels de l'économie : lecture la nuit, assemblage et fichier publié."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_economy import (
    UnreadableEconomy,
    read_economy,
    write_economy,
)
from modules.portfolio.entities.economy import (
    Country,
    Crowd,
    Direction,
    EconomyBook,
    Inflation,
    Level,
    Storage,
    Zone,
)
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.update_economy import update_economy
from scripts.market_data import __main__ as night_job
from scripts.market_data import (
    datasets,
    economy,
    futures_positions,
    gas_storage,
    living_costs,
    oil_storage,
    sources,
    state_rates,
    web,
)
from scripts.market_data.datasets import ECONOMY, InvalidDataset, check_dataset
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from tests._economy import (
    MONTH,
    STORAGE_DAY,
    economy_book,
    euro_rates,
    level,
    position,
    rates,
)
from tests._statements import TODAY

Answers = Mapping[str, str]


@pytest.fixture
def report() -> SourceReport:
    return SourceReport()


def _site(answers: Answers, asked: list[str] | None = None) -> Callable[..., io.BytesIO]:
    """Faux Internet : la première réponse dont la clé est dans l'adresse demandée."""

    def download(url: str, host: str, max_bytes: int, **options: Any) -> io.BytesIO:
        del options
        assert url.startswith(f"https://{host}/") and max_bytes > 0
        if asked is not None:
            asked.append(url)
        text = next(answer for part, answer in answers.items() if part in url)
        return io.BytesIO(text.encode("utf-8"))

    return download


# ─── Taux ─────────────────────────────────────────────────────────────────────


def _ecb(*rows: tuple[str, str, str]) -> str:
    lines = [f"YC.B.U2.EUR.4F.G_N_A.SV_C_YM.{name},{day},{value}" for name, day, value in rows]
    return "\n".join(["KEY,TIME_PERIOD,OBS_VALUE", *lines])


_CURVE = _ecb(
    ("SR_3M", "2025-12-23", "1.96"),
    ("SR_3M", "2026-12-24", "2.79"),
    ("SR_2Y", "2025-12-23", "2.12"),
    ("SR_2Y", "2026-12-24", "3.03"),
    ("SR_10Y", "2025-12-23", "2.96"),
    ("SR_10Y", "2026-12-24", "3.3"),
)
_POLICY = _ecb(("LEV", "2025-12-25", "2"), ("LEV", "2026-12-25", "2.75"))


class TestEuroRates:
    def test_last_rates_and_those_of_a_year_ago(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        asked: list[str] = []
        site = _site({"/YC/": _CURVE, "/FM/": _POLICY}, asked)
        monkeypatch.setattr(state_rates, "download", site)
        found = state_rates.read_euro_rates(TODAY, report)
        assert found.zone is Zone.EURO_AREA and found.real is None
        # Le 24 décembre 2025 n'est pas connu : c'est le jour d'avant qui sert.
        assert found.ten_years == Level(date(2026, 12, 24), 0.033, 0.0296)
        assert (found.short.value, found.two_years.value) == (0.0279, 0.0303)
        assert found.policy == Level(date(2026, 12, 25), 0.0275, 0.02)
        # Rien d'inutile n'est demandé : un peu plus d'un an.
        assert all("startPeriod=2025-12-" in url for url in asked)

    def test_the_figures_of_the_bank_are_not_rounded(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        curve = _CURVE.replace(",3.3", ",3.3012345678")
        monkeypatch.setattr(state_rates, "download", _site({"/YC/": curve, "/FM/": _POLICY}))
        found = state_rates.read_euro_rates(TODAY, report)
        assert found.ten_years.value == 0.033012345678

    @pytest.mark.parametrize(
        ("curve", "said"),
        [
            (_ecb(("SR_3M", "2026-12-24", "2.79")), "incomplets"),
            (_CURVE.replace("KEY,", "CODE,"), "colonnes"),
            (_CURVE.replace("2026-12-24", "2026-12-01"), "trop anciens"),
            (_CURVE.replace("3.3", "NaN"), "illisible"),
            (_CURVE.replace("3.3", "élevé"), "could not convert"),
            ("<html>Maintenance</html>", "incomplets"),
        ],
    )
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, curve: str, said: str
    ) -> None:
        site = _site({"/YC/": curve, "/FM/": _POLICY})
        monkeypatch.setattr(state_rates, "download", site)
        with pytest.raises(ValueError, match=said):
            state_rates.read_euro_rates(TODAY, report)


_TREASURY = {
    "2025/all?type=daily_treasury_yield_curve": (
        'Date,"1 Mo","3 Mo","2 Yr","10 Yr"\n12/24/2025,3.70,3.69,3.47,4.15\n'
    ),
    # La durée d'un mois et demi est arrivée en cours d'année : vide avant.
    "2026/all?type=daily_treasury_yield_curve": (
        'Date,"1 Mo","1.5 Month","3 Mo","2 Yr","10 Yr"\n'
        "12/24/2026,4.40,4.41,4.46,4.85,5.04\n01/02/2026,3.70,,3.65,3.47,4.19\n"
    ),
    "2025/all?type=daily_treasury_real_yield_curve": 'Date,"5 YR","10 YR"\n12/24/2025,1.40,1.91\n',
    "2026/all?type=daily_treasury_real_yield_curve": 'Date,"5 YR","10 YR"\n12/24/2026,2.6,2.87\n',
}


def _site_without(
    answers: Answers, year: int, error: web.DownloadError | None = None
) -> Callable[..., io.BytesIO]:
    """Faux Internet où le fichier d'une année n'existe pas, ou donne une autre erreur."""
    known = _site(answers)

    def download(url: str, host: str, max_bytes: int, **options: Any) -> io.BytesIO:
        if f"/{year}/all" in url:
            raise error or web.MissingFileError("réponse 404")
        return known(url, host, max_bytes, **options)

    return download


class TestDollarRates:
    def test_both_curves(self, monkeypatch: pytest.MonkeyPatch, report: SourceReport) -> None:
        monkeypatch.setattr(state_rates, "download", _site(_TREASURY))
        assert state_rates.read_dollar_rates(TODAY, report) == rates()

    def test_a_missing_curve_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        no_real = {part: text.replace("10 YR", "20 YR") for part, text in _TREASURY.items()}
        monkeypatch.setattr(state_rates, "download", _site(no_real))
        with pytest.raises(ValueError, match="trop anciens : None"):
            state_rates.read_dollar_rates(TODAY, report)

    def test_a_web_page_instead_of_a_file_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        monkeypatch.setattr(state_rates, "download", _site({"treasury": "<html>\n</html>"}))
        with pytest.raises(ValueError, match="colonnes"):
            state_rates.read_dollar_rates(TODAY, report)

    def test_the_first_days_of_a_year_have_no_file_yet(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        monkeypatch.setattr(state_rates, "download", _site_without(_TREASURY, 2027))
        # Le taux d'il y a un an vient alors d'un troisième fichier, celui de 2025.
        assert state_rates.read_dollar_rates(date(2027, 1, 3), report) == rates()

    def test_a_year_still_without_any_file_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        monkeypatch.setattr(state_rates, "download", _site_without(_TREASURY, 2027))
        with pytest.raises(ValueError, match="trop anciens : 2026-12-24"):
            state_rates.read_dollar_rates(date(2027, 1, 4), report)

    def test_a_past_year_without_its_file_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        monkeypatch.setattr(state_rates, "download", _site_without(_TREASURY, 2025))
        with pytest.raises(web.MissingFileError):
            state_rates.read_dollar_rates(TODAY, report)

    def test_a_breakdown_is_not_a_missing_file(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        broken = _site_without(_TREASURY, 2027, web.DownloadError("réponse 503"))
        monkeypatch.setattr(state_rates, "download", broken)
        with pytest.raises(web.DownloadError, match="503"):
            state_rates.read_dollar_rates(date(2027, 1, 3), report)


# ─── Prix et croissance ───────────────────────────────────────────────────────


def _eurostat(values: Mapping[str, float], **changes: Any) -> str:
    answer = {
        "id": ["freq", "unit", "coicop18", "geo", "time"],
        "size": [1, 1, 1, 2, 3],
        "dimension": {
            "geo": {"category": {"index": {"EA": 0, "FR": 1}}},
            "time": {"category": {"index": {"2025-11": 0, "2026-10": 1, "2026-11": 2}}},
        },
        "value": values,
    }
    return json.dumps({**answer, **changes})


class TestEuroInflation:
    def test_each_place_keeps_its_own_months(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        # La France n'a pas encore publié novembre.
        text = _eurostat({"0": 2.1, "1": 3.5, "2": 3.7, "3": 0.9, "4": 3})
        monkeypatch.setattr(living_costs, "download", _site({"eurostat": text}))
        assert living_costs.read_euro_inflation(report) == (
            Inflation("EA", Level(MONTH, 0.037, 0.021)),
            Inflation("FR", Level(date(2026, 10, 31), 0.03, None)),
        )

    @pytest.mark.parametrize(
        "text",
        [
            _eurostat({}),
            _eurostat({"0": 2.1}, size=[1, 1, 2, 2, 3]),
            _eurostat({"0": 2.1}, id=["time", "geo"]),
            _eurostat({"2": "3,7"}),  # type: ignore[dict-item]
            _eurostat({"2": 3.7}, dimension={}),
            "{}",
            "[]",
        ],
    )
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, text: str
    ) -> None:
        monkeypatch.setattr(living_costs, "download", _site({"eurostat": text}))
        with pytest.raises(ValueError, match="Eurostat|illisible"):
            living_costs.read_euro_inflation(report)


def _bls(months: Mapping[str, str], status: str = "REQUEST_SUCCEEDED") -> str:
    rows = [
        {"year": month[:4], "period": f"M{month[5:]}", "value": value}
        for month, value in months.items()
    ]
    return json.dumps({"status": status, "Results": {"series": [{"data": rows}]}})


class TestAmericanInflation:
    def test_the_yearly_change_is_computed(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        months = {"2026-11": "336.0", "2025-11": "320.0", "2024-11": "312.5"}
        monkeypatch.setattr(living_costs, "download", _site({"bls": _bls(months)}))
        assert living_costs.read_american_inflation(TODAY, report) == (
            Inflation("US", Level(MONTH, 0.05, 0.024)),
        )

    def test_a_month_without_any_survey_is_skipped(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        """En octobre 2025, l'administration américaine était fermée : aucun relevé."""
        months = {"2026-10": "335", "2026-09": "330", "2025-10": "-", "2025-09": "320"}
        monkeypatch.setattr(living_costs, "download", _site({"bls": _bls(months)}))
        ((found),) = living_costs.read_american_inflation(TODAY, report)
        assert found.level == Level(date(2026, 9, 30), 0.0312, None)

    @pytest.mark.parametrize(
        "text",
        [
            _bls({"2026-11": "336.0"}, status="REQUEST_NOT_PROCESSED"),
            _bls({"2026-11": "336.0"}),
            _bls({}),
            '{"status": "REQUEST_SUCCEEDED", "Results": {}}',
            "[]",
        ],
    )
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, text: str
    ) -> None:
        monkeypatch.setattr(living_costs, "download", _site({"bls": text}))
        with pytest.raises(ValueError, match="BLS|États-Unis"):
            living_costs.read_american_inflation(TODAY, report)


def _indicator(*rows: tuple[str, str, float | None]) -> str:
    countries = [{"country": {"id": code}, "date": year, "value": n} for code, year, n in rows]
    return json.dumps([{"page": 1}, countries])


class TestCountries:
    def test_growth_and_prices_can_be_of_two_different_years(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        answers = {
            "KD.ZG": _indicator(("XC", "2025", 1.4), ("US", "2025", 2.16), ("IN", "2025", 7.82)),
            "TOTL.ZG": _indicator(("US", "2024", 2.95), ("XC", "2025", 2.1), ("IN", "2025", None)),
        }
        monkeypatch.setattr(living_costs, "download", _site(answers))
        assert living_costs.read_countries(report) == (
            Country("US", 2025, 0.0216, 2024, 0.0295),
            Country("EA", 2025, 0.014, 2025, 0.021),
            Country("IN", 2025, 0.0782, None, None),
        )

    @pytest.mark.parametrize("text", ['[{"message": []}]', _indicator(("ZZ", "2025", 1.0)), "{}"])
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, text: str
    ) -> None:
        monkeypatch.setattr(living_costs, "download", _site({"worldbank": text}))
        with pytest.raises(ValueError, match="Banque mondiale"):
            living_costs.read_countries(report)

    def test_no_country_at_all(self, monkeypatch: pytest.MonkeyPatch, report: SourceReport) -> None:
        site = _site({"worldbank": _indicator()})
        monkeypatch.setattr(living_costs, "download", site)
        with pytest.raises(ValueError, match="aucun pays"):
            living_costs.read_countries(report)


# ─── Paris des fonds et réserve de gaz ────────────────────────────────────────


def _weeks(asked: Any, code: str, nets: list[int], opened: int = 1_000) -> list[dict[str, str]]:
    """Un relevé par semaine, du plus ancien au plus récent."""
    last = date(2026, 12, 22)
    return [
        {
            "report_date_as_yyyy_mm_dd": f"{last - timedelta(weeks=len(nets) - 1 - rank)}T00:00:00",
            "cftc_contract_market_code": code,
            "open_interest_all": str(opened),
            asked.bought: str(500 + net),
            asked.sold: "500",
        }
        for rank, net in enumerate(nets)
    ]


def _cftc(rows: Mapping[str, list[dict[str, str]]]) -> Answers:
    return {asked.dataset: json.dumps(rows.get(asked.dataset, [])) for asked in _REPORTS}


_REPORTS = futures_positions._REPORTS
_GOODS, _MONEY = _REPORTS


class TestPositions:
    def test_the_last_week_is_ranked_among_the_others(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        answers = _cftc(
            {
                # L'or n'a jamais été aussi acheté ; le real est au milieu.
                _GOODS.dataset: _weeks(_GOODS, "088691", [*range(1, 150), 400]),
                _MONEY.dataset: _weeks(_MONEY, "102741", [*range(-60, 60), -1]),
            }
        )
        asked: list[str] = []
        monkeypatch.setattr(futures_positions, "download", _site(answers, asked))
        gold, real = futures_positions.read_positions(TODAY, report)
        assert (gold.topic, gold.net, gold.rank) == (Topic.GOLD, 0.4, 1.0)
        assert gold.crowd is Crowd.MORE_BUYING and gold.day == date(2026, 12, 22)
        assert real.topic is Topic.REAL and real.crowd is Crowd.USUAL
        assert 0.4 < real.rank < 0.6
        assert all("2023-12-" in url for url in asked)
        assert "13 sujets sans position" in " ".join(report.problems)

    def test_three_crops_count_as_one_bet(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        """Un marché dix fois plus gros pèse dix fois plus, et une semaine incomplète est ôtée."""
        rows = [
            *_weeks(_GOODS, "001602", [0] * 120),
            *_weeks(_GOODS, "002602", [1_000] * 119, opened=10_000),
            *_weeks(_GOODS, "005602", [0] * 120),
        ]
        monkeypatch.setattr(futures_positions, "download", _site(_cftc({_GOODS.dataset: rows})))
        ((crops),) = futures_positions.read_positions(TODAY, report)
        assert crops.topic is Topic.AGRICULTURE
        assert crops.net == round(1_000 / 12_000, 4)

    @pytest.mark.parametrize(
        ("rows", "said"),
        [
            ([], "aucune position"),
            (_weeks(_GOODS, "088691", [1] * 103), "aucune position"),
            (_weeks(_GOODS, "088691", [1] * 120, opened=0), "aucune position"),
            ([{"cftc_contract_market_code": "088691"}], "illisible"),
            (["texte"], "illisible"),
        ],
    )
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, rows: Any, said: str
    ) -> None:
        monkeypatch.setattr(futures_positions, "download", _site(_cftc({_GOODS.dataset: rows})))
        with pytest.raises(ValueError, match=said):
            futures_positions.read_positions(TODAY, report)


def _gas(usual: Any = 3_000, weeks: Any = (("2026-12-11", 3_300), ("2026-12-18", 3_150))) -> str:
    country = {"name": "total lower 48 states", "calculated": {"5yr-avg": usual}, "data": weeks}
    return "\ufeff" + json.dumps({"series": [{"name": "east region"}, country]})


class TestGas:
    def test_the_last_week_against_its_five_year_average(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        monkeypatch.setattr(gas_storage, "download", _site({"ngs": _gas()}))
        found = gas_storage.read_gas_storage(TODAY, report)
        assert found == Storage(date(2026, 12, 18), 0.05)

    @pytest.mark.parametrize(
        ("week", "said"),
        [
            (("2026-12-05", 3_150), "gaz : relevé daté du 2026-12-05"),
            (("2026-12-27", 3_150), "gaz : relevé daté du 2026-12-27"),
            # 80 % de moins et le double passent encore.
            (("2026-12-18", 597), "gaz : réserve impossible"),
            (("2026-12-18", 6_003), "gaz : réserve impossible"),
        ],
    )
    def test_a_reading_out_of_date_or_out_of_scale_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, week: Any, said: str
    ) -> None:
        monkeypatch.setattr(gas_storage, "download", _site({"ngs": _gas(weeks=[week])}))
        with pytest.raises(ValueError, match=said):
            gas_storage.read_gas_storage(TODAY, report)

    @pytest.mark.parametrize(
        ("week", "expected"),
        [
            (("2026-12-06", 3_150), Storage(date(2026, 12, 6), 0.05)),
            (("2026-12-18", 600), Storage(date(2026, 12, 18), -0.8)),
            (("2026-12-18", 6_000), Storage(date(2026, 12, 18), 1.0)),
        ],
    )
    def test_a_late_or_unusual_reading_still_counts(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, week: Any, expected: Storage
    ) -> None:
        monkeypatch.setattr(gas_storage, "download", _site({"ngs": _gas(weeks=[week])}))
        assert gas_storage.read_gas_storage(TODAY, report) == expected

    @pytest.mark.parametrize(
        "text", ["{}", '{"series": []}', _gas(usual=0), _gas(usual=None), _gas(weeks=())]
    )
    def test_strange_answers_are_refused(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, text: str
    ) -> None:
        monkeypatch.setattr(gas_storage, "download", _site({"ngs": text}))
        with pytest.raises(ValueError, match="gaz|empty"):
            gas_storage.read_gas_storage(TODAY, report)


# ─── Ce que les chiffres veulent dire ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("now", "before", "expected"),
    [
        (0.03, 0.02, Direction.UP),
        (0.02, 0.03, Direction.DOWN),
        (0.0301, 0.03, Direction.STABLE),
        (0.03, None, Direction.UNKNOWN),
    ],
)
def test_a_small_move_is_not_a_direction(
    now: float, before: float | None, expected: Direction
) -> None:
    assert level(now, before).direction is expected


def test_an_inverted_curve() -> None:
    assert not rates().is_inverted
    assert rates(two_years=level(0.06)).is_inverted


@pytest.mark.parametrize(
    ("rank", "expected"),
    [(0.0, Crowd.LESS_BUYING), (0.5, Crowd.USUAL), (0.89, Crowd.USUAL), (0.9, Crowd.MORE_BUYING)],
)
def test_only_unusual_weeks_are_called_crowded(rank: float, expected: Crowd) -> None:
    assert position(rank=rank).crowd is expected


class TestUpdate:
    def test_a_silent_source_keeps_its_figures(self) -> None:
        fresh = EconomyBook(rates=(rates(ten_years=level(0.06)),))
        book = update_economy(economy_book(), fresh, TODAY)
        assert [found.zone for found in book.rates] == [Zone.EURO_AREA, Zone.UNITED_STATES]
        assert book.rates[1].ten_years.value == 0.06
        assert replace(book, rates=()) == replace(economy_book(), rates=())

    def test_old_figures_disappear_each_at_its_own_pace(self) -> None:
        def after(days: int) -> EconomyBook:
            return update_economy(economy_book(), EconomyBook(), TODAY + timedelta(days=days))

        assert after(10) == economy_book()
        month = after(40)
        assert not (month.rates or month.positions)
        assert month.gas is month.oil is month.oil_emergency is None
        assert month.inflation and month.countries
        season = after(130)
        assert not season.inflation and season.countries
        assert after(4 * 365).is_empty

    @pytest.mark.parametrize("name", ["gas", "oil", "oil_emergency"])
    @pytest.mark.parametrize("day", [STORAGE_DAY, TODAY], ids=["corrigé", "suivant"])
    def test_each_storage_is_replaced_alone(self, name: str, day: date) -> None:
        newer = Storage(day, 0.2)
        book = update_economy(economy_book(), EconomyBook(**{name: newer}), TODAY)  # type: ignore[arg-type]
        assert book == replace(economy_book(), **{name: newer})  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["gas", "oil", "oil_emergency"])
    def test_an_older_storage_never_takes_the_place_of_a_newer_one(self, name: str) -> None:
        """Il suffit d'une case vide dans le fichier de cette nuit."""
        older = Storage(STORAGE_DAY - timedelta(weeks=1), 0.2)
        fresh = EconomyBook(**{name: older})  # type: ignore[arg-type]
        assert update_economy(economy_book(), fresh, TODAY) == economy_book()

    def test_a_country_that_leaves_the_list_leaves_the_page(self) -> None:
        only = (Country("US", 2025, 0.0216, 2024, 0.0295),)
        assert update_economy(economy_book(), EconomyBook(countries=only), TODAY).countries == only


class TestFile:
    def test_written_then_read_again(self) -> None:
        content = json.loads(json.dumps(write_economy(economy_book())))
        assert read_economy(content, TODAY) == economy_book()

    @pytest.mark.parametrize(
        "book",
        [
            EconomyBook(),
            replace(economy_book(), rates=(rates(), rates())),
            replace(economy_book(), rates=(rates(short=level(2.75)),)),
            replace(economy_book(), rates=(rates(real=level(0.02, -0.5)),)),
            replace(economy_book(), rates=(rates(short=level(0.02, day=date(2027, 1, 1))),)),
            replace(economy_book(), inflation=(Inflation("France", level(0.02)),)),
            replace(economy_book(), inflation=(Inflation("FR", level(37.0)),)),
            replace(economy_book(), countries=(Country("US", 2027, 0.02, None, None),)),
            replace(economy_book(), countries=(Country("US", 2025, 0.02, 2024, None),)),
            replace(economy_book(), countries=(Country("US", 2025, 21.6, None, None),)),
            replace(economy_book(), positions=(position(), position())),
            replace(economy_book(), positions=(position(net=-14.0),)),
            replace(economy_book(), positions=(position(rank=1.2),)),
            replace(economy_book(), gas=Storage(TODAY, 6.6)),
            replace(economy_book(), gas=Storage(TODAY + timedelta(days=1), 0.1)),
            replace(economy_book(), oil=Storage(TODAY, -39.2)),
            replace(economy_book(), oil=Storage(TODAY + timedelta(days=1), 0.1)),
            replace(economy_book(), oil_emergency=Storage(TODAY, 6.6)),
            replace(economy_book(), oil_emergency=Storage(TODAY + timedelta(days=1), 0.1)),
        ],
    )
    def test_impossible_figures_are_refused(self, book: EconomyBook) -> None:
        content = json.loads(json.dumps(write_economy(book)))
        with pytest.raises(UnreadableEconomy):
            read_economy(content, TODAY)

    @pytest.mark.parametrize(
        "content",
        [
            None,
            [],
            {},
            {"version": 1, "book": {}},
            {"version": 1, "book": {**write_economy(economy_book())["book"], "rates": "x"}},
        ],
    )
    def test_strange_files_are_refused(self, content: Any) -> None:
        with pytest.raises(UnreadableEconomy):
            read_economy(content, TODAY)

    def test_the_night_checks_it_like_the_application(self, tmp_path: Path) -> None:
        path = tmp_path / ECONOMY.file_name()
        write_json(path, write_economy(economy_book()))
        check_dataset(path, ECONOMY, TODAY)
        content = write_economy(economy_book())
        content["book"]["gas"]["from_usual"] = 66.2
        write_json(path, content)
        with pytest.raises(InvalidDataset):
            check_dataset(path, ECONOMY, TODAY)

    @pytest.mark.parametrize("limit", ["LARGEST_FILE", "LARGEST_CONTENT"])
    def test_a_file_too_large_for_the_application_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, limit: str
    ) -> None:
        path = tmp_path / ECONOMY.file_name()
        write_json(path, write_economy(economy_book()))
        monkeypatch.setattr(datasets, limit, 100)
        with pytest.raises(InvalidDataset, match="trop gros"):
            check_dataset(path, ECONOMY, TODAY)
        # Ce que seule la nuit relit n'a pas cette limite.
        check_dataset(path, replace(ECONOMY, night_only=True), TODAY)


class TestNight:
    """Huit sources, un seul fichier : celle qui se tait n'efface rien."""

    @staticmethod
    def _run(monkeypatch: pytest.MonkeyPatch, folder: Path, *down: str) -> night_job._Night:
        def answer(name: str, found: Any) -> Callable[..., Any]:
            def read(*_: Any) -> Any:
                if name in down:
                    raise web.DownloadError("panne")
                return found

            return read

        known = economy_book()
        euro, dollar = known.inflation
        for module, name, found in (
            (state_rates, "read_euro_rates", euro_rates()),
            (state_rates, "read_dollar_rates", rates()),
            (living_costs, "read_euro_inflation", (euro,)),
            (living_costs, "read_american_inflation", (dollar,)),
            (living_costs, "read_countries", known.countries),
            (futures_positions, "read_positions", known.positions),
            (gas_storage, "read_gas_storage", known.gas),
            (
                oil_storage,
                "read_oil_storage",
                EconomyBook(oil=known.oil, oil_emergency=known.oil_emergency),
            ),
        ):
            monkeypatch.setattr(module, name, answer(name, found))
        night = night_job._Night(TODAY, TODAY, TODAY, folder, licence_max_age=36_500)
        night_job._update_economy(night)
        return night

    def test_everything_answers(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self._run(monkeypatch, tmp_path)
        written = read_json(tmp_path / ECONOMY.file_name())
        assert read_economy(written, TODAY) == economy_book()

    def test_oil_and_gas_do_not_fall_together(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        for down, lost, kept in (
            ("read_oil_storage", "eia_oil", "eia"),
            ("read_gas_storage", "eia", "eia_oil"),
        ):
            folder = tmp_path / lost
            folder.mkdir()
            night = self._run(monkeypatch, folder, down)
            assert night.reports[lost].status.value == "failed"
            assert night.reports[kept].status.value == "success"
            found = read_economy(read_json(folder / ECONOMY.file_name()), TODAY)
            assert (found.gas is None) is (lost == "eia")
            assert (found.oil is found.oil_emergency is None) is (lost == "eia_oil")
            told = night.reports["economy"].coverage
            is_oil = int(lost != "eia_oil")
            assert (told["gas"], told["oil"], told["oil_emergency"]) == (1 - is_oil, is_oil, is_oil)

    def test_a_source_down_keeps_the_figures_of_yesterday(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / ECONOMY.file_name()
        yesterday = Storage(date(2026, 12, 11), 0.01)
        write_json(path, write_economy(replace(economy_book(), gas=yesterday)))
        night = self._run(monkeypatch, tmp_path, "read_gas_storage")
        assert read_economy(read_json(path), TODAY) == replace(economy_book(), gas=yesterday)
        read = {source.name for source in (*sources.ECONOMY_INPUTS, sources.ECONOMY)}
        states = {name: night.reports[name].status.value for name in read}
        assert states.pop("eia") == "failed"
        assert set(states.values()) == {"success"}

    def test_a_damaged_file_does_not_stop_every_night_to_come(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / ECONOMY.file_name()
        write_json(path, {"version": 0})
        self._run(monkeypatch, tmp_path)
        assert read_economy(read_json(path), TODAY) == economy_book()

    def test_nothing_at_all_is_a_failure(self, tmp_path: Path, report: SourceReport) -> None:
        with pytest.raises(ValueError, match="aucun chiffre récent"):
            economy.prepare_economy(tmp_path, TODAY, report, ())
        assert not (tmp_path / ECONOMY.file_name()).exists()


def test_the_strictest_licence_is_the_one_of_the_file() -> None:
    assert sources.ECONOMY.licence is sources.Licence.RESTRICTED
    assert "BLS.gov cannot vouch for the data" in sources.BLS.notice("2026")
