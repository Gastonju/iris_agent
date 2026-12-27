"""Achats et ventes des dirigeants : ce qui est lu à la SEC, écarté, puis gardé."""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import IO, Any

import pytest

from modules.portfolio.adapters.published_insiders import (
    UnreadableInsiders,
    read_insiders,
    write_insiders,
)
from modules.portfolio.adapters.typed_json import NewerVersion
from modules.portfolio.entities.insider_trade import (
    FollowedInsiders,
    InsiderBook,
    InsiderSide,
    InsiderTrade,
    TradeKind,
)
from modules.portfolio.use_cases.sum_up_insiders import sum_up_insiders
from scripts.market_data import american_results, insiders
from scripts.market_data.datasets import INSIDERS
from scripts.market_data.insiders import WINDOW, read_filing, update_insiders
from scripts.market_data.publish import read_json
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.web import DownloadError
from tests._companies import APPLE, COMPANIES, MICROSOFT, insider_book, write_companies

_TODAY = date(2026, 12, 26)
_FILED = date(2026, 12, 22)
_QUOTES = {APPLE: 300.0}


def _row(
    code: str = "S",
    shares: str = "1000",
    price: str = "310.5",
    day: str = "",
    ownership: str = "D",
) -> str:
    return f"""<nonDerivativeTransaction>
        <transactionDate><value>{day or "2026-12-21"}</value></transactionDate>
        <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
        <transactionAmounts>
          <transactionShares><value>{shares}</value></transactionShares>
          <transactionPricePerShare><value>{price}</value></transactionPricePerShare>
        </transactionAmounts>
        <ownershipNature><directOrIndirectOwnership><value>{ownership}</value>
        </directOrIndirectOwnership></ownershipNature></nonDerivativeTransaction>"""


def _owner(number: str = "0001111111", **roles: str) -> str:
    flags = {"isDirector": "0", "isOfficer": "1", "isTenPercentOwner": "0"} | roles
    written = "".join(f"<{name}>{value}</{name}>" for name, value in flags.items())
    return f"""<reportingOwner>
        <reportingOwnerId><rptOwnerCik>{number}</rptOwnerCik>
          <rptOwnerName>COOK JANE</rptOwnerName></reportingOwnerId>
        <reportingOwnerRelationship>{written}</reportingOwnerRelationship></reportingOwner>"""


def _filing(
    *rows: str, owners: str = "", planned: str = "0", company: str = APPLE, head: str = ""
) -> bytes:
    """Une déclaration, telle que la SEC l'écrit."""
    return f"""<SEC-DOCUMENT>0001.txt : 20261222
<DOCUMENT><TYPE>4<TEXT>
<XML>
<?xml version="1.0"?>{head}
<ownershipDocument><issuer><issuerCik>{int(company):010}</issuerCik></issuer>
{owners or _owner()}<aff10b5One>{planned}</aff10b5One>
<nonDerivativeTable>{"".join(rows)}</nonDerivativeTable></ownershipDocument>
</XML></TEXT></DOCUMENT>""".encode()


def _read(content: bytes, quotes: Mapping[str, float] = _QUOTES) -> tuple[InsiderTrade, ...]:
    return read_filing(content, _FILED, quotes).trades


