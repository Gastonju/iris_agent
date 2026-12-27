"""Tests des divisions d'actions : les reconnaître, puis rendre les prix comparables."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import permutations

import pytest

from modules.portfolio.entities.corporate_action import CashDividend, PriceJump, Verdict
from modules.portfolio.use_cases.adjust_prices import adjust_prices
from modules.portfolio.use_cases.find_splits import (
    ShareCount,
    SplitEvidence,
    confirmed_by_main_security,
    explain_jumps,
)

_DAYS = [date(2026, 11, 13), date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18)]
_REPORT = date(2027, 1, 28)
_BEFORE, _AFTER = date(2026, 10, 20), date(2027, 1, 20)


def _prices(*values: float) -> dict[date, float]:
    return dict(zip(_DAYS, values, strict=False))


def _split(ratio: float, old: date = _DAYS[1], new: date = _DAYS[2]) -> PriceJump:
    return PriceJump(old, new, Verdict.SPLIT, ratio)


def _count(
    counted: date,
    number: float,
    *,
    filing: str = "",
    filed: date | None = None,
    amended: bool = False,
) -> ShareCount:
    """Nombre d'actions lu dans un rapport sorti le jour même, sauf mention contraire."""
    return ShareCount(filing or f"{counted}", filed or counted, counted, number, amended)


def _shares(after: float) -> list[ShareCount]:
    """Mille actions avant le saut, ce nombre ensuite."""
    return [_count(_BEFORE, 1_000), _count(_AFTER, after)]


def _period(before: float, after: float, number: int = 0) -> list[ShareCount]:
    """Moyenne d'une période passée, d'après un rapport d'avant le saut puis un d'après."""
    period = date(2026, 9, 30) - timedelta(91 * number)
    return [
        _count(period, before, filing=f"avant {number}", filed=_BEFORE),
        _count(period, after, filing=f"après {number}", filed=_AFTER),
    ]


