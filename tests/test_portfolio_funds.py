"""Contenu des fonds : l'indice reconnu, le fichier relu, et ce que la personne possède."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from modules.portfolio.adapters.published_contents import (
    UnreadableContents,
    read_contents,
    write_contents,
)
from modules.portfolio.adapters.typed_json import NewerVersion
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook, IndexContents, Ownership
from modules.portfolio.entities.holding import Place, Purchase
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_index import _INDEXES, find_index
from modules.portfolio.use_cases.look_inside import look_inside
from modules.portfolio.use_cases.review_holdings import review_holdings
from scripts.market_data.fund_contents import FUNDS
from tests._funds import REPORTED_ON, contents_book, held, index_contents
from tests._holdings import (
    APPLE,
    LVMH,
    MICROSOFT,
    NVIDIA,
    SP500,
    SP500_HEDGED,
    SP500_HEDGED_NAME,
    SP500_NAME,
    WORLD,
    WORLD_NAME,
    fund,
    price_book,
    purchase,
    rate_book,
)
from tests._statements import TODAY


class TestFindIndex:
    """Un indice n'est reconnu que si rien d'autre, dans le nom, ne change le contenu."""

    @pytest.mark.parametrize(
        ("name", "index", "contents", "is_same"),
        [
            (WORLD_NAME, "MSCI World", "msci-world", True),
            (SP500_NAME, "S&P 500", "sp-500", True),
            (SP500_HEDGED_NAME, "S&P 500", "sp-500", True),
            ("Amundi PEA S&P 500 UCITS ETF Acc", "S&P 500", "sp-500", True),
            ("AMUNDI MSCI WORLD III - UCITS ETF - USD (Dist)", "MSCI World", "msci-world", True),
            (
                "Vanguard FTSE All-World UCITS ETF Distributing",
                "FTSE All-World",
                "msci-acwi",
                False,
            ),
            ("Xtrackers MSCI World UCITS ETF 1C", "MSCI World", "msci-world", True),
            ("UBS Core MSCI USA hCHF UCITS E", "MSCI USA", "sp-500", False),
            ("Amundi CAC 40 UCITS ETF Dist", "CAC 40", "msci-france", False),
            ("iShares Core DAX® UCITS ETF (DE)", "DAX", "dax", True),
            (
                "iShares Core MSCI EM IMI UCITS ETF",
                "MSCI Emerging Markets IMI",
                "msci-em-imi",
                True,
            ),
        ],
    )
    def test_a_plain_fund_is_recognised(
        self, name: str, index: str, contents: str, is_same: bool
    ) -> None:
        found = find_index(name, SecurityKind.FUND)
        assert found is not None
        assert (found.name, found.contents, found.is_same) == (index, contents, is_same)

    @pytest.mark.parametrize(
        "name",
        [
            "iShares MSCI World Small Cap UCITS ETF",
            "iShares MSCI World ex-USA Targeted Exclusions UCITS ETF EUR Hedged (Acc)",
            "Amundi S&P 500 Climate Net Zero Ambition PAB UCITS ETF - USD (Acc)",
            "Vanguard S&P 500 Value ETF",
            "BNP Paribas Easy MSCI Emerging ex China UCITS ETF EUR Capitalisation",
            "Amundi STOXX Europe 600 Healthcare UCITS ETF - EUR (Dist)",
            # Seulement Shanghai et Shenzhen : ni Tencent, ni Alibaba.
            "iShares MSCI China A UCITS ETF",
            # Le double de chaque jour, et l'inverse.
            "LYXOR UCITS ETF DAILY LevDAX - EUR (Acc)",
            "Xtrackers S&P 500 2x Leveraged Daily Swap UCITS ETF 1C",
            "WisdomTree S&P 500 2x Daily",
            "Xtrackers S&P 500 Inverse Daily Swap UCITS ETF",
            # Un nom coupé cache peut-être « Health Care » ou « ESG ».
            "iShares Core MSCI Emerging Mark",
            "AMUNDI INDEX SOLUTIONS MSCI WORLD",
            "Un fonds sans indice connu",
        ],
    )
    def test_anything_else_is_not_guessed(self, name: str) -> None:
        assert find_index(name, SecurityKind.FUND) is None

    def test_a_share_follows_no_index(self) -> None:
        assert find_index("MSCI World", SecurityKind.SHARE) is None

    def test_the_night_reads_every_index_that_can_be_recognised(self) -> None:
        """Un code sans fonds ferait croire que le contenu n'est pas arrivé, pour toujours."""
        assert {followed.contents for _, followed in _INDEXES if followed} == set(FUNDS)


