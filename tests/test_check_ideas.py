"""Tests de la vérification sur le passé : rien ne vient du futur, et aucun raté n'est oublié."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.entities.idea import Obstacle
from scripts.check_ideas.declarations import Declared
from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.past_prices import PastPrices, read_past_prices, unpack
from scripts.check_ideas.replay import Filer, Moment, as_known, keep_needed, read_filers, replay
from scripts.check_ideas.verdict import COSTS, judge, once_a_year

_CIK = 77
_DAY = date(2019, 9, 30)
_FILER = Filer(_CIK, "3570", {"GROWING INC"}, {"GROW"}, date(2016, 5, 1), date(2020, 11, 1))
_FLOWS = {
    "Revenues": 1.0,
    "OperatingIncomeLoss": 0.2,
    "NetIncomeLoss": 0.15,
    "NetCashProvidedByUsedInOperatingActivities": 0.2,
}


# ─── Une société inventée ─────────────────────────────────────────────────────


def _quarter_ends(first_year: int, last_year: int) -> list[date]:
    ends = ((3, 31), (6, 30), (9, 30), (12, 31))
    return [date(year, *end) for year in range(first_year, last_year + 1) for end in ends]


def _page(growth: float = 1.5, sales_tag: str = "Revenues", until: int = 2020) -> dict[str, Any]:
    """Une société dont les ventes sont multipliées par `growth` chaque année.

    Chaque trimestre sort trente-cinq jours après sa fin. L'exercice entier, qui permet de calculer
    le quatrième, sort avec lui.
    """
    tags: dict[str, dict[str, list[dict[str, Any]]]] = {}

    def add(tag: str, unit: str, value: float, start: date | None, end: date) -> None:
        filed = end + timedelta(35)
        row = {
            "end": end.isoformat(),
            "val": value,
            "accn": f"0000000077-{filed:%y}-{filed:%m%d}00",
            "form": "10-K" if end.month == 12 else "10-Q",
            "filed": filed.isoformat(),
        }
        if start is not None:
            row["start"] = start.isoformat()
        tags.setdefault(tag, {}).setdefault(unit, []).append(row)

    for end in _quarter_ends(2016, until):
        first_day = date(end.year, 1, 1)
        yearly = 200e6 * growth ** (end.year - 2016)
        quarters = end.month // 3
        start = date(end.year, end.month - 2, 1)
        for tag, share in _FLOWS.items():
            name = sales_tag if tag == "Revenues" else tag
            if end.month != 12:
                add(name, "USD", yearly * share, start, end)
            if quarters > 1:
                add(name, "USD", yearly * share * quarters, first_day, end)
        add("Assets", "USD", 1e9, None, end)
        if end.month != 12:
            add("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", 50e6, start, end)
    return {
        "entityName": "Growing Inc",
        "facts": {"us-gaap": {tag: {"units": units} for tag, units in tags.items()}},
    }


def _prices(last: date = date(2020, 12, 31), after: float = 90.0) -> dict[date, float]:
    """100 jusqu'à l'été 2019, 60 fin septembre, puis `after`."""
    prices = {}
    day = date(2019, 1, 1)
    while day <= last:
        if day.weekday() < 5:
            fallen = max(60.0, 100 - max((day - date(2019, 7, 31)).days, 0))
            prices[day] = fallen if day <= _DAY + timedelta(30) else after
        day += timedelta(1)
    return prices


def _replayed(
    page: Mapping[str, Any], prices: Mapping[date, float], **changes: Any
) -> list[Moment]:
    options = {"days": [_DAY], "is_control": False, **changes}
    return list(replay(_FILER, keep_needed(page), prices, **options))


# ─── Le tri d'autrefois ───────────────────────────────────────────────────────


class TestReplay:
    def test_an_idea_of_the_past_is_found_and_followed_for_a_year(self) -> None:
        (moment,) = _replayed(_page(), _prices())
        assert moment.is_idea and moment.fell and moment.grew and moment.obstacles == ()
        assert moment.growth == pytest.approx(0.5)
        assert moment.next_growth == pytest.approx(0.5)
        assert moment.gain == pytest.approx(90 / 60 - 1)
        assert not moment.vanished

    def test_it_is_bought_after_the_decision_never_at_the_price_that_made_it(self) -> None:
        (moment,) = _replayed(_page(), _prices())
        assert moment.bought == date(2019, 10, 1) > moment.day
        assert moment.sold == date(2020, 9, 30)

    def test_what_was_published_later_changes_nothing(self) -> None:
        """Des comptes corrigés après coup, catastrophiques, et des cours tout autres."""
        page = _page()
        ruined = _page()
        for content in ruined["facts"]["us-gaap"].values():
            for rows in content["units"].values():
                rows += [
                    {
                        **row,
                        "val": -row["val"],
                        "filed": "2019-10-01",
                        "accn": "0000000077-19-999999",
                    }
                    for row in rows
                    if row["end"] <= "2019-06-30"
                ]
        expected = _replayed(page, _prices())[0]
        crashed = {day: price if day <= _DAY else 1.0 for day, price in _prices().items()}
        found = _replayed(ruined, crashed)[0]
        assert expected.signals and found.signals == expected.signals
        assert found.signals[Signal.NEAR_HIGH] == pytest.approx(0.6)
        assert (found.is_idea, found.growth, found.bought) == (
            True,
            expected.growth,
            expected.bought,
        )
        assert found.gain < expected.gain

    @pytest.mark.parametrize(("sic", "is_compared"), [("3570", True), ("6798", False)])
    def test_real_estate_is_not_compared(self, sic: str, is_compared: bool) -> None:
        filer = replace(_FILER, sic=sic)
        (moment,) = replay(filer, keep_needed(_page()), _prices(), [_DAY], True)
        assert (moment.signals is not None) is is_compared

    def test_what_was_declared_reaches_the_signals(self) -> None:
        prices = _prices()
        # Un mercredi : du lundi 12, à 88, au jeudi 15, à 85.
        declared = Declared((date(2019, 8, 14),), (date(2019, 9, 18),))
        market = {day: 100.0 for day in prices}
        (moment,) = _replayed(_page(), prices, days=[_DAY], declared=declared, market=market)
        assert moment.signals is not None
        assert moment.signals[Signal.INSIDER_PURCHASE] == 1.0
        assert moment.signals[Signal.RESULTS_REACTION] == pytest.approx(85 / 88 - 1)
        (without,) = _replayed(_page(), prices, days=[_DAY])
        assert without.signals is not None and Signal.INSIDER_PURCHASE not in without.signals

    def test_the_accounts_of_a_day_are_those_published_by_then(self) -> None:
        known = as_known(keep_needed(_page()), date(2017, 8, 3))
        rows = known["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
        assert max(row["filed"] for row in rows) <= "2017-08-03"
        assert max(row["end"] for row in rows) == "2017-03-31"

    def test_a_share_that_vanishes_counts_with_its_last_price(self) -> None:
        prices = _prices(last=date(2020, 2, 3), after=6.0)
        (moment,) = _replayed(_page(), prices)
        assert moment.vanished and moment.sold == date(2020, 2, 3)
        assert moment.gain == pytest.approx(-0.9)

    def test_a_hole_in_the_prices_is_not_a_disappearance(self) -> None:
        """L'action n'a pas de cours pendant deux mois, puis elle en a de nouveau."""
        hole = (date(2020, 8, 15), date(2020, 10, 15))
        prices = {day: price for day, price in _prices().items() if not hole[0] < day < hole[1]}
        (moment,) = _replayed(_page(), prices)
        assert not moment.vanished and moment.sold <= hole[0]

    def test_a_reason_seen_at_the_time_rules_it_out(self) -> None:
        page = _page()
        for rows in page["facts"]["us-gaap"]["OperatingIncomeLoss"]["units"].values():
            for row in rows:
                row["val"] = -row["val"]
        (moment,) = _replayed(page, _prices())
        assert not moment.is_idea and Obstacle.OPERATING_LOSS in moment.obstacles

    def test_a_share_that_did_not_fall_is_only_kept_at_random(self) -> None:
        steady = dict.fromkeys(_prices(), 100.0)
        assert _replayed(_page(), steady) == []
        (moment,) = _replayed(_page(), steady, is_control=True)
        assert (moment.fell, moment.grew, moment.is_idea) == (False, True, False)

    def test_the_last_six_months_and_the_trade_are_kept(self) -> None:
        """De 100 fin mars à 60 fin septembre."""
        (moment,) = _replayed(_page(), _prices())
        assert moment.half_year == pytest.approx(-0.4) and moment.sic == _FILER.sic
        later = {day: price if day <= _DAY else 1.0 for day, price in _prices().items()}
        assert _replayed(_page(), later)[0].half_year == moment.half_year

    def test_a_jump_nobody_explains_gives_no_trend(self) -> None:
        """Le cours de départ, un vendredi, est deux fois celui du lundi. Division ou chute ?"""
        monday = date(2019, 4, 1)
        halved = {day: price * (2 if day < monday else 1) for day, price in _prices().items()}
        page = _page()
        (fall,) = _replayed(page, halved)
        assert fall.half_year == pytest.approx(-0.7)
        del page["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]
        (unsure,) = _replayed(page, halved)
        assert unsure.half_year is None

    def test_sound_accounts_do_not_need_a_fall(self) -> None:
        (idea,) = _replayed(_page(), _prices())
        steady = dict.fromkeys(_prices(), 100.0)
        (calm,) = _replayed(_page(), steady, is_control=True)
        assert idea.is_sound and calm.is_sound and not calm.is_idea
        page = _page()
        for rows in page["facts"]["us-gaap"]["OperatingIncomeLoss"]["units"].values():
            for row in rows:
                row["val"] = -row["val"]
        (losing,) = _replayed(page, steady, is_control=True)
        assert losing.is_sound is False and losing.obstacles == ()

    def test_unclear_accounts_are_not_bad_accounts(self) -> None:
        page = _page()
        del page["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]
        (moment,) = _replayed(page, dict.fromkeys(_prices(), 100.0), is_control=True)
        assert moment.is_sound is None

    def test_without_recent_accounts_or_prices_there_is_nothing(self) -> None:
        assert _replayed(_page(until=2018), _prices()) == []
        assert _replayed(_page(), _prices(last=_DAY - timedelta(8))) == []

    def test_sales_under_their_old_name_are_read(self) -> None:
        (moment,) = _replayed(_page(sales_tag="SalesRevenueNet"), _prices())
        assert moment.is_idea and moment.growth == pytest.approx(0.5)

    def test_a_report_with_both_names_is_not_counted_twice(self) -> None:
        page = _page()
        accounts = page["facts"]["us-gaap"]
        accounts["SalesRevenueNet"] = {
            "units": {"USD": [{**row, "val": 1.0} for row in accounts["Revenues"]["units"]["USD"]]}
        }
        rows = keep_needed(page)["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
        assert all(row["val"] > 1 for row in rows)


# ─── Les fichiers de la SEC ───────────────────────────────────────────────────


def _price_file(folder: Path, name: str, *rows: str) -> Path:
    text = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n" + "\n".join(rows)
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(f"{name}.txt", text)
    path = folder / f"{name}.zip"
    path.write_bytes(content.getvalue())
    return path


@pytest.fixture
def past(tmp_path: Path) -> PastPrices:
    first = _price_file(
        tmp_path,
        "201901a",
        # Le fichier donne le prix de la veille : celui du premier jour n'a pas de date connue.
        "20181231|111111111|GROW|5|GROWING INC;COM|9.00",
        "20190102|111111111|GROW|5|GROWING INC;COM|10.00",
        "20190103|111111111|GROW|5|GROWING INC;COM|11.00",
        "20190104|111111111|GROW|5|GROWING INC;COM|12.00",
        "20190104|333333333|WRLD|5|WORLD INDEX FUND|50.00",
    )
    second = _price_file(
        tmp_path,
        "202001a",
        # En faillite : même titre, autre code en bourse, hors de la grande bourse.
        "20200102|111111111|GROWQ|5|GROWING INC;COM|0.10",
        # Le code libre est repris, bien plus tard, par une tout autre société.
        "20200103|222222222|GROW|5|GROWTH OF TREES LLC|99.00",
        "20200103|333333333|WRLD|5|WORLD INDEX FUND|60.00",
    )
    return read_past_prices([first, second], workers=1)


def _of_company(
    past: PastPrices, code: str, name: str, first: date = date(2018, 1, 1), last: date = _DAY
) -> dict[date, float]:
    found = past.of_company({code}, {name}, first, last)
    return unpack(found) if found else {}


class TestPrices:
    def test_a_bankrupt_company_keeps_its_prices_to_the_end(self, past: PastPrices) -> None:
        found = _of_company(past, "GROW", "GROWING INC")
        assert min(found.values()) == 0.10 and 99.0 not in found.values()

    def test_the_price_is_that_of_the_day_before(self, past: PastPrices) -> None:
        found = _of_company(past, "GROW", "GROWING INC")
        assert found[date(2019, 1, 2)] == 11.0 and found[date(2019, 1, 3)] == 12.0
        assert 9.0 not in found.values()

    def test_every_session_is_known_even_when_a_share_has_no_price(self, past: PastPrices) -> None:
        assert date(2019, 1, 3) in past.sessions and date(2019, 1, 4) in past.sessions
        assert date(2019, 1, 5) not in past.sessions
        assert list(past.sessions) == sorted(past.sessions)

    def test_a_session_between_two_settlements_counts(self, tmp_path: Path) -> None:
        """Columbus Day : la bourse est ouverte, les banques non."""
        path = _price_file(
            tmp_path,
            "201910a",
            "20191011|111111111|GROW|5|GROWING INC;COM|10.00",
            "20191015|111111111|GROW|5|GROWING INC;COM|11.00",
        )
        sessions = (date(2019, 10, 11), date(2019, 10, 14), date(2019, 10, 15))
        assert read_past_prices([path], workers=1).sessions == sessions

    def test_a_code_alone_does_not_make_the_company(self, past: PastPrices) -> None:
        assert _of_company(past, "GROW", "OTHER CORP") == {}
        assert _of_company(past, "NONE", "GROWING INC") == {}
        # Bon code, bon nom, mais des comptes déposés des années avant.
        years_before = date(2010, 1, 1), date(2011, 1, 1)
        assert _of_company(past, "GROW", "GROWING INC", *years_before) == {}

    def test_two_prices_for_one_day_are_none(self, tmp_path: Path) -> None:
        path = _price_file(
            tmp_path,
            "201901a",
            "20190102|111111111|GROW|5|GROWING INC;COM|10.00",
            "20190103|111111111|GROW|5|GROWING INC;COM|11.00",
            "20190104|111111111|GROW|5|GROWING INC;COM|12.00",
            "20190104|444444444|GROW|5|GROWING INC;NEW|24.00",
            "20190107|444444444|GROW|5|GROWING INC;NEW|25.00",
        )
        found = _of_company(read_past_prices([path], workers=1), "GROW", "GROWING INC")
        assert sorted(found.values()) == [11.0, 25.0]

    @pytest.mark.parametrize(
        ("prices", "expected"),
        [
            # Une ligne de remplissage, seule, répétée, ou au bord de la série.
            ((77.0, 0.01, 70.0), [77.0, 70.0]),
            ((47.0, 1.0, 48.0), [47.0, 48.0]),
            ((14.0, 0.01, 0.01, 12.0), [14.0, 12.0]),
            ((0.01, 1.24, 1.32), [1.24, 1.32]),
            ((257.0, 261.0, 0.01), [257.0, 261.0]),
            # Une vraie faillite, un vrai dollar, et un autre prix isolé : gardés.
            ((0.09, 0.05, 0.01, 0.01), [0.09, 0.05, 0.01, 0.01]),
            ((9.0, 1.0, 1.1), [9.0, 1.0, 1.1]),
            ((50.0, 2.0, 50.0), [50.0, 2.0, 50.0]),
        ],
    )
    def test_a_price_the_sec_did_not_know_is_not_a_price(
        self, tmp_path: Path, prices: tuple[float, ...], expected: list[float]
    ) -> None:
        # Le fichier donne le prix de la veille : la première ligne n'a pas de veille connue.
        rows = [
            f"{date(2019, 1, 2) + timedelta(n):%Y%m%d}|111111111|GROW|5|GROWING INC;COM|{price}"
            for n, price in enumerate((5.0, *prices))
        ]
        path = _price_file(tmp_path, "201901a", *rows)
        found = _of_company(read_past_prices([path], workers=1), "GROW", "GROWING INC")
        assert list(found.values()) == expected

    def test_two_kinds_of_shares_are_never_mixed(self, tmp_path: Path) -> None:
        days = [date(2019, 1, 2) + timedelta(n) for n in range(60)]
        path = _price_file(
            tmp_path,
            "201901a",
            *(f"{day:%Y%m%d}|111111111|GROW|5|GROWING INC;CL A|10.00" for day in days),
            # L'autre sorte n'a de prix que les jours où la première n'en a pas.
            *(f"{day:%Y%m%d}|444444444|GROW|5|GROWING INC;CL C|7.00" for day in days[::10]),
            "20190615|444444444|GROW|5|GROWING INC;CL C|7.00",
            "20190616|444444444|GROW|5|GROWING INC;CL C|7.00",
        )
        found = _of_company(read_past_prices([path], workers=1), "GROW", "GROWING INC")
        assert set(found.values()) == {10.0} and max(found) < date(2019, 4, 1)

    def test_the_fund(self, past: PastPrices) -> None:
        assert list(past.of_code("WRLD").values()) == [50.0, 60.0]


def test_every_company_that_filed_is_known_even_if_it_is_gone(tmp_path: Path) -> None:
    columns = ("adsh", "cik", "name", "sic", "form", "filed", "instance")
    rows = (
        ("a", "77", "GROWING INC", "3570", "10-Q", "20160801", "grow-20160630.xml"),
        ("b", "77", "GROWING HOLDINGS INC", "", "10-K/A", "20170301", "grw-20161231x10k_htm.xml"),
        ("c", "78", "OTHER", "1000", "8-K", "20170301", "oth-20161231.xml"),
    )
    path = tmp_path / "2016q3.txt"
    path.write_text("\n".join("\t".join(row) for row in (columns, *rows)), encoding="utf-8")
    filers = read_filers([path])
    assert filers == {
        77: Filer(
            77,
            "3570",
            {"GROWING INC", "GROWING HOLDINGS INC"},
            {"GROW", "GRW"},
            date(2016, 8, 1),
            date(2017, 3, 1),
        )
    }


# ─── Le verdict ───────────────────────────────────────────────────────────────

_MOMENT = Moment(
    1,
    "One",
    date(2015, 1, 31),
    True,
    True,
    (),
    True,
    date(2015, 2, 2),
    date(2016, 2, 2),
    0.2,
    False,
)
_FUND = {date(2015, 2, 2): 100.0, date(2016, 2, 2): 110.0, date(2017, 2, 2): 99.0}


def _everything(_: Moment) -> bool:
    return True


class TestVerdict:
    def test_the_lead_counts_the_costs_and_the_same_days(self) -> None:
        result = judge([_MOMENT], _FUND, _everything)
        assert result is not None
        assert result.gain == pytest.approx(0.2 - COSTS)
        assert result.lead == pytest.approx(0.1 - COSTS)
        assert (result.count, result.ahead, result.vanished) == (1, 1.0, 0.0)

    def test_the_same_company_is_bought_once_a_year(self) -> None:
        month_after = replace(_MOMENT, day=date(2015, 2, 28))
        year_after = replace(_MOMENT, day=date(2016, 1, 31))
        other = replace(month_after, cik=2)
        kept = once_a_year([year_after, other, month_after, _MOMENT])
        assert kept == [_MOMENT, other, year_after]

    def test_failures_are_counted(self) -> None:
        gone = replace(_MOMENT, cik=2, gain=-0.95, vanished=True)
        result = judge([_MOMENT, gone], _FUND, _everything)
        assert result is not None
        assert (result.halved, result.vanished, result.ahead) == (0.5, 0.5, 0.5)

    def test_two_purchases_of_one_year_are_not_two_proofs(self) -> None:
        """La marge vient des années : dix achats de la même année n'en font qu'une."""
        same_year = [replace(_MOMENT, cik=n, gain=0.2 + n / 100) for n in range(10)]
        result = judge(same_year, _FUND, _everything)
        assert result is not None and result.low == result.high == result.lead
        next_year = replace(
            _MOMENT,
            day=date(2016, 1, 31),
            bought=date(2016, 2, 2),
            sold=date(2017, 2, 2),
            gain=-0.5,
        )
        wider = judge([*same_year, next_year], _FUND, _everything)
        assert wider is not None and wider.low < wider.lead < wider.high

    def test_nothing_to_compare(self) -> None:
        assert judge([], _FUND, _everything) is None
        assert judge([_MOMENT], {}, _everything) is None