class TestVerdict:
    """Une division se prouve, elle ne se devine pas."""

    @pytest.mark.parametrize(
        ("prices", "declared", "shares_after", "ratio"),
        [
            ((100, 101, 50.4, 50), 2.0, 2_010, 2.0),
            ((1_100, 1_112, 111, 110), 10.0, 9_950, 10.0),
            # Regroupement de dix actions en une : les sociétés écrivent 10 ou 0,1.
            ((0.5, 0.51, 5.2, 5.1), 10.0, 100, 0.1),
            ((0.5, 0.51, 5.2, 5.1), 0.1, 100, 0.1),
            ((90, 90, 60.5, 60), 1.5, 1_500, 1.5),
        ],
        ids=["2 pour 1", "10 pour 1", "1 pour 10", "1 pour 10, écrit 0,1", "3 pour 2"],
    )
    def test_split_declared_and_seen_in_the_number_of_shares(
        self, prices: tuple[float, ...], declared: float, shares_after: float, ratio: float
    ) -> None:
        evidence = SplitEvidence([(_REPORT, declared)], [_shares(shares_after)])
        (jump,) = explain_jumps(_prices(*prices), evidence)
        assert (jump.verdict, jump.evidence) == (Verdict.SPLIT, "declared_ratio+share_count")
        assert jump.ratio == pytest.approx(ratio)
        assert (jump.last_old_day, jump.first_new_day) == (_DAYS[1], _DAYS[2])

    def test_crash_with_the_same_number_of_shares_is_a_real_move(self) -> None:
        evidence = SplitEvidence([], [_shares(1_020)])
        (jump,) = explain_jumps(_prices(100, 101, 50), evidence)
        assert (jump.verdict, jump.ratio) == (Verdict.MARKET_MOVE, 1)

    def test_nothing_is_said_before_the_next_report(self) -> None:
        for evidence in (SplitEvidence(), SplitEvidence([], [[_count(_BEFORE, 1_000)], []])):
            (jump,) = explain_jumps(_prices(100, 101, 50), evidence)
            assert (jump.verdict, jump.ratio) == (Verdict.UNKNOWN, 1)

    def test_old_declaration_does_not_explain_a_new_jump(self) -> None:
        evidence = SplitEvidence([(date(2025, 2, 1), 2.0)])
        assert explain_jumps(_prices(100, 101, 50), evidence)[0].verdict is Verdict.UNKNOWN

    @pytest.mark.parametrize(
        ("prices", "declared", "shares_after"),
        [
            ((100, 101, 50), None, 4_000),
            ((100, 101, 55), None, 1_820),
            ((100, 101, 50), None, 2_000),
            ((100, 101, 50), 2.0, None),
            ((100, 101, 10), 10.0, 1_010),
            ((100, 101, 10), 10.0, 100),
            ((100, 101, 33.5), None, 3_000),
        ],
        ids=[
            "quatre fois plus d'actions, prix divisé par deux",
            "grosse émission d'actions",
            "krach et doublement des actions, sans division déclarée",
            "krach en face d'une division par deux encore citée",
            "division déclarée, mais autant d'actions qu'avant",
            "division déclarée, mais dix fois moins d'actions",
            "effondrement, et trois fois plus d'actions émises",
        ],
    )
    def test_weak_or_contrary_proofs_prove_nothing(
        self, prices: tuple[float, ...], declared: float | None, shares_after: float | None
    ) -> None:
        evidence = SplitEvidence(
            [(_REPORT, declared)] if declared else [],
            [_shares(shares_after)] if shares_after else [],
        )
        (jump,) = explain_jumps(_prices(*prices), evidence)
        assert (jump.verdict, jump.ratio) == (Verdict.UNKNOWN, 1)

    @pytest.mark.parametrize(
        ("declared", "shares", "ratio", "proof"),
        [
            (25.0, [], 25, "declared_ratio"),
            (25.0, [_shares(16_000)], 25, "declared_ratio"),
            (25.0, [_shares(24_200)], 25, "declared_ratio+share_count"),
            (25.0, [[_count(_BEFORE, 1_000)], _shares(25_100)], 25, "declared_ratio+share_count"),
        ],
        ids=["étiquette seule", "moyenne trompeuse", "actions rachetées", "seconde mesure"],
    )
    def test_declared_ratio_is_enough_for_a_big_split(
        self, declared: float, shares: list[list[ShareCount]], ratio: float, proof: str
    ) -> None:
        evidence = SplitEvidence([(_REPORT, declared)], shares)
        (jump,) = explain_jumps(_prices(4_100, 4_194, 176), evidence)
        assert (jump.verdict, jump.ratio, jump.evidence) == (Verdict.SPLIT, ratio, proof)

    @pytest.mark.parametrize(
        ("prices", "periods", "ratio"),
        [
            ((4_100, 4_194, 176), [_period(32_510_000, 812_480_000)], 25),
            ((0.5, 0.51, 5.2), [_period(8_000, 800), _period(6_001, 600, 1)], 0.1),
            ((90, 90, 60.5), [_period(1_000, 1_500)], 1.5),
            # Le plus ancien rapport compte aussi une division d'avant.
            ((0.5, 0.51, 2.1), [_period(8_000, 2_000), _period(90_000, 1_800, 1)], 0.25),
        ],
        ids=["25 pour 1", "1 pour 10", "3 pour 2", "deux divisions de suite"],
    )
    def test_rewritten_past_proves_a_split(
        self, prices: tuple[float, ...], periods: list[list[ShareCount]], ratio: float
    ) -> None:
        # Des actions vendues entre-temps : le nombre du jour ne tombe plus juste, le passé si.
        shares = [_shares(1_000 * ratio * 1.4)]
        (jump,) = explain_jumps(_prices(*prices), SplitEvidence([], shares, periods))
        assert (jump.verdict, jump.evidence) == (Verdict.SPLIT, "share_count")
        assert jump.ratio == pytest.approx(ratio)

    @pytest.mark.parametrize(
        "periods",
        [
            [_period(1_000, 1_000)],
            [_period(1_000, 3_200)],
            [_period(1_000, 3_000), _period(1_000, 3_300, 1)],
            [_period(1_000, 10_000)],
            [_period(1_000, 1_100)],
        ],
        ids=[
            "passé inchangé",
            "pas une division entière",
            "deux périodes qui se contredisent",
            "autre division",
            "passé à peine corrigé",
        ],
    )
    def test_collapse_with_many_new_shares_is_not_a_split(
        self, periods: list[list[ShareCount]]
    ) -> None:
        evidence = SplitEvidence([], [_shares(3_000)], periods)
        (jump,) = explain_jumps(_prices(100, 101, 33.5), evidence)
        assert (jump.verdict, jump.ratio) == (Verdict.UNKNOWN, 1)

    def test_same_number_of_shares_contradicts_a_rewritten_past(self) -> None:
        evidence = SplitEvidence([], [_shares(1_000)], [_period(1_000, 3_000)])
        assert explain_jumps(_prices(100, 101, 33.5), evidence)[0].verdict is Verdict.UNKNOWN

    def test_report_of_another_moment_rewrites_nothing(self) -> None:
        # Les deux rapports sont sortis avant le saut : leur correction parle d'autre chose.
        early = [_count(_DAYS[0], n, filed=_BEFORE - timedelta(n)) for n in (10, 30)]
        evidence = SplitEvidence([], [_shares(3_000)], [early])
        assert explain_jumps(_prices(100, 101, 33.5), evidence)[0].verdict is Verdict.UNKNOWN

    def test_ordinary_days_have_no_jump(self) -> None:
        assert explain_jumps(_prices(100, 80, 100, 130), SplitEvidence()) == []
        assert explain_jumps({}, SplitEvidence()) == []