class TestFile:
    def test_comes_back_exactly(self) -> None:
        content = json.loads(json.dumps(write_contents(contents_book())))
        assert read_contents(content, TODAY) == contents_book()

    @pytest.mark.parametrize(
        "damage",
        [
            lambda index: replace(index, fund=" "),
            lambda index: replace(index, day=TODAY + timedelta(1)),
            lambda index: replace(index, page="https://www.sec.gov.example.com/index.htm"),
            lambda index: replace(index, page="javascript:alert(1)"),
            lambda index: replace(index, companies=2),
            lambda index: replace(index, largest=()),
            lambda index: replace(index, largest=index.largest[::-1]),
            lambda index: replace(index, largest=(held("A", 0.7), held("B", 0.6))),
            lambda index: replace(index, largest=(held("A", 1.5),)),
            lambda index: replace(index, largest=(held("A", -0.1),)),
            lambda index: replace(index, largest=(held(" ", 0.5),)),
            lambda index: replace(index, largest=(held("A", 0.5, "USA"),)),
            lambda index: replace(index, largest=(held("A", 0.5, "US", "037833100"),)),
            lambda index: replace(index, countries={"US": 0.5}),
            lambda index: replace(index, countries={"US": 1.5, "JP": -0.5}),
            lambda index: replace(index, currencies={"": 1.0}),
        ],
    )
    def test_one_impossible_value_refuses_it_all(
        self, damage: Callable[[IndexContents], IndexContents]
    ) -> None:
        indexes = contents_book().indexes
        broken = ContentsBook({**indexes, "msci-world": damage(indexes["msci-world"])})
        content = json.loads(json.dumps(write_contents(broken)))
        with pytest.raises(UnreadableContents):
            read_contents(content, TODAY)

    @pytest.mark.parametrize("content", [{}, [], None, {"version": 1, "book": {"indexes": {}}}])
    def test_an_empty_file_is_refused(self, content: Any) -> None:
        with pytest.raises(UnreadableContents):
            read_contents(content, TODAY)

    def test_a_file_for_a_newer_iris_says_so(self) -> None:
        with pytest.raises(NewerVersion):
            read_contents({**write_contents(contents_book()), "version": 2}, TODAY)


class TestLookInside:
    def test_says_when_the_index_comes_by_contract(self) -> None:
        for name, is_by_contract in (
            (SP500_NAME, False),
            ("Amundi PEA S&P 500 UCITS ETF Acc", True),
            ("Invesco S&P 500 Swap UCITS ETF", True),
        ):
            inside = look_inside(name, SecurityKind.FUND, contents_book())
            assert inside is not None
            assert inside.is_by_contract is is_by_contract

    def test_nothing_without_the_file_or_its_index(self) -> None:
        assert look_inside(SP500_NAME, SecurityKind.FUND, None) is None
        assert look_inside("Amundi CAC 40 UCITS ETF", SecurityKind.FUND, contents_book()) is None


def _review(*purchases: Purchase, contents: ContentsBook | None = None) -> Any:
    """Bilan d'un portefeuille où chaque titre vaut 100 € la part."""
    flat = [100.0] * 65
    prices = price_book(
        {isin: flat for isin in (WORLD, SP500, SP500_HEDGED, LVMH, NVIDIA, MICROSOFT)}
    )
    return review_holdings(purchases, prices, rate_book(), Currency.EURO, 0.02, contents)


def _owned(*purchases: Purchase, contents: ContentsBook | None = None) -> Ownership:
    found = _review(*purchases, contents=contents or contents_book()).ownership
    assert isinstance(found, Ownership)
    return found


