"""Tests des deux signaux tirés de déclarations datées : annonces de résultats, achats."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from scripts.check_ideas.declarations import Declared, read_announcements, read_purchases
from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.signals import measure_declared

# Un jeudi.
_DAY = date(2026, 12, 24)
_COMPANY, _LEADER = 1234, 77


def _sessions(count: int = 300) -> list[date]:
    """Les derniers jours de semaine, dans l'ordre."""
    days = (_DAY - timedelta(back) for back in range(count))
    return sorted(day for day in days if day.weekday() < 5)


_FUND = {day: 500.0 for day in _sessions()}
# Annoncé le mercredi 4 novembre : du lundi 2 au jeudi 5.
_SAID = date(2026, 11, 4)
_BEFORE, _AFTER = date(2026, 11, 2), date(2026, 11, 5)
_PRICES = {day: 100.0 if day < _SAID else 110.0 for day in _sessions()}


def _reaction(
    results: Sequence[date] = (_SAID,),
    prices: Mapping[date, float] = _PRICES,
    market: Mapping[date, float | None] = _FUND,
    jumps: Sequence[PriceJump] = (),
    day: date = _DAY,
) -> float | None:
    found = measure_declared(Declared(tuple(results)), prices, jumps, market, day)
    return found.get(Signal.RESULTS_REACTION)


class TestReaction:
    def test_from_two_sessions_before_to_the_day_after_without_the_market(self) -> None:
        prices = {**_PRICES, _BEFORE: 80.0, _AFTER: 100.0}
        fund = {**_FUND, _BEFORE: 400.0, _AFTER: 420.0}
        assert _reaction(prices=prices, market=fund) == pytest.approx(100 / 80 - 420 / 400)

    @pytest.mark.parametrize("missing", [_BEFORE, _AFTER])
    def test_a_missing_price_is_not_replaced_by_its_neighbour(self, missing: date) -> None:
        assert _reaction(prices={d: p for d, p in _PRICES.items() if d != missing}) is None

    def test_a_day_without_the_market_is_still_a_day(self) -> None:
        """Le fonds manque un jour sur seize : la fenêtre ne glisse pas au jour suivant."""
        prices = {**_PRICES, _BEFORE: 80.0, _AFTER: 100.0, date(2026, 11, 6): 60.0}
        assert _reaction(prices=prices, market={**_FUND, _SAID: None}) == pytest.approx(0.25)
        for missing in (_BEFORE, _AFTER):
            assert _reaction(prices=prices, market={**_FUND, missing: None}) is None

    def test_a_reaction_is_known_only_the_day_after(self) -> None:
        """Le soir de l'annonce, seule celle d'avant est connue."""
        earlier = date(2026, 8, 5)
        prices = {**_PRICES, date(2026, 8, 3): 80.0}
        both = (earlier, _SAID)
        assert _reaction(both, prices, day=_SAID) == pytest.approx(0.25)
        assert _reaction(both, prices, day=_AFTER) == pytest.approx(0.1)

    def test_what_is_announced_later_changes_nothing(self) -> None:
        assert _reaction((_SAID, _DAY + timedelta(1))) == pytest.approx(0.1)

    def test_after_six_months_it_is_forgotten(self) -> None:
        assert _reaction((_DAY - timedelta(182),)) is not None
        assert _reaction((_DAY - timedelta(183),)) is None
        assert _reaction(()) is None

    def test_a_split_is_not_a_reaction_and_a_doubt_is_unknown(self) -> None:
        cut = {day: price / (2 if day >= _SAID else 1) for day, price in _PRICES.items()}
        split = PriceJump(date(2026, 11, 3), _SAID, Verdict.SPLIT, 2.0)
        assert _reaction(prices=cut, jumps=(split,)) == pytest.approx(0.1)
        doubt = replace(split, verdict=Verdict.UNKNOWN, ratio=1.0)
        assert _reaction(prices=cut, jumps=(doubt,)) is None


@pytest.mark.parametrize(("back", "is_bought"), [(-1, 0.0), (0, 1.0), (30, 1.0), (31, 0.0)])
def test_a_purchase_counts_for_a_month_from_its_declaration(back: int, is_bought: float) -> None:
    declared = Declared(purchases=(_DAY - timedelta(back),))
    found = measure_declared(declared, _PRICES, (), _FUND, _DAY)
    assert found == {Signal.INSIDER_PURCHASE: is_bought}