class TestFiling:
    """Une déclaration."""

    def test_a_purchase_and_a_sale(self) -> None:
        filing = read_filing(_filing(_row(), _row("P", "100", "300")), _FILED, _QUOTES)
        assert filing.company == APPLE
        sale, purchase = filing.trades
        assert (sale.kind, sale.value, sale.day) == (TradeKind.SELL, 310_500, date(2026, 12, 21))
        assert (purchase.kind, purchase.value) == (TradeKind.BUY, 30_000)
        assert not sale.is_planned

    def test_nobody_is_named(self) -> None:
        (sale,) = _read(_filing(_row()))
        assert len(sale.who) == 8
        assert "COOK" not in repr(sale)
        assert "1111111" not in repr(sale)
        # La même personne a une autre marque dans une autre société.
        (elsewhere,) = _read(_filing(_row(), company=MICROSOFT))
        assert elsewhere.who != sale.who

    @pytest.mark.parametrize("code", ["A", "F", "G", "M", "D", "J", ""])
    def test_pay_gifts_and_taxes_do_not_count(self, code: str) -> None:
        assert _read(_filing(_row(code))) == ()

    def test_the_parts_of_one_sale_are_added_up(self) -> None:
        (sale,) = _read(_filing(_row(shares="100", price="300"), _row(shares="50.5", price="301")))
        assert sale.value == round(100 * 300 + 50.5 * 301)

    def test_what_belongs_to_a_fund_is_apart(self) -> None:
        own, through_fund = _read(_filing(_row(), _row(shares="50", price="300", ownership="I")))
        assert (own.value, own.is_indirect) == (310_500, False)
        assert (through_fund.value, through_fund.is_indirect) == (15_000, True)
        assert own.who == through_fund.who

    def test_small_automatic_purchases_do_not_count(self) -> None:
        assert _read(_filing(_row("P", "33.3", "300"))) == ()

    @pytest.mark.parametrize(
        ("roles", "counts"),
        [
            ({"isOfficer": "true"}, True),
            ({"isOfficer": "", "isDirector": "1"}, True),
            ({"isOfficer": "false", "isTenPercentOwner": "true"}, False),
            ({"isOfficer": "0"}, False),
        ],
        ids=["dirigeant", "administrateur", "gros actionnaire", "sans rôle"],
    )
    def test_only_those_who_run_the_company_count(
        self, roles: dict[str, str], counts: bool
    ) -> None:
        assert bool(_read(_filing(_row(), owners=_owner(**roles)))) is counts

    def test_a_joint_filing_counts_once(self) -> None:
        fund = _owner("0002222222", isOfficer="0", isTenPercentOwner="1")
        (sale,) = _read(_filing(_row(), owners=fund + _owner()))
        assert (sale,) == _read(_filing(_row()))

    @pytest.mark.parametrize("flag", ["1", "true"])
    def test_a_plan_written_in_advance_is_said(self, flag: str) -> None:
        assert _read(_filing(_row(), planned=flag))[0].is_planned

    def test_a_time_zone_after_the_day_is_ignored(self) -> None:
        (sale,) = _read(_filing(_row(day="2026-12-18-05:00")))
        assert sale.day == date(2026, 12, 18)

    def test_a_price_left_to_a_footnote_is_not_invented(self) -> None:
        assert _read(_filing(_row(price=""))) == ()

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"<XML>pas du xml</XML>",
            _filing(_row(day="2026-12-23")),
            _filing(_row(price="310500")),
            _filing(_row(shares="-5")),
            _filing(_row(shares="nan")),
            _filing(_row(shares="beaucoup")),
            _filing(_row(), head='<!DOCTYPE a [<!ENTITY b "c">]>'),
        ],
        ids=[
            "vide",
            "illisible",
            "à venir",
            "total à la place du prix",
            "nombre négatif",
            "nombre impossible",
            "texte",
            "entités",
        ],
    )
    def test_a_badly_filled_form_is_refused(self, content: bytes) -> None:
        with pytest.raises(ValueError):
            _read(content)

    def test_without_a_quote_the_price_is_accepted(self) -> None:
        assert _read(_filing(_row(price="310500")), {})


# ─── La nuit ──────────────────────────────────────────────────────────────────