class TestShareCounts:
    """Le nombre d'actions d'un même jour, quand plusieurs rapports en parlent."""

    _PRICES = _prices(100, 101, 10.1, 10)
    _LATER = _AFTER + timedelta(30)

    def _verdicts(self, *counts: ShareCount) -> set[tuple[Verdict, float]]:
        """Verdict pour ces nombres, donnés dans tous les ordres possibles."""
        found = set()
        for order in permutations(counts):
            (jump,) = explain_jumps(self._PRICES, SplitEvidence([(_REPORT, 10.0)], [order]))
            found.add((jump.verdict, jump.ratio))
        return found

    def test_same_number_in_two_reports_counts_once(self) -> None:
        counts = (
            _count(_BEFORE, 1_000, filing="a"),
            _count(_BEFORE, 1_000, filing="b", filed=_BEFORE + timedelta(9)),
            _count(_AFTER, 10_000, filing="c"),
            _count(_AFTER, 10_000, filing="d", filed=self._LATER),
        )
        assert self._verdicts(*counts) == {(Verdict.SPLIT, 10)}

    @pytest.mark.parametrize("other", [100, 9_000, 100_000])
    def test_conflicting_numbers_for_the_same_day_prove_nothing(self, other: float) -> None:
        old, new = _count(_BEFORE, 1_000), _count(_AFTER, 10_000, filing="a")
        later = _count(_AFTER, other, filing="b", filed=self._LATER)
        assert self._verdicts(old, new, later) == {(Verdict.UNKNOWN, 1)}
        early = _count(_BEFORE, other, filing="b", filed=_BEFORE + timedelta(9))
        assert self._verdicts(old, early, new) == {(Verdict.UNKNOWN, 1)}

    def test_amended_report_has_the_last_word(self) -> None:
        old, wrong = _count(_BEFORE, 1_000), _count(_AFTER, 1_000, filing="a")
        fixed = _count(_AFTER, 10_000, filing="b", filed=self._LATER, amended=True)
        assert self._verdicts(old, wrong, fixed) == {(Verdict.SPLIT, 10)}

    def test_amended_report_followed_by_another_number_settles_nothing(self) -> None:
        old = _count(_BEFORE, 1_000)
        amended = _count(_AFTER, 10_000, filing="a", amended=True)
        later = _count(_AFTER, 1_000, filing="b", filed=self._LATER)
        same_day = _count(_AFTER, 1_000, filing="c")
        assert self._verdicts(old, amended, later) == {(Verdict.UNKNOWN, 1)}
        assert self._verdicts(old, amended, same_day) == {(Verdict.UNKNOWN, 1)}

    def test_two_share_classes_in_one_report_are_never_mixed(self) -> None:
        new = _count(_AFTER, 10_000, filing="b")
        classes = (_count(_BEFORE, 1_000, filing="a"), _count(_BEFORE, 250, filing="a"))
        assert self._verdicts(*classes, new) == {(Verdict.UNKNOWN, 1)}
        # Même un rapport corrigé ne dit pas laquelle des deux compter.
        fixed = tuple(_count(_BEFORE, n, filing="a", amended=True) for n in (1_000, 250))
        assert self._verdicts(*fixed, new) == {(Verdict.UNKNOWN, 1)}

    def test_old_number_given_again_at_the_new_scale_is_not_the_old_number(self) -> None:
        # Le rapport d'après la division redonne le nombre d'octobre, multiplié par dix.
        restated = _count(_BEFORE, 10_000, filing="b", filed=_AFTER)
        counts = _count(_BEFORE, 1_000, filing="a"), restated, _count(_AFTER, 10_000, filing="b")
        assert self._verdicts(*counts) == {(Verdict.SPLIT, 10)}

    def test_several_declared_ratios_need_the_number_of_shares(self) -> None:
        ratios = [(_REPORT, 10.0), (_REPORT, 4.0)]
        (alone,) = explain_jumps(self._PRICES, SplitEvidence(ratios))
        assert (alone.verdict, alone.ratio) == (Verdict.UNKNOWN, 1)
        (both,) = explain_jumps(self._PRICES, SplitEvidence(ratios, [_shares(10_000)]))
        assert (both.verdict, both.ratio) == (Verdict.SPLIT, 10)

    def test_uncertain_split_never_gives_an_adjusted_price(self) -> None:
        counts = [*_shares(10_000), _count(_AFTER, 1_000, filing="b", filed=self._LATER)]
        jumps = explain_jumps(self._PRICES, SplitEvidence([(_REPORT, 10.0)], [counts]))
        found = adjust_prices(self._PRICES, jumps, [])
        assert [p.close_raw for p in found] == [100, 101, 10.1, 10]
        assert [p.close_split_adjusted for p in found] == [None, None, 10.1, 10]
        assert [p.total_return_adjusted for p in found] == [None, None, 10.1, 10]