def test_results_are_read_in_every_list_of_filings(tmp_path: Path) -> None:
    def page(*rows: tuple[str, str, str]) -> dict[str, list[str]]:
        names = ("form", "filingDate", "items")
        return {name: [row[n] for row in rows] for n, name in enumerate(names)}

    recent = page(
        ("8-K", "2026-11-04", "2.02,9.01"),
        ("8-K/A", "2026-11-06", "2.02"),
        ("8-K", "2026-10-01", "5.02"),
        ("10-Q", "2026-11-05", ""),
    )
    parts = [{"name": "older.json"}]
    path = tmp_path / "submissions.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"CIK{_COMPANY:010d}.json", json.dumps({"filings": {"recent": recent, "files": parts}})
        )
        archive.writestr("older.json", json.dumps(page(("8-K", "2012-05-02", "2.02"))))
    with zipfile.ZipFile(path) as archive:
        assert read_announcements(archive, _COMPANY) == (date(2012, 5, 2), date(2026, 11, 4))
        assert read_announcements(archive, 9) == ()


# ─── Les achats des dirigeants ────────────────────────────────────────────────

_SUBMISSION = "ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\tISSUERCIK\n"
_OWNER = "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNER_RELATIONSHIP\n"
_TRADE = "ACCESSION_NUMBER\tTRANS_DATE\tTRANS_CODE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\n"


def _purchases(
    folder: Path,
    *filed: tuple[str, str],
    shares: str = "1000",
    price: str = "10",
    code: str = "P",
    form: str = "4",
    role: str = "Director",
    others: Sequence[tuple[str, str]] = (),
) -> tuple[date, ...]:
    """Achats gardés quand la même personne déclare ces couples (dépôt, opération).

    `others` : ce qu'elle déclare dans une autre société.
    """
    tables = {"SUBMISSION.tsv": _SUBMISSION, "REPORTINGOWNER.tsv": _OWNER}
    tables["NONDERIV_TRANS.tsv"] = _TRADE
    for number, (published, traded) in enumerate((*filed, *others)):
        company = _COMPANY if number < len(filed) else _COMPANY + 1
        tables["SUBMISSION.tsv"] += f"n{number}\t{published}\t{form}\t{company:010d}\n"
        tables["REPORTINGOWNER.tsv"] += f"n{number}\t{_LEADER:010d}\t{role}\n"
        for part in shares.split("+"):
            tables["NONDERIV_TRANS.tsv"] += f"n{number}\t{traded}\t{code}\t{part}\t{price}\n"
    path = folder / "2026q1_form345.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in tables.items():
            archive.writestr(name, content)
    return read_purchases([path], 1).get(_COMPANY, ())


_ONCE = ("05-MAR-2026", "03-MAR-2026")


class TestPurchases:
    def test_the_day_that_counts_is_that_of_the_declaration(self, tmp_path: Path) -> None:
        assert _purchases(tmp_path, _ONCE) == (date(2026, 3, 5),)
        assert _purchases(tmp_path, _ONCE, role="Officer,TenPercentOwner") == (date(2026, 3, 5),)

    @pytest.mark.parametrize(
        "changes",
        [
            {"shares": "999"},
            {"price": ""},
            {"price": "nan"},
            {"code": "A"},
            {"code": "S"},
            {"form": "4/A"},
            {"role": "TenPercentOwner"},
        ],
    )
    def test_what_is_not_a_purchase_by_a_leader(
        self, tmp_path: Path, changes: dict[str, Any]
    ) -> None:
        assert _purchases(tmp_path, _ONCE, **changes) == ()

    def test_a_purchase_made_in_several_parts_is_one(self, tmp_path: Path) -> None:
        assert _purchases(tmp_path, _ONCE, shares="600+400") == (date(2026, 3, 5),)
        assert _purchases(tmp_path, _ONCE, shares="600+399") == ()

    def test_a_trade_dated_after_its_declaration_is_a_mistake(self, tmp_path: Path) -> None:
        assert _purchases(tmp_path, ("05-MAR-2026", "06-MAR-2026")) == ()

    def test_the_same_month_three_years_running_is_a_habit(self, tmp_path: Path) -> None:
        years = [(f"05-MAR-{year}", f"03-MAR-{year}") for year in range(2022, 2027)]
        first_three = tuple(date(year, 3, 5) for year in (2022, 2023, 2024))
        assert _purchases(tmp_path, *years) == first_three
        # Une année sautée, ou un autre mois : ce n'est plus une habitude.
        assert date(2026, 3, 5) in _purchases(tmp_path, *years[:2], *years[3:])
        assert date(2026, 4, 3) in _purchases(tmp_path, *years, ("03-APR-2026", "02-APR-2026"))
        # L'ordre du fichier ne compte pas, et une habitude ailleurs n'en est pas une ici.
        assert _purchases(tmp_path, *reversed(years)) == first_three
        assert _purchases(tmp_path, years[-1], others=years[:-1]) == (date(2026, 3, 5),)
