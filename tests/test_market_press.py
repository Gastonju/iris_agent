"""Tests de la lecture de la presse la nuit : les relevés, les comptes, et le fichier publié."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from modules.portfolio.adapters.published_ideas import write_books
from modules.portfolio.adapters.published_news import read_news
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import Event, NewsBook, Stage
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.measure_attention import ALL_TITLES
from modules.portfolio.use_cases.measure_trends import Followed
from scripts.market_data import __main__ as night_job
from scripts.market_data import gdelt, news, press, sources
from scripts.market_data.datasets import IDEAS, NEWS, PRESS_COUNTS, InvalidDataset, check_dataset
from scripts.market_data.gdelt import PressTitle, read_titles, same_story
from scripts.market_data.press import PressYear, read_press
from scripts.market_data.press_subjects import EVENTS, SHOWN_SITES, TOPICS
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DownloadError
from tests._ideas import book, idea
from tests._news import READ_UNTIL, counts
from tests._statements import TODAY
from tests._trends import walk

_NOON = datetime(2026, 12, 24, 12, tzinfo=UTC)
_OIL = "Oil prices jump as tankers avoid Hormuz"


def _row(title: str, site: str = "reuters.com", address: str = "https://reuters.com/a") -> str:
    fields = [""] * 27
    fields[3], fields[4] = site, address
    fields[26] = f"<PAGE_LINKS>x</PAGE_LINKS><PAGE_TITLE>{title}</PAGE_TITLE>"
    return "\t".join(fields)


class TestGdelt:
    """Un relevé donne des titres propres, ou rien : jamais une erreur."""

    @staticmethod
    def _read(monkeypatch: pytest.MonkeyPatch, *rows: str) -> list[PressTitle] | None:
        def download(url: str, host: str, max_bytes: int) -> io.BytesIO:
            assert url.startswith(f"https://{host}/") and max_bytes > 0
            packed = io.BytesIO()
            with zipfile.ZipFile(packed, "w") as files:
                files.writestr("20261224120000.gkg.csv", "\n".join(rows))
            packed.seek(0)
            return packed

        monkeypatch.setattr(gdelt, "download", download)
        ((moment, found),) = read_titles([_NOON])
        assert moment == _NOON
        return found

    def test_a_title_is_cleaned(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = self._read(
            monkeypatch,
            _row("Oil&amp;#8217;s price jumps  as\u200b tankers wait | Reuters"),
            _row("Copper demand grows - what happens next year"),
        )
        assert found is not None
        assert [title.text for title in found] == [
            "Oil’s price jumps as tankers wait",
            "Copper demand grows - what happens next year",
        ]

    @pytest.mark.parametrize(
        "row",
        [
            "une\tligne\tcourte",
            "\t".join(["x"] * 27),
            _row("Trop court"),
            _row("Oil " * 80),
            _row(_OIL, site="pas un site"),
        ],
    )
    def test_other_rows_are_left_out(self, monkeypatch: pytest.MonkeyPatch, row: str) -> None:
        assert self._read(monkeypatch, row) == []

    def test_a_missing_or_damaged_file_is_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def absent(*_: object) -> io.BytesIO:
            raise DownloadError("404")

        for download in (absent, lambda *_: io.BytesIO(b"pas une archive")):
            monkeypatch.setattr(gdelt, "download", download)
            assert list(read_titles([_NOON])) == [(_NOON, None)]

    def test_a_dispatch_carried_by_many_sites_is_one_story(self) -> None:
        assert same_story("Oil prices JUMP, again!") == same_story("oil prices jump again")


class TestCounting:
    """L'année n'est lue qu'une fois : chaque nuit ne relit que la semaine."""

    @staticmethod
    def _press(
        monkeypatch: pytest.MonkeyPatch, missing: Sequence[int] = ()
    ) -> list[Sequence[datetime]]:
        asked: list[Sequence[datetime]] = []

        def read(
            moments: Sequence[datetime],
        ) -> Iterator[tuple[datetime, list[PressTitle] | None]]:
            asked.append(moments)
            for rank, moment in enumerate(moments):
                address = f"https://reuters.com/{moment:%Y%m%d%H}"
                titles = [
                    PressTitle("reuters.com", address, f"{_OIL}, day {moment:%d %B}"),
                    PressTitle("smallsite.com", address, f"{_OIL.upper()} DAY {moment:%d %B}"),
                    PressTitle("bbc.com", "https://bbc.com/a", f"Weather report {moment:%d%H}"),
                ]
                yield moment, None if rank in missing else titles

        monkeypatch.setattr(press, "read_titles", read)
        return asked

    def test_a_year_then_only_a_week(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        asked = self._press(monkeypatch)
        first = read_press(tmp_path, TODAY, SourceReport())
        assert first.last == READ_UNTIL and len(first.counts) == 364
        assert len(asked[0]) == 357 + 7 * 8
        check_dataset(tmp_path / PRESS_COUNTS.file_name(), PRESS_COUNTS, TODAY)
        read_press(tmp_path, TODAY, SourceReport())
        assert len(asked[1]) == 7 * 8
        tomorrow = read_press(tmp_path, TODAY + timedelta(1), SourceReport())
        assert len(tomorrow.counts) == 364 and min(tomorrow.counts) == TODAY - timedelta(363)

    def test_copies_are_counted_once(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self._press(monkeypatch)
        found = read_press(tmp_path, TODAY, SourceReport())
        # Huit relevés du même jour : une histoire de pétrole, et huit bulletins météo différents.
        assert found.counts[READ_UNTIL][ALL_TITLES] == 9
        assert found.counts[READ_UNTIL][Topic.OIL] == 1
        assert found.counts[READ_UNTIL][Event.OIL_ROUTE] == 1
        assert Topic.GOLD not in published(tmp_path)[READ_UNTIL]

    def test_changed_patterns_are_counted_again(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked = self._press(monkeypatch)
        read_press(tmp_path, TODAY, SourceReport())
        monkeypatch.setattr(press, "READING", press.READING + 1)
        read_press(tmp_path, TODAY, SourceReport())
        assert len(asked[1]) == len(asked[0])

    def test_a_few_missing_files_are_accepted_but_not_many(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._press(monkeypatch, missing=range(60))
        with pytest.raises(ValueError, match="relevés absents"):
            read_press(tmp_path, TODAY, SourceReport())
        assert not (tmp_path / PRESS_COUNTS.file_name()).exists()
        self._press(monkeypatch, missing=range(20))
        report = SourceReport()
        read_press(tmp_path, TODAY, report)
        assert report.coverage["files_absent"] == 20


def published(directory: Path) -> dict[date, dict[str, int]]:
    """Comptes tels que la nuit suivante les relira."""
    return press.published_press_counts(press.READING, directory)


class TestNews:
    """Ce que l'application reçoit."""

    @staticmethod
    def _year(*titles: PressTitle, subject: str = Event.OIL_ROUTE, usual: int = 0) -> PressYear:
        return PressYear(
            READ_UNTIL,
            counts(subject, usual=usual, lately=9),
            tuple((READ_UNTIL, title) for title in titles),
        )

    @staticmethod
    def _title(site: str, text: str, address: str = "") -> PressTitle:
        return PressTitle(site, address or f"https://{site}/{len(text)}", text)

    def _prepare(
        self, directory: Path, year: PressYear, already_up: Sequence[Topic] = ()
    ) -> tuple[NewsBook, SourceReport]:
        directory.mkdir(exist_ok=True)
        report = SourceReport()
        prices = {Topic.OIL: ("", walk(2)), Topic.JAPAN: ("", walk(3))}
        followed = {Currency.EURO: Followed(walk(1), prices)}
        news.prepare_news(directory, TODAY, report, year, followed, already_up)
        path = directory / NEWS.file_name()
        check_dataset(path, NEWS, TODAY)
        return read_news(read_json(path), TODAY), report

    def test_a_confirmed_event(self, tmp_path: Path) -> None:
        found, report = self._prepare(
            tmp_path,
            self._year(
                self._title("reuters.com", _OIL),
                self._title("bbc.com", "Shipping firms reroute vessels around Hormuz strait"),
                self._title("smallsite.com", "Hormuz crisis explained by our experts today"),
            ),
        )
        (event,) = found.events
        assert event.event is Event.OIL_ROUTE and event.stage is Stage.ACCELERATING
        assert event.sites == 3 and {h.site for h in event.headlines} == {"reuters.com", "bbc.com"}
        measured = {effect.topic for effect in event.effects if effect.moves}
        assert measured == {Topic.OIL, Topic.JAPAN}
        assert len(found.attention) == len(TOPICS) and found.titles == found.sites == 3
        assert report.coverage["events"] == "oil_route"

    @pytest.mark.parametrize(
        "second",
        [
            PressTitle("smallsite.com", "https://smallsite.com/a", "Hormuz strait is now closed"),
            # Même site reconnu, mais une adresse qui mène ailleurs.
            PressTitle("bbc.com", "https://evil.com/a", "Vessels turn back at Hormuz strait"),
            PressTitle("bbc.com", "https://bbc.com/" + "a" * 200, "Vessels turn back at Hormuz"),
        ],
    )
    def test_one_recognised_site_is_not_enough(self, tmp_path: Path, second: PressTitle) -> None:
        year = self._year(self._title("reuters.com", _OIL), second)
        assert self._prepare(tmp_path, year)[0].events == ()

    def test_noise_without_any_article_is_not_an_event(self, tmp_path: Path) -> None:
        assert self._prepare(tmp_path, self._year(self._title("bbc.com", "Rain")))[0].events == ()

    def test_hype_is_only_named_when_the_price_is_already_high(self, tmp_path: Path) -> None:
        year = self._year(self._title("bbc.com", "Rain"), subject=Topic.OIL, usual=2)
        for already_up, expected in (((), Stage.ACCELERATING), ((Topic.OIL,), Stage.OVERHEATED)):
            found, _ = self._prepare(tmp_path, year, already_up)
            (oil,) = [a for a in found.attention if a.topic is Topic.OIL]
            assert oil.stage is expected

    def test_articles_on_the_companies_of_the_day(self, tmp_path: Path) -> None:
        ideas = (idea("1", name="Alphatronics Inc."), idea("2", name="Bravo Semiconductor Corp."))
        write_json(tmp_path / IDEAS.file_name(), write_books({Currency.EURO: book(ideas=ideas)}))
        year = self._year(
            self._title("cnbc.com", "Alphatronics shares sink after weak outlook"),
            self._title("smallsite.com", "Bravo Semiconductor is the next big thing"),
        )
        found, report = self._prepare(tmp_path, year)
        assert set(found.companies) == {"1"} and report.coverage["companies_cited"] == 1

    def test_a_wrong_file_is_never_published(self, tmp_path: Path) -> None:
        path = write_json(tmp_path / NEWS.file_name(), {"version": 1, "book": {}})
        with pytest.raises(InvalidDataset):
            check_dataset(path, NEWS, TODAY)


class TestSubjects:
    """Les mots suivis reconnaissent l'actualité, pas ses homonymes."""

    @pytest.mark.parametrize(
        ("topic", "title", "expected"),
        [
            (Topic.OIL, "Oil prices settle lower on OPEC talks", True),
            (Topic.OIL, "Best olive oil for your kitchen", False),
            (Topic.GOLD, "Gold prices hit a record", True),
            (Topic.GOLD, "Swimmer wins gold in Paris", False),
            (Topic.COPPER, "Copper theft leaves town without power", False),
            (Topic.SILVER, "Silver medal for the home team", False),
            (Topic.ROBOTICS, "Best robot vacuum of the year", False),
            (Topic.ROBOTICS, "Humanoid robots enter car factories", True),
            (Topic.ARTIFICIAL_INTELLIGENCE, "Al Jazeera reporter returns home", False),
            (Topic.ARTIFICIAL_INTELLIGENCE, "How AI changes hiring", True),
            (Topic.LUXURY, "LVMH sales fall in Asia", True),
            (Topic.LUXURY, "Federated Hermes ETF short interest update", False),
            (Topic.SPACE, "New satellite town to change the skyline", False),
            (Topic.SPACE, "Two satellites reach orbit", True),
            (Topic.GAS, "US natural gas futures jump on cold weather", True),
            (Topic.GAS, "Natural gas prices ease as storage fills", True),
            (Topic.GAS, "European natural gas prices rebound", False),
            (Topic.GAS, "Families tell us about gas supplies", False),
            (Topic.EUROPEAN_GAS, "European gas prices rebound", True),
            (Topic.EUROPEAN_GAS, "Qatari LNG tanker attacked", True),
            (Topic.EUROPEAN_GAS, "Gas prices rise at the pump in Ohio", False),
        ],
    )
    def test_topics(self, topic: Topic, title: str, expected: bool) -> None:
        assert bool(TOPICS[topic].search(title)) is expected

    @pytest.mark.parametrize(
        ("event", "title", "expected"),
        [
            (Event.OIL_ROUTE, "Tanker seized near the Gulf", True),
            (Event.AI_SPENDING, "Data center spending to reach $600 billion", True),
            (Event.AI_SPENDING, "AI helps teachers", False),
            (Event.RATE_CUTS, "Fed cuts interest rates again", True),
            (Event.RATE_CUTS, "Crime rate cut in half", False),
            (Event.RATE_CUTS, "Senate votes tax rate cuts", False),
            (Event.RATE_HIKES, "Bank of Japan raises its policy rate", True),
            (Event.RATE_HIKES, "City council approves water rate hike", False),
            (Event.RATE_HIKES, "Duke Energy customers face a rate hike", False),
            (Event.RATE_CUTS, "Insurance rate cuts reach Florida", False),
            (Event.AI_SPENDING, "New AI model has 226 billion parameters", False),
            (Event.AI_SPENDING, "OpenAI raises $40 billion", True),
            (Event.REARMAMENT, "Man United must prioritise defence spending", False),
            (Event.TRADE_WAR, "New tariffs hit German cars", True),
            (Event.TRADE_WAR, "Electricity tariff goes up in Punjab", False),
            (Event.CHIP_CURBS, "US tightens chip export curbs on China", True),
            (Event.REARMAMENT, "Germany lifts defence spending", True),
        ],
    )
    def test_events(self, event: Event, title: str, expected: bool) -> None:
        assert bool(EVENTS[event].search(title)) is expected

    def test_every_event_is_searched_and_every_site_is_plain(self) -> None:
        assert set(EVENTS) == set(Event)
        assert all(site == site.lower() and "/" not in site for site in SHOWN_SITES)


def test_the_night_goes_on_without_the_press(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """GDELT en panne : rien n'est publié sur la presse, et le reste de la nuit continue."""

    def broken(*_: object) -> PressYear:
        raise ValueError("400 relevés absents sur 413")

    monkeypatch.setattr(night_job.press, "read_press", broken)
    night = night_job._Night(TODAY, TODAY, TODAY, tmp_path)
    night_job._update_news(night, None)
    assert night.reports[sources.NEWS.name].status == "skipped"
    assert night.reports[sources.PRESS.name].status == "failed"
    assert not (tmp_path / NEWS.file_name()).exists()