class _Sec:
    """La SEC en mémoire : des registres, et les déclarations qu'ils citent."""

    def __init__(self) -> None:
        self.days: dict[date, dict[str, bytes | None]] = {}
        self.asked: list[str] = []

    def file(self, day: date, *contents: bytes | None) -> None:
        """Dépose des déclarations d'Apple ce jour-là, `None` pour une page qui ne répond pas."""
        known = self.days.setdefault(day, {})
        for content in contents:
            known[f"0000000001-26-{len(self.asked) + self._count():06}"] = content

    def _count(self) -> int:
        return sum(map(len, self.days.values()))

    def download(self, url: str, *_: Any) -> IO[bytes]:
        self.asked.append(url)
        if url.endswith("index.json"):
            quarter = url.split("/")[-2]
            names = [
                f'{{"name": "master.{day:%Y%m%d}.idx"}}'
                for day in self.days
                if f"QTR{(day.month + 2) // 3}" == quarter
            ]
            return io.BytesIO(f'{{"directory": {{"item": [{",".join(names)}]}}}}'.encode())
        name = url.rpartition("/")[2]
        for day, filings in self.days.items():
            if name == f"master.{day:%Y%m%d}.idx":
                lines = (
                    f"{cik}|APPLE|4|{day:%Y-%m-%d}|edgar/data/{cik}/{number}.txt"
                    for number in filings
                    for cik in (APPLE, "1111111")
                )
                return io.BytesIO("\n".join(lines).encode())
            if (content := filings.get(name.removesuffix(".txt"))) is not None:
                return io.BytesIO(content)
        raise DownloadError(name)


@pytest.fixture
def sec(monkeypatch: pytest.MonkeyPatch) -> _Sec:
    site = _Sec()
    monkeypatch.setattr(insiders, "download", site.download)
    monkeypatch.setattr(american_results, "download", site.download)
    return site


def _sale(day: date, shares: int = 1000) -> bytes:
    return _filing(_row(shares=str(shares), day=day.isoformat()))


Night = Callable[..., tuple[InsiderBook, SourceReport]]


@pytest.fixture
def night(tmp_path: Path, sec: _Sec) -> Night:
    del sec
    write_companies(tmp_path, COMPANIES)
    path = tmp_path / INSIDERS.file_name()
    path.unlink()

    def run(today: date = _TODAY) -> tuple[InsiderBook, SourceReport]:
        report = SourceReport()
        update_insiders("contact", tmp_path, today, report)
        return read_insiders(read_json(path), today), report

    return run


_MONDAY = date(2026, 12, 21)
_DAYS = [_MONDAY + timedelta(n) for n in range(3)]