class TestOtherSecurities:
    """Une société a parfois plusieurs titres, et ses rapports ne parlent que du principal."""

    def test_same_split_on_the_main_security_confirms_it(self) -> None:
        main = _split(10)
        # La SEC n'a pas de prix tous les jours : les dates varient d'un titre à l'autre.
        other = _split(10, _DAYS[0], _DAYS[3])
        assert confirmed_by_main_security([other], [main]) == [other]

    @pytest.mark.parametrize(
        "main",
        [
            [],
            [_split(2)],
            [_split(10, _DAYS[2], _DAYS[3])],
            [PriceJump(_DAYS[1], _DAYS[2], Verdict.UNKNOWN)],
            [PriceJump(_DAYS[1], _DAYS[2], Verdict.MARKET_MOVE)],
        ],
        ids=["aucun saut", "autre taille", "autre jour", "inexpliqué", "vrai mouvement"],
    )
    def test_nothing_is_proven_without_it(self, main: list[PriceJump]) -> None:
        jumps = confirmed_by_main_security([_split(10)], main)
        assert jumps == [PriceJump(_DAYS[1], _DAYS[2], Verdict.UNKNOWN)]
        found = adjust_prices(_prices(100, 101, 10.1, 10), jumps, None)
        assert [p.close_split_adjusted for p in found] == [None, None, 10.1, 10]


