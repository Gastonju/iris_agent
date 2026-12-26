"""Tests des comparaisons : qui se compare à qui, et ce qu'on a le droit d'en dire."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.comparison import ComparableCompany, PeerCaveat, PeerMetric
from modules.portfolio.entities.metric import Metric, MetricDefinition, Status
from modules.portfolio.entities.statement import Reason, StatementKind
from modules.portfolio.entities.wording import PEER_CAVEATS
from modules.portfolio.use_cases.compare_companies import (
    closest_statement,
    compare_with_past,
    compare_with_peers,
    find_peers,
)
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._statements import TODAY, filed_quarters, filed_years

_CATALOG = {definition.id: definition for definition in CATALOG}
_MARGIN = _CATALOG["net_margin"]
_YEAR = (date(2025, 1, 1), date(2025, 12, 31))
_COMPANY = ComparableCompany(
    "1",
    "Société",
    BusinessType.TECHNOLOGY,
    "7372",
    date(2025, 12, 31),
    "us-gaap",
    "USD",
    Decimal(1_000),
)


def _peer(number: int = 2, **changes: object) -> ComparableCompany:
    return replace(_COMPANY, company=str(number), name=f"Pair {number}", **changes)  # type: ignore[arg-type]


def _metric(value: str | None, definition: MetricDefinition = _MARGIN) -> Metric:
    if value is None:
        return Metric(definition, Status.UNAVAILABLE, *_YEAR, reason=Reason.MISSING_FIGURE)
    return Metric(definition, Status.CALCULATED, *_YEAR, Decimal(value))


def _compared(own: str | None, others: Sequence[str | None]) -> PeerMetric:
    peers = [(_peer(rank), {_MARGIN.id: _metric(each)}) for rank, each in enumerate(others, 2)]
    return compare_with_peers(_COMPANY, {_MARGIN.id: _metric(own)}, peers).metrics[0]


class TestFindPeers:
    @pytest.mark.parametrize(
        "changes",
        [
            {"company": "1"},
            {"business": BusinessType.RETAIL},
            {"sic": "7374"},
            {"sic": ""},
            {"end": date(2025, 12, 31) - timedelta(184)},
            {"end": date(2025, 12, 31) + timedelta(184)},
        ],
    )
    def test_left_out(self, changes: dict[str, object]) -> None:
        assert find_peers(_COMPANY, [replace(_peer(), **changes)]) == ()  # type: ignore[arg-type]

    def test_six_months_apart_still_overlap(self) -> None:
        peer = _peer(end=date(2025, 12, 31) - timedelta(183))
        assert find_peers(_COMPANY, [peer]) == (peer,)

    @pytest.mark.parametrize("business", [BusinessType.BANK, BusinessType.INSURER])
    def test_french_banks_and_insurers_need_no_code(self, business: BusinessType) -> None:
        french = replace(_COMPANY, business=business, sic="", currency="EUR")
        american = _peer(business=business, sic="6021")
        assert find_peers(french, [american]) == (american,)

    def test_an_unknown_business_has_no_peers(self) -> None:
        unknown = replace(_COMPANY, business=BusinessType.UNKNOWN, sic="")
        assert find_peers(unknown, [_peer(business=BusinessType.UNKNOWN, sic="")]) == ()

    def test_closest_in_size_first(self) -> None:
        sizes = {2: 5_000, 3: 900, 4: 250, 5: 1_050}
        peers = [_peer(number, size=Decimal(size)) for number, size in sizes.items()]
        assert [peer.company for peer in find_peers(_COMPANY, peers)] == ["5", "3", "4", "2"]

    @pytest.mark.parametrize("changes", [{"size": None}, {"currency": "EUR"}, {"size": Decimal(0)}])
    def test_a_size_that_cannot_be_compared_comes_last(self, changes: dict[str, object]) -> None:
        """1 000 € et 1 000 $ ne font pas la même taille : rien ne dit laquelle est plus grande."""
        found = find_peers(_COMPANY, [_peer(2, **changes), _peer(3, size=Decimal(90_000))])
        assert [peer.company for peer in found] == ["3", "2"]

    def test_never_more_than_thirty(self) -> None:
        peers = [_peer(number, size=Decimal(1_000 + number)) for number in range(2, 60)]
        found = find_peers(_COMPANY, reversed(peers))
        assert [int(peer.company) for peer in found] == list(range(2, 32))


class TestCompareWithPeers:
    def test_median_and_quartiles(self) -> None:
        found = _compared("0.05", [f"0.0{rank}" for rank in range(1, 10)])
        assert found.distribution is not None
        assert found.distribution.count == 9
        assert found.distribution.median == Decimal("0.05")
        assert found.distribution.lower_quartile == Decimal("0.03")
        assert found.distribution.upper_quartile == Decimal("0.07")
        # Quatre en dessous, et la moitié de celle qui est égale.
        assert found.rank == Decimal("0.5")

    def test_median_between_two_values(self) -> None:
        found = _compared("0.5", ["0.1", "0.2", "0.4", "0.8"])
        assert found.distribution is not None
        assert found.distribution.median == Decimal("0.3")

    @pytest.mark.parametrize(
        ("count", "median", "quartiles"), [(2, False, False), (3, True, False), (8, True, True)]
    )
    def test_too_few_values_say_less(self, count: int, median: bool, quartiles: bool) -> None:
        found = _compared("0.2", ["0.1"] * count)
        assert (found.distribution is not None) is median
        assert (found.rank is not None) is quartiles
        if found.distribution:
            assert (found.distribution.lower_quartile is not None) is quartiles

    @pytest.mark.parametrize(("own", "rank"), [("0.9", 1), ("0.1", 0)])
    def test_rank_of_the_ends(self, own: str, rank: int) -> None:
        assert _compared(own, ["0.5"] * 8).rank == rank

    def test_companies_without_a_value_are_named_and_not_counted(self) -> None:
        found = _compared("0.2", ["0.1", None, "0.3", "0.5"])
        assert found.missing == ("3",)
        assert found.distribution is not None
        assert (found.distribution.count, found.distribution.median) == (3, Decimal("0.3"))

    def test_an_unavailable_metric_keeps_its_reason(self) -> None:
        found = _compared(None, ["0.1"] * 8)
        assert (found.metric.reason, found.rank) == (Reason.MISSING_FIGURE, None)
        assert found.distribution is not None

    def test_plain_amounts_are_never_compared(self) -> None:
        cash = _CATALOG["free_cash_flow"]
        found = compare_with_peers(_COMPANY, {cash.id: _metric("5", cash)}, [])
        assert found.metrics == ()

    def test_an_estimate_is_said(self) -> None:
        estimated = replace(_metric("0.1"), status=Status.ESTIMATED)
        found = compare_with_peers(
            _COMPANY, {_MARGIN.id: _metric("0.2")}, [(_peer(), {_MARGIN.id: estimated})]
        )
        assert found.metrics[0].caveats == {PeerCaveat.ESTIMATED_VALUES}

    @pytest.mark.parametrize(
        ("changes", "caveat"),
        [
            ({"size": Decimal(10_001)}, PeerCaveat.ANY_SIZE),
            ({"size": None}, PeerCaveat.ANY_SIZE),
            ({"standard": "ifrs-full"}, PeerCaveat.OTHER_STANDARD),
            ({"currency": "EUR"}, PeerCaveat.OTHER_CURRENCY),
        ],
    )
    def test_group_caveats(self, changes: dict[str, object], caveat: PeerCaveat) -> None:
        group = [_peer(number) for number in range(2, 10)]
        same = compare_with_peers(_COMPANY, {}, [(peer, {}) for peer in group])
        assert same.caveats == frozenset()
        group[0] = replace(group[0], **changes)  # type: ignore[arg-type]
        other = compare_with_peers(_COMPANY, {}, [(peer, {}) for peer in group])
        assert caveat in other.caveats

    def test_seven_companies_are_a_small_group(self) -> None:
        peers = [(_peer(number), {}) for number in range(2, 9)]
        assert compare_with_peers(_COMPANY, {}, peers).caveats == {PeerCaveat.SMALL_GROUP}

    def test_every_caveat_has_its_sentence(self) -> None:
        assert PEER_CAVEATS.keys() == set(PeerCaveat)


_VALUES = st.lists(st.decimals(-1_000, 1_000, places=4), min_size=8, max_size=40)


@settings(max_examples=150, deadline=None)
@given(own=st.decimals(-1_000, 1_000, places=4), others=_VALUES)
def test_positions_are_always_ordered(own: Decimal, others: list[Decimal]) -> None:
    found = _compared(str(own), [str(value) for value in others])
    spread = found.distribution
    assert spread is not None and found.rank is not None
    assert spread.lower_quartile is not None and spread.upper_quartile is not None
    assert min(others) <= spread.lower_quartile <= spread.median
    assert spread.median <= spread.upper_quartile <= max(others)
    assert 0 <= found.rank <= 1
    # L'ordre dans lequel les sociétés sont rangées ne change rien.
    assert _compared(str(own), [str(value) for value in reversed(others)]).rank == found.rank


class TestPast:
    @staticmethod
    def _years(*margins: float) -> list[dict[str, float]]:
        return [{"revenue": 100.0, "net_income_group": 100 * margin} for margin in margins]

    def test_position_in_its_own_history(self) -> None:
        statements = prepare_history(filed_years(*self._years(0.3, 0.1, 0.2, 0.4)), None, TODAY)
        found = compare_with_past(_MARGIN, statements.years)
        assert found is not None and found.current.value is not None
        assert float(found.current.value) == pytest.approx(0.3)
        assert [float(value) for value in (found.lowest, found.highest)] == pytest.approx(
            [0.1, 0.4]
        )
        assert float(found.distribution.median) == pytest.approx(0.2)

    def test_two_earlier_years_are_not_a_history(self) -> None:
        statements = prepare_history(filed_years(*self._years(0.3, 0.1, 0.2)), None, TODAY)
        assert compare_with_past(_MARGIN, statements.years) is None

    def test_nothing_to_place_without_a_recent_value(self) -> None:
        years = [{"revenue": 100.0}, *self._years(0.1, 0.2, 0.3)]
        statements = prepare_history(filed_years(*years), None, TODAY)
        assert compare_with_past(_MARGIN, statements.years) is None
        assert compare_with_past(_MARGIN, ()) is None

    def test_a_year_made_of_other_lines_is_left_out(self) -> None:
        """Une dette publiée avec une ligne de moins paraîtrait plus basse qu'elle n'était."""
        full = {"assets": 1_000.0, "noncurrent_debt": 300.0, "current_debt": 100.0}
        partial = {"assets": 1_000.0, "noncurrent_debt": 100.0}
        statements = prepare_history(filed_years(full, full, partial, full, full), None, TODAY)
        found = compare_with_past(_CATALOG["debt_to_assets"], statements.years)
        assert found is not None
        assert len(found.past) == 3
        assert found.lowest == Decimal("0.4")


class TestClosestStatement:
    def test_a_calendar_year_or_twelve_months_whichever_is_closer(self) -> None:
        quarter = {"revenue": 100.0}
        history = prepare_history(
            filed_years({"revenue": 380.0}, {"revenue": 350.0}),
            filed_quarters(quarter, quarter, quarter, quarter),
            TODAY,
        )
        found = closest_statement(history, date(2026, 10, 31))
        assert found is not None and found.kind is StatementKind.TRAILING_YEAR
        found = closest_statement(history, date(2025, 1, 31))
        assert found is not None and found.end == date(2024, 12, 31)

    def test_no_accounts(self) -> None:
        assert closest_statement(prepare_history(None, None, TODAY), TODAY) is None