class TestOwnership:
    def test_a_company_adds_up_across_funds_and_shares(self) -> None:
        # Moitié Monde, un quart S&P 500, un quart NVIDIA en direct.
        found = _owned(
            fund(quantity=2),
            fund(SP500, SP500_NAME, quantity=1),
            purchase(NVIDIA, 1, name="NVIDIA"),
        )
        nvidia, apple, lvmh = found.largest
        assert nvidia.share == pytest.approx(0.5 * 0.20 + 0.25 * 0.35 + 0.25)
        assert (nvidia.direct, nvidia.funds) == (pytest.approx(0.25), 2)
        assert apple.share == pytest.approx(0.5 * 0.30 + 0.25 * 0.40)
        assert (apple.direct, apple.funds) == (0, 2)
        assert lvmh.share == pytest.approx(0.5 * 0.10)
        assert (found.covered, found.unknown) == (1, ())

    def test_the_same_company_under_another_code_is_recognised_by_its_name(self) -> None:
        # Un fonds de New York détient souvent le certificat, pas l'action.
        book = ContentsBook(
            {"msci-world": index_contents(held("NVIDIA Corp. (ADRs)", 0.2, "US", APPLE))}
        )
        found = _owned(fund(), purchase(NVIDIA, name="NVIDIA CORPORATION"), contents=book)
        (only,) = found.largest
        assert only.share == pytest.approx(0.5 * 0.2 + 0.5)

    def test_an_unknown_fund_is_named_and_never_counted(self) -> None:
        unknown = fund(MICROSOFT, "Fonds sans indice connu", quantity=1)
        found = _owned(fund(quantity=3), unknown)
        assert found.unknown == ("Fonds sans indice connu",)
        assert found.covered == pytest.approx(0.75)
        assert sum(company.share for company in found.largest) == pytest.approx(0.75 * 0.6)

    def test_only_shares_need_no_card(self) -> None:
        assert _review(purchase(LVMH), contents=contents_book()).ownership is None
        assert _review(fund(), contents=None).ownership is None

    def test_overlap_is_what_both_hold(self) -> None:
        (overlap,) = _owned(fund(), fund(SP500, SP500_NAME)).overlaps
        # La plus petite des deux parts d'Apple, et la plus petite des deux parts de NVIDIA.
        assert overlap.share == pytest.approx(0.30 + 0.20)
        assert (overlap.is_same_index, overlap.is_rough) == (False, False)

    def test_two_funds_of_the_same_index_say_so(self) -> None:
        (overlap,) = _owned(fund(SP500, SP500_NAME), fund(SP500_HEDGED, SP500_HEDGED_NAME)).overlaps
        assert overlap.is_same_index
        assert overlap.share == pytest.approx(0.75)

    def test_a_neighbouring_index_only_gives_a_rough_overlap(self) -> None:
        neighbour = fund(MICROSOFT, "Vanguard FTSE Developed World UCITS ETF USD")
        (overlap,) = _owned(fund(), neighbour).overlaps
        assert (overlap.is_same_index, overlap.is_rough) == (False, True)

    def test_funds_with_little_in_common_are_not_mentioned(self) -> None:
        book = ContentsBook(
            {
                "msci-world": index_contents(held("Apple Inc.", 0.19, "US", APPLE)),
                "sp-500": index_contents(held("Apple Inc.", 0.9, "US", APPLE)),
            }
        )
        assert _owned(fund(), fund(SP500, SP500_NAME), contents=book).overlaps == ()


class TestWhatItDependsOn:
    """Les barres du portefeuille lisent le contenu d'un fonds, quand Iris le connaît."""

    @staticmethod
    def _slices(*purchases: Purchase, contents: ContentsBook | None) -> tuple[Any, Any]:
        found = _review(*purchases, contents=contents).valuation
        return (
            {part.code: pytest.approx(part.share) for part in found.currencies},
            {part.code: pytest.approx(part.share) for part in found.places},
        )

    def test_a_world_fund_is_spread(self) -> None:
        currencies, places = self._slices(fund(), contents=contents_book())
        assert currencies == {"USD": 0.6, "JPY": 0.3, "EUR": 0.1}
        assert places == {
            Place.UNITED_STATES: 0.5,
            Place.ASIA: 0.3,
            Place.EURO_AREA: 0.12,
            Place.UNKNOWN: 0.08,
        }

    def test_a_hedged_fund_only_depends_on_the_euro(self) -> None:
        hedged = fund(SP500_HEDGED, SP500_HEDGED_NAME)
        currencies, places = self._slices(hedged, contents=contents_book())
        assert currencies == {"EUR": 1.0}
        assert places == {Place.UNITED_STATES: 1.0}

    def test_without_the_file_the_name_still_speaks(self) -> None:
        currencies, places = self._slices(fund(), contents=None)
        assert currencies == {"": 1.0}
        assert places == {Place.WORLD: 1.0}


def test_the_day_of_the_report_is_kept() -> None:
    inside = look_inside(WORLD_NAME, SecurityKind.FUND, contents_book())
    assert inside is not None
    assert inside.contents.day == REPORTED_ON