class TestAdjustedPrices:
    """Trois séries, et rien quand la correction n'est pas sûre."""

    def test_two_for_one(self) -> None:
        found = adjust_prices(_prices(100, 101, 50, 51), [_split(2)], [])
        assert [p.close_raw for p in found] == [100, 101, 50, 51]
        assert [p.close_split_adjusted for p in found] == [50, 50.5, 50, 51]
        assert [p.total_return_adjusted for p in found] == [50, 50.5, 50, 51]

    def test_reverse_split(self) -> None:
        found = adjust_prices(_prices(1, 1.1, 11, 12), [_split(0.1)], None)
        assert [p.close_split_adjusted for p in found] == pytest.approx([10, 11, 11, 12])

    def test_two_splits_multiply(self) -> None:
        jumps = [_split(2, _DAYS[0], _DAYS[1]), _split(10, _DAYS[2], _DAYS[3])]
        found = adjust_prices(_prices(200, 100, 100, 10), jumps, None)
        assert [p.close_split_adjusted for p in found] == [10, 10, 10, 10]

    def test_dividend_counts_only_in_the_total_return(self) -> None:
        dividend = CashDividend(_DAYS[2], 5)
        found = adjust_prices(_prices(100, 100, 95, 95), [], [dividend])
        assert [p.close_split_adjusted for p in found] == [100, 100, 95, 95]
        assert [p.total_return_adjusted for p in found] == pytest.approx([95, 95, 95, 95])

    def test_dividend_before_a_split_is_in_the_old_shares(self) -> None:
        jumps, dividend = [_split(2, _DAYS[2], _DAYS[3])], CashDividend(_DAYS[1], 10)
        found = adjust_prices(_prices(100, 90, 90, 45), jumps, [dividend])
        assert [p.total_return_adjusted for p in found] == pytest.approx([45, 45, 45, 45])

    def test_unknown_dividends_leave_the_total_return_unavailable(self) -> None:
        found = adjust_prices(_prices(100, 100), [], None)
        assert [p.total_return_adjusted for p in found] == [None, None]
        assert [p.close_split_adjusted for p in found] == [100, 100]

    def test_impossible_dividend_is_not_applied(self) -> None:
        found = adjust_prices(_prices(100, 100), [], [CashDividend(_DAYS[1], 150)])
        assert [p.total_return_adjusted for p in found] == [None, 100]

    @pytest.mark.parametrize("jumps", [[], [PriceJump(_DAYS[1], _DAYS[2], Verdict.UNKNOWN)]])
    def test_unexplained_jump_makes_older_prices_unavailable(self, jumps: list[PriceJump]) -> None:
        found = adjust_prices(_prices(100, 101, 50, 51), jumps, [])
        assert [p.close_raw for p in found] == [100, 101, 50, 51]
        assert [p.close_split_adjusted for p in found] == [None, None, 50, 51]
        assert [p.total_return_adjusted for p in found] == [None, None, 50, 51]

    def test_real_crash_is_kept_as_it_is(self) -> None:
        crash = PriceJump(_DAYS[1], _DAYS[2], Verdict.MARKET_MOVE)
        found = adjust_prices(_prices(100, 101, 50, 51), [crash], None)
        assert [p.close_split_adjusted for p in found] == [100, 101, 50, 51]

    def test_days_with_an_uncertain_scale_are_skipped(self) -> None:
        # La SEC n'a de prix que le 13 et le 18 : la division est entre les deux, sans plus.
        jump = _split(2, _DAYS[0], _DAYS[3])
        found = adjust_prices(_prices(100, 101, 50, 51), [jump], None)
        assert [p.close_split_adjusted for p in found] == [50, None, None, 51]

    @pytest.mark.parametrize(
        ("ratio", "values", "expected"),
        [
            (10, (1_000, 101, 100, 98), [100, None, 100, 98]),
            (0.1, (1, 9.8, 10, 11), [10, None, 10, 11]),
            (1.5, (90, 62, 60, 61), [60, None, 60, 61]),
        ],
    )
    def test_an_exchange_that_splits_the_price_a_day_early_does_not_hide_the_past(
        self, ratio: float, values: tuple[float, ...], expected: list[float | None]
    ) -> None:
        # Milan publie le dernier cours d'avant une division comme s'il était déjà divisé.
        found = adjust_prices(_prices(*values), [_split(ratio)], None)
        assert [p.close_raw for p in found] == list(values)
        assert [p.close_split_adjusted for p in found] == pytest.approx(expected)

    def test_a_fall_on_the_day_of_the_split_keeps_the_day_before(self) -> None:
        # 100 devient 40 : une division par deux, et une vraie baisse de 20 %.
        found = adjust_prices(_prices(100, 100, 40, 41), [_split(2)], None)
        assert [p.close_split_adjusted for p in found] == [50, 50, 40, 41]

    def test_a_split_after_the_last_price_changes_nothing_else(self) -> None:
        found = adjust_prices(_prices(100, 101), [_split(2)], None)
        assert [p.close_split_adjusted for p in found] == [50, 50.5]

    def test_same_scale_from_one_day_to_the_next(self) -> None:
        days = [date(2026, 1, 1) + timedelta(n) for n in range(50)]
        prices = {day: 100.0 + n for n, day in enumerate(days)}
        found = adjust_prices(prices, [], [])
        assert [p.day for p in found] == days
        assert [p.close_split_adjusted for p in found] == [p.close_raw for p in found]