class TestNight:
    """Chaque nuit complète la veille, et remonte dans le passé."""

    def test_the_first_night_goes_back_day_by_day(self, sec: _Sec, night: Night) -> None:
        for day in _DAYS:
            sec.file(day, _sale(day))
        book, report = night()
        apple = book.companies[APPLE]
        assert (apple.since, book.until) == (_DAYS[0], _DAYS[2])
        assert [trade.day for trade in apple.trades] == _DAYS
        assert report.status is Status.SUCCESS
        # Une société française ne dépose rien à la SEC.
        assert all(company.isdigit() for company in book.companies)

    def test_a_filing_is_read_once(self, sec: _Sec, night: Night) -> None:
        for day in _DAYS:
            sec.file(day, _sale(day))
        first, _ = night()
        sec.asked.clear()
        again, report = night()
        assert again == first
        assert not any(url.endswith(".txt") for url in sec.asked)
        assert report.coverage["filings_read"] == 0

    def test_the_next_night_adds_the_new_day(self, sec: _Sec, night: Night) -> None:
        sec.file(_DAYS[0], _sale(_DAYS[0]))
        night()
        sec.file(_DAYS[1], _sale(_DAYS[1]))
        book, _ = night()
        assert (book.companies[APPLE].since, book.until) == (_DAYS[0], _DAYS[1])
        assert len(book.companies[APPLE].trades) == 2

    def test_a_night_stops_at_its_limit_and_the_next_one_goes_on(
        self, sec: _Sec, night: Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for day in _DAYS:
            sec.file(day, _sale(day), _sale(day))
        monkeypatch.setattr(insiders, "_MOST_FILINGS", 5)
        book, _ = night()
        # Un jour lu à moitié ne compterait que la moitié des ventes.
        assert book.companies[APPLE].since == _DAYS[1]
        assert len(book.companies[APPLE].trades) == 4
        book, _ = night()
        assert book.companies[APPLE].since == _DAYS[0]
        assert len(book.companies[APPLE].trades) == 6

    def test_new_days_are_read_even_beyond_the_limit(
        self, sec: _Sec, night: Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(insiders, "_MOST_FILINGS", 1)
        sec.file(_DAYS[2], *[_sale(_DAYS[2])] * 3)
        book, _ = night()
        assert len(book.companies[APPLE].trades) == 3

    def test_a_breakdown_keeps_the_days_already_finished(self, sec: _Sec, night: Night) -> None:
        sec.file(_DAYS[2], _sale(_DAYS[2]))
        sec.file(_DAYS[1], _sale(_DAYS[1]), *[None] * 6)
        book, report = night()
        assert report.status is Status.PARTIAL
        assert book.companies[APPLE].since == _DAYS[2]
        assert [trade.day for trade in book.companies[APPLE].trades] == [_DAYS[2]]

    def test_one_unreadable_page_is_said_and_the_rest_is_kept(
        self, sec: _Sec, night: Night
    ) -> None:
        sec.file(_DAYS[2], _sale(_DAYS[2]), None)
        book, report = night()
        assert len(book.companies[APPLE].trades) == 1
        assert report.status is Status.PARTIAL

    def test_a_badly_filled_form_is_rejected_without_a_red_night(
        self, sec: _Sec, night: Night
    ) -> None:
        sec.file(_DAYS[2], _sale(_DAYS[2]), _filing(_row(price="999999")))
        book, report = night()
        assert len(book.companies[APPLE].trades) == 1
        assert report.status is Status.SUCCESS
        assert list(report.rejected.values()) == ["prix sans rapport avec le cours"]

    def test_nothing_at_all_is_a_failure(self, night: Night) -> None:
        with pytest.raises(ValueError, match="aucune déclaration"):
            night()

    def test_a_company_that_leaves_the_directory_is_still_followed(
        self, sec: _Sec, night: Night, tmp_path: Path
    ) -> None:
        sec.file(_DAYS[0], _sale(_DAYS[0]))
        night()
        # Une nuit sans son cours ne doit pas effacer ses déclarations.
        write_companies(tmp_path, [c for c in COMPANIES if c.company != APPLE])
        (tmp_path / INSIDERS.file_name()).unlink()
        book = InsiderBook(_DAYS[0], {APPLE: FollowedInsiders(_DAYS[0], True, ())})
        insiders.write_json(tmp_path / INSIDERS.file_name(), write_insiders(book))
        sec.file(_DAYS[1], _sale(_DAYS[1]))
        after, _ = night()
        assert after.companies[APPLE].since == _DAYS[0]
        assert len(after.companies[APPLE].trades) == 1
        # Celles qui arrivent ne sont connues que depuis ce jour.
        assert after.companies[MICROSOFT].since == _DAYS[1]

    def test_silence_and_no_trade_are_not_the_same(self, sec: _Sec, night: Night) -> None:
        sec.file(_DAYS[2], _filing(_row("A")))
        book, _ = night()
        assert (book.companies[APPLE].has_filed, book.companies[APPLE].trades) == (True, ())
        assert not book.companies[MICROSOFT].has_filed

    def test_what_is_too_old_leaves(self, sec: _Sec, night: Night) -> None:
        sec.file(_DAYS[0], _sale(_DAYS[0]))
        night()
        later = _DAYS[0] + WINDOW + timedelta(5)
        sec.days.clear()
        sec.file(later - timedelta(1), _sale(later - timedelta(1)))
        book, _ = night(later)
        assert book.companies[APPLE].since == later - WINDOW
        assert [trade.day for trade in book.companies[APPLE].trades] == [later - timedelta(1)]


# ─── Le fichier ───────────────────────────────────────────────────────────────


class TestFile:
    """Ce qui est publié se relit, et rien d'impossible n'est accepté."""

    def test_it_comes_back_exactly(self) -> None:
        book = insider_book()
        assert read_insiders(write_insiders(book), _TODAY) == book

    @pytest.mark.parametrize(
        ("place", "value"),
        [
            (("until",), "2027-01-01"),
            (("companies",), {}),
            (("companies",), {"AAPL": ["2026-10-01", True, []]}),
            (("companies", APPLE, 0), "2026-12-24"),
            (("companies", APPLE, 1), "oui"),
            (("companies", APPLE, 2, 0, 0), "2026-12-24"),
            (("companies", APPLE, 2, 0, 2), "Tim Cook"),
            (("companies", APPLE, 2, 0, 3), 0),
            (("companies", APPLE, 2, 0, 3), 1.5),
            (("companies", APPLE, 2, 0, 3), 10**12),
            (("companies", APPLE, 2, 0, 4), 1),
            (("companies", APPLE, 2, 0, 5), None),
            (("companies", APPLE, 2, 0), ["2026-12-01"]),
            (("version",), 0),
        ],
        ids=str,
    )
    def test_an_impossible_value_is_refused(self, place: tuple[Any, ...], value: object) -> None:
        content: Any = write_insiders(insider_book())
        *path, last = place
        inside = content
        for key in path:
            inside = inside[key]
        inside[last] = value
        with pytest.raises(UnreadableInsiders):
            read_insiders(content, _TODAY)

    def test_what_a_newer_iris_added_is_left_aside(self) -> None:
        content: Any = write_insiders(insider_book())
        rows = content["companies"][APPLE][2]
        rows.append(["2026-12-01", "swap", "0000000a", 5, False, False])
        rows[0].append("champ nouveau")
        content["companies"][APPLE].append("champ nouveau")
        assert read_insiders(content, _TODAY) == insider_book()

    def test_a_newer_file_asks_for_an_update(self) -> None:
        with pytest.raises(NewerVersion):
            read_insiders(write_insiders(insider_book()) | {"version": 2}, _TODAY)


class TestSummary:
    """Ce que la fiche en dit."""

    def test_people_are_counted_once(self) -> None:
        found = sum_up_insiders(insider_book(), APPLE)
        assert found is not None
        assert found.buyers == InsiderSide(2, 1_400_000, 0.0)
        assert found.sellers == InsiderSide(1, 40_000_000, 0.75)

    def test_a_sale_declared_by_several_people_counts_once(self) -> None:
        """Roivant : trois administrateurs déclarent la même vente de 41,68 millions d'un fonds."""
        day, until = date(2026, 12, 18), date(2026, 12, 24)

        def value(*trades: InsiderTrade) -> tuple[int, int]:
            known = FollowedInsiders(date(2026, 10, 1), True, trades)
            found = sum_up_insiders(InsiderBook(until, {APPLE: known}), APPLE)
            assert found is not None and found.sellers is not None
            return found.sellers.people, found.sellers.value

        def sale(who: str, is_indirect: bool, amount: int = 41_680_000) -> InsiderTrade:
            return InsiderTrade(day, TradeKind.SELL, who, amount, False, is_indirect)

        assert value(sale("0000000a", True), sale("0000000b", True)) == (2, 41_680_000)
        assert value(sale("0000000a", True), sale("0000000b", True, 5)) == (2, 41_680_005)
        # Deux dirigeants payés le même jour vendent chacun leurs 399 actions.
        assert value(sale("0000000a", False, 34_870), sale("0000000b", False, 34_870)) == (
            2,
            69_740,
        )

    def test_no_trade_is_known_and_silence_is_not(self) -> None:
        book = insider_book()
        nothing = sum_up_insiders(book, MICROSOFT)
        assert nothing is not None
        assert (nothing.buyers, nothing.sellers) == (None, None)
        # ASML ou Nestlé : leurs dirigeants déclarent dans leur pays, pas à la SEC.
        assert sum_up_insiders(book, "19617") is None
        assert sum_up_insiders(book, "1") is None
