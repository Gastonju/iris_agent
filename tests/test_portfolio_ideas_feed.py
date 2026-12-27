"""Tests du module Portfolio : ce qu'il télécharge, ce qu'il refuse, et ce qu'il montre."""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from modules.portfolio import portfolio
from modules.portfolio.adapters import published_file
from modules.portfolio.adapters.ideas_feed import Edition, IdeasFeed
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import IdeaBook, Market, Region, SearchSteps, Theme
from modules.portfolio.entities.trend import Gains, TrendBook
from modules.portfolio.portfolio import Portfolio
from shared.app_settings import SettingsStore
from shared.module_status import ModuleStatus
from shared.web_file import WebFile
from tests._ideas import LAST_DAY, book, edition, foreign_idea, idea, tracked
from tests._statements import TODAY
from tests._trends import trend_book

_RELEASE = "https://github.com/Gastonju/iris_agent/releases/download/market-data/"


class _Site:
    """Version GitHub en mémoire. Note chaque adresse demandée."""

    def __init__(self, files: Path | None = None) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        if files is not None:
            self.put(files)

    def put(self, files: Path) -> None:
        self.files = {path.name: path.read_bytes() for path in files.iterdir()}

    def __call__(self, address: str, max_bytes: int) -> WebFile | None:
        assert address.startswith(_RELEASE)
        name = address.removeprefix(_RELEASE)
        self.asked.append(name)
        data = self.files.get(name)
        return None if data is None or len(data) > max_bytes else WebFile(address, data)

    @property
    def manifest(self) -> Any:
        return json.loads(self.files["manifest.json"])

    @manifest.setter
    def manifest(self, content: Any) -> None:
        self.files["manifest.json"] = json.dumps(content).encode()

    @property
    def data_name(self) -> str:
        name: str = self.manifest["datasets"]["ideas"]["file"]
        return name


@pytest.fixture
def site(tmp_path: Path) -> _Site:
    return _Site(edition(tmp_path / "robot", book()))


@pytest.fixture
def feed(tmp_path: Path, site: _Site) -> IdeasFeed:
    return IdeasFeed(tmp_path / "pc", site)


class TestFeed:
    """Le fichier de la tâche de nuit, lu par l'application."""

    def test_the_file_of_the_night_job_is_read(self, feed: IdeasFeed) -> None:
        received = feed.refresh(TODAY)
        assert received is not None
        assert received.books == {Currency.EURO: book()}
        # Les mentions que Sparcero et Euronext demandent partout où leurs cours sont montrés.
        assert "Market data by Sparcero" in received.notices[0]
        assert "© 2026 Euronext N.V." in received.notices[1]
        assert "U.S. Securities and Exchange Commission" in received.notices[2]
        assert {"Company fundamentals by Sparcero.", "Source: ECB statistics."} < {
            *received.notices
        }

    def test_dollars_never_go_without_their_credit(self, tmp_path: Path) -> None:
        found = _Site(edition(tmp_path / "robot", book(), in_dollars=book()))
        content = found.manifest
        del content["sources"]["ecb_rates"]
        found.manifest = content
        assert IdeasFeed(tmp_path / "pc", found).refresh(TODAY) is None

    @pytest.mark.parametrize("is_worldwide", [True, False])
    def test_an_edition_without_the_credits_from_abroad(
        self, tmp_path: Path, is_worldwide: bool
    ) -> None:
        """Une ancienne édition ne les connaît pas. Une nouvelle ne peut pas les oublier."""
        steps = {Market.WORLD if is_worldwide else Market.AMERICAN: SearchSteps(1, 1, 1)}
        found = _Site(edition(tmp_path / "robot", book(steps=steps, ideas=())))
        content = found.manifest
        del content["sources"]["sparcero_accounts"]
        found.manifest = content
        received = IdeasFeed(tmp_path / "pc", found).refresh(TODAY)
        assert (received is None) is is_worldwide

    def test_the_last_edition_is_kept_on_the_computer(
        self, feed: IdeasFeed, tmp_path: Path
    ) -> None:
        assert feed.saved(TODAY) is None
        received = feed.refresh(TODAY)
        offline = IdeasFeed(tmp_path / "pc", _Site())
        assert offline.saved(TODAY) == received is not None
        assert offline.refresh(TODAY) is None
        assert offline.saved(TODAY) == received

    def test_an_unchanged_file_is_not_downloaded_again(self, feed: IdeasFeed, site: _Site) -> None:
        first = feed.refresh(TODAY)
        site.asked.clear()
        assert feed.refresh(TODAY) == first
        assert site.asked == ["manifest.json"]

    def test_only_the_last_file_is_kept(self, feed: IdeasFeed, site: _Site, tmp_path: Path) -> None:
        feed.refresh(TODAY)
        site.put(edition(tmp_path / "next", book(ideas=()), "20261228T041755Z"))
        received = feed.refresh(TODAY)
        assert received is not None and received.books[Currency.EURO].ideas == ()
        names = {path.name for path in (tmp_path / "pc").iterdir()}
        assert names == {"manifest.json", site.data_name}

    def test_a_damaged_copy_is_downloaded_again(
        self, feed: IdeasFeed, site: _Site, tmp_path: Path
    ) -> None:
        feed.refresh(TODAY)
        (tmp_path / "pc" / site.data_name).write_bytes(b"cut")
        assert feed.saved(TODAY) is None
        received = feed.refresh(TODAY)
        assert received is not None and received.books == {Currency.EURO: book()}

    def test_a_full_disk_does_not_hide_the_ideas(self, site: _Site, tmp_path: Path) -> None:
        (tmp_path / "pc").write_text("un fichier à la place du dossier", encoding="utf-8")
        assert IdeasFeed(tmp_path / "pc", site).refresh(TODAY) is not None


def _no_ideas(site: _Site) -> None:
    content = site.manifest
    del content["datasets"]["ideas"]
    site.manifest = content


def _other_schema(site: _Site) -> None:
    site.manifest = site.manifest | {"schema_version": 2}


def _no_credit(site: _Site) -> None:
    content = site.manifest
    del content["sources"]["sparcero_prices"]
    site.manifest = content


def _empty_credit(site: _Site) -> None:
    content = site.manifest
    content["sources"]["euronext_prices"]["attribution"] = ""
    site.manifest = content


def _rename(name: str) -> Callable[[_Site], None]:
    def change(site: _Site) -> None:
        content = site.manifest
        site.files[name] = site.files[site.data_name]
        content["datasets"]["ideas"]["file"] = name
        site.manifest = content

    return change


def _replace_data(data: bytes) -> Callable[[_Site], None]:
    """Autre contenu, avec la bonne empreinte : seul le contenu est en cause."""

    def change(site: _Site) -> None:
        content = site.manifest
        site.files[site.data_name] = data
        content["datasets"]["ideas"]["sha256"] = hashlib.sha256(data).hexdigest()
        site.manifest = content

    return change


def _damaged(site: _Site) -> None:
    site.files[site.data_name] += b" "


def _missing(site: _Site) -> None:
    del site.files[site.data_name]


def _unreadable_manifest(site: _Site) -> None:
    site.files["manifest.json"] = b"<html>"


@pytest.mark.parametrize(
    "spoil",
    [
        _unreadable_manifest,
        _no_ideas,
        _other_schema,
        _no_credit,
        _empty_credit,
        _damaged,
        _missing,
        _rename("../../ideas.0123456789ab.json.gz"),
        _rename("C:ideas.0123456789ab.json.gz"),
        _rename("other.0123456789ab.json.gz"),
        _replace_data(b"not a gzip file"),
        _replace_data(gzip.compress(b"")[:10] + b"\xff" * 40),
        _replace_data(gzip.compress(b"[]")[:-9]),
        _replace_data(gzip.compress(b"[" * 200_000)),
        _replace_data(gzip.compress(b'{"version": 1}')),
        _replace_data(gzip.compress(b"[]")),
    ],
)
def test_a_wrong_edition_is_refused_and_the_last_good_one_stays(
    feed: IdeasFeed, site: _Site, tmp_path: Path, spoil: Callable[[_Site], None]
) -> None:
    good = feed.refresh(TODAY)
    before = {path.name for path in tmp_path.rglob("*")}
    site.put(edition(tmp_path / "robot", book(ideas=()), "20261228T041755Z"))
    before |= {path.name for path in tmp_path.rglob("*")}
    spoil(site)
    assert feed.refresh(TODAY) is None
    assert feed.saved(TODAY) == good is not None
    assert {path.name for path in tmp_path.rglob("*")} == before


def test_a_file_that_grows_too_much_is_refused(
    feed: IdeasFeed, site: _Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = len(gzip.decompress(site.files[site.data_name]))
    monkeypatch.setattr(published_file, "_LARGEST_CONTENT", size - 1)
    assert feed.refresh(TODAY) is None
    monkeypatch.setattr(published_file, "_LARGEST_CONTENT", size)
    assert feed.refresh(TODAY) is not None


class _Bench:
    """Le module, avec un site en mémoire. Les travaux lents attendent `work()`."""

    def __init__(self, folder: Path) -> None:
        self.settings = SettingsStore(folder / "settings.json")
        self.site = _Site()
        self.today = TODAY
        self.waiting: list[Callable[[], None]] = []
        self.changes = 0
        self._folder = folder
        self.module = self.restart()

    def restart(self) -> Portfolio:
        feed = IdeasFeed(self._folder / "pc", self.site)
        self.module = Portfolio(
            self.settings,
            feed,
            run=self.waiting.append,
            today=lambda: self.today,
            shared_feeds=SharedFeeds(self._folder / "shared", self.site),
        )
        self.module.changed.connect(self._count)
        return self.module

    def _count(self) -> None:
        self.changes += 1

    def publish(self, *, in_dollars: IdeaBook | None = None, **changes: object) -> None:
        self.site.put(edition(self._folder / "robot", book(**changes), in_dollars=in_dollars))

    def receive(self, *, in_dollars: IdeaBook | None = None, **changes: object) -> Portfolio:
        """Démarre le module et lui donne une édition."""
        self.publish(in_dollars=in_dollars, **changes)
        self.module.start()
        self.work()
        return self.module

    def work(self) -> None:
        self.module._ask()
        while self.waiting:
            self.waiting.pop(0)()


@pytest.fixture
def bench(qt_app: QApplication, tmp_path: Path) -> _Bench:
    del qt_app
    return _Bench(tmp_path)


class TestModule:
    """Marche seul, sans rien demander."""

    def test_starts_by_itself_and_shows_ideas(self, bench: _Bench) -> None:
        bench.publish()
        bench.module.start()
        assert bench.module.status is ModuleStatus.STARTING
        assert bench.module._timer.isActive() and bench.module._soon.isActive()
        bench.work()
        assert bench.module.status is ModuleStatus.RUNNING
        assert bench.module.ideas == book().ideas
        assert bench.changes == 1

    def test_the_file_of_the_night_is_read_where_it_is_still_yesterday(
        self, qt_app: QApplication, tmp_path: Path, site: _Site, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Il est 5 h 30 à Paris et 23 h 30 la veille à New York : l'édition du jour s'y lit."""
        del qt_app

        class InNewYork(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> datetime:
                moment = datetime(2026, 12, 26, 4, 30, tzinfo=UTC)
                return moment.astimezone(tz or timezone(timedelta(hours=-5)))

        monkeypatch.setattr(portfolio, "datetime", InNewYork)
        assert InNewYork.now().date() == TODAY - timedelta(1)
        settings, feed = SettingsStore(tmp_path / "settings.json"), IdeasFeed(tmp_path / "pc", site)
        shared = SharedFeeds(tmp_path / "shared", site)
        module = Portfolio(settings, feed, run=lambda work: work(), shared_feeds=shared)
        module._ask()
        assert module.book == book()

    def test_says_when_nothing_could_be_received(self, bench: _Bench) -> None:
        bench.module.start()
        bench.work()
        assert bench.module.status is ModuleStatus.UNAVAILABLE
        assert (bench.module.book, bench.module.ideas, bench.module.notices) == (None, (), ())
        assert bench.module.record.issued == 0
        bench.publish()
        bench.work()
        assert bench.module.status is ModuleStatus.RUNNING

    def test_tries_again_soon_when_the_internet_was_not_ready(self, bench: _Bench) -> None:
        bench.module.start()
        bench.module._soon.stop()
        bench.work()
        assert bench.module._soon.isActive()
        assert bench.module._soon.interval() < bench.module._timer.interval()
        bench.module._soon.stop()
        bench.publish()
        bench.work()
        assert not bench.module._soon.isActive()

    def test_a_failure_received_once_switched_off_asks_nothing_more(self, bench: _Bench) -> None:
        bench.module.start()
        bench.module._ask()
        bench.module.set_enabled(False)
        bench.waiting.pop()()
        assert not bench.module._soon.isActive()

    def test_the_last_ideas_are_there_at_the_next_start_without_internet(
        self, bench: _Bench
    ) -> None:
        bench.receive()
        bench.site.files.clear()
        bench.restart().start()
        assert bench.module.status is ModuleStatus.RUNNING
        bench.work()
        assert bench.module.ideas == book().ideas

    def test_asks_once_at_a_time(self, bench: _Bench) -> None:
        bench.module.start()
        bench.waiting.clear()  # Au départ, il ouvre aussi le portefeuille de la personne.
        bench.module._ask()
        bench.module._ask()
        assert len(bench.waiting) == 1

    def test_an_unexpected_error_does_not_stop_it_for_good(
        self, bench: _Bench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bench.publish()
        bench.module.start()

        def fail(_feed: IdeasFeed, _today: date) -> Edition | None:
            raise RuntimeError

        with monkeypatch.context() as broken:
            broken.setattr(IdeasFeed, "refresh", fail)
            with pytest.raises(RuntimeError):
                bench.work()
        bench.work()
        assert bench.module.status is ModuleStatus.RUNNING

    def test_switched_off_it_downloads_nothing_even_after_a_restart(self, bench: _Bench) -> None:
        module = bench.receive()
        module.set_enabled(False)
        assert module.status is ModuleStatus.PAUSED
        assert module.ideas == ()
        assert not module._timer.isActive() and not module._soon.isActive()
        bench.restart().start()
        assert bench.module.status is ModuleStatus.PAUSED
        assert not bench.module._timer.isActive() and not bench.module._soon.isActive()
        bench.module.set_enabled(True)
        assert bench.module.ideas == book().ideas
        bench.restart().start()
        assert bench.module.status is ModuleStatus.RUNNING


class TestShownIdeas:
    """Trois au plus, et aucune quand il n'y a rien d'honnête à montrer."""

    def test_three_at_most_and_never_the_same_bet(self, bench: _Bench) -> None:
        many = tuple(idea(str(n), moves_with=("1",) if n == 2 else ()) for n in range(1, 7))
        module = bench.receive(ideas=many)
        assert [shown.company for shown in module.ideas] == ["1", "3", "4"]

    def test_themes_hide_ideas_without_changing_them(self, bench: _Bench) -> None:
        chip, drug = idea("1"), idea("2", theme=Theme.HEALTH)
        mine = idea("3", theme=Theme.MATERIALS)
        module = bench.receive(ideas=(chip, drug, mine))
        assert module.ideas == (chip, drug, mine)
        module.choose_theme("health", True)
        assert module.ideas == (drug,)
        module.choose_theme("materials", True)
        assert module.ideas == (drug, mine)
        assert module.chosen_themes == {Theme.HEALTH, Theme.MATERIALS}
        module.choose_theme("health", False)
        assert module.ideas == (mine,)
        restarted = bench.restart()
        restarted.start()
        assert restarted.ideas == (mine,)
        module.choose_theme("materials", False)
        assert module.ideas == (chip, drug, mine)

    def test_parts_of_the_world_hide_ideas_too(self, bench: _Bench) -> None:
        american, german = idea("1"), foreign_idea("2")
        french = foreign_idea("3", region=Region.FRANCE, theme=Theme.HEALTH)
        module = bench.receive(ideas=(american, german, french))
        assert module.ideas == (american, german, french)
        module.choose_region("france", True)
        assert module.ideas == (french,)
        module.choose_theme("industry", True)
        assert module.ideas == ()
        module.choose_region("europe", True)
        assert module.ideas == (german,)
        restarted = bench.restart()
        restarted.start()
        assert restarted.chosen_regions == {Region.FRANCE, Region.EUROPE}
        assert restarted.ideas == (german,)

    @pytest.mark.parametrize("setting", ["portfolio_themes", "portfolio_regions"])
    @pytest.mark.parametrize("saved", ["health", 3, ["unknown", 4, None], {"health": 1}])
    def test_damaged_choices_are_ignored(self, bench: _Bench, setting: str, saved: object) -> None:
        bench.settings.set(setting, saved)
        assert bench.receive().ideas == book().ideas

    def test_nothing_is_shown_with_old_prices(self, bench: _Bench) -> None:
        module = bench.receive()
        bench.today = LAST_DAY + timedelta(days=10)
        assert not module.is_outdated and module.ideas
        bench.today += timedelta(days=1)
        assert module.is_outdated and not module.ideas
        assert module.book is not None

    @pytest.mark.parametrize(("gain", "count", "shown"), [(0.02, 20, 0), (0.03, 20, 1), (0, 19, 1)])
    def test_ideas_stop_when_a_year_shows_they_are_worth_nothing(
        self, bench: _Bench, gain: float, count: int, shown: int
    ) -> None:
        """Règle publique : vingt idées suivies un an, et pas mieux que le fonds Monde."""
        year_ago = TODAY - timedelta(days=365)
        old = tuple(
            tracked(str(n), found_on=year_ago, price_day=year_ago, gain=gain, fund_gain=0.02)
            for n in range(count)
        )
        module = bench.receive(tracked=old)
        assert len(module.ideas) == shown


class TestCurrency:
    """Une liste et un bilan par devise, les mêmes pour tous ceux qui la choisissent."""

    def test_the_choice_brings_its_own_list_and_is_kept(self, bench: _Bench) -> None:
        year_ago = TODAY - timedelta(days=365)
        failed = tuple(tracked(str(n), found_on=year_ago, price_day=year_ago) for n in range(20))
        in_dollars = book(ideas=(idea("7", price=63.0, high=120.0),), tracked=failed[:3])
        module = bench.receive(in_dollars=in_dollars)
        changes = bench.changes
        assert module.currency == module.chosen_currency == Currency.EURO
        assert (module.book, module.record.issued) == (book(), 1)
        module.choose_currency("USD")
        assert bench.changes == changes + 1
        assert module.currency == module.chosen_currency == Currency.DOLLAR
        assert (module.book, module.record.issued) == (in_dollars, 3)
        assert module.ideas == in_dollars.ideas
        restarted = bench.restart()
        restarted.start()
        assert restarted.book == in_dollars
        restarted.choose_currency("EUR")
        assert restarted.book == book()

    def test_a_failure_in_one_currency_does_not_hide_the_other(self, bench: _Bench) -> None:
        year_ago = TODAY - timedelta(days=365)
        failed = tuple(tracked(str(n), found_on=year_ago, price_day=year_ago) for n in range(20))
        module = bench.receive(in_dollars=book(tracked=failed))
        assert module.ideas
        module.choose_currency("USD")
        assert module.record.failed and not module.ideas

    def test_euros_until_the_other_list_arrives(self, bench: _Bench) -> None:
        module = bench.receive()
        module.choose_currency("USD")
        assert (module.chosen_currency, module.currency) == (Currency.DOLLAR, Currency.EURO)
        assert module.book == book()
        bench.publish(in_dollars=book(ideas=()))
        bench.work()
        assert module.currency is Currency.DOLLAR

    @pytest.mark.parametrize("saved", ["GBP", 3, ["USD"], None])
    def test_a_damaged_choice_means_euros(self, bench: _Bench, saved: object) -> None:
        bench.settings.set("portfolio_currency", saved)
        assert bench.receive(in_dollars=book(ideas=())).currency is Currency.EURO


class TestTrends:
    """Un second fichier, qui peut manquer sans gêner les idées, et l'inverse."""

    @staticmethod
    def _publish(bench: _Bench, in_dollars: TrendBook | None = None) -> None:
        books = {
            **dict.fromkeys(Currency, trend_book()),
            Currency.DOLLAR: in_dollars or trend_book(),
        }
        bench.site.put(edition(bench._folder / "robot", book(), trends=books))

    def test_they_come_with_the_ideas_and_say_their_sources(self, bench: _Bench) -> None:
        self._publish(bench)
        bench.module.start()
        assert (bench.module.trends, bench.module.trend_notices) == (None, ())
        assert not bench.module.are_trends_outdated
        bench.work()
        assert bench.module.trends == trend_book()
        assert "ETF data by Sparcero" in "\n".join(bench.module.trend_notices)
        assert bench.changes == 1

    def test_they_are_measured_again_in_the_chosen_currency(self, bench: _Bench) -> None:
        dollars = trend_book(world=Gains(0.04, 0.06, 0.31))
        self._publish(bench, dollars)
        bench.module.start()
        bench.work()
        bench.module.choose_currency("USD")
        assert bench.module.trends == dollars

    def test_ideas_do_without_them(self, bench: _Bench) -> None:
        module = bench.receive()
        assert module.trends is None
        assert module.ideas == book().ideas
        assert module.status is ModuleStatus.RUNNING

    def test_they_do_without_new_ideas(self, bench: _Bench) -> None:
        self._publish(bench)
        del bench.site.files[bench.site.data_name]
        bench.module.start()
        bench.work()
        assert bench.module.trends == trend_book()
        assert bench.module.book is None

    def test_the_last_ones_stay_when_the_internet_is_gone(self, bench: _Bench) -> None:
        self._publish(bench)
        bench.module.start()
        bench.work()
        bench.site.files.clear()
        bench.work()
        assert bench.module.trends == trend_book()
        bench.restart().start()
        assert bench.module.trends == trend_book()

    def test_old_prices_say_nothing_any_more(self, bench: _Bench) -> None:
        self._publish(bench)
        bench.module.start()
        bench.work()
        assert not bench.module.are_trends_outdated
        bench.today = TODAY + timedelta(days=15)
        assert bench.module.are_trends_outdated


class TestNewIdeas:
    """L'Accueil prévient une fois, pas tous les jours."""

    def test_an_idea_is_new_until_it_has_been_seen(self, bench: _Bench) -> None:
        module = bench.receive()
        assert module.new_ideas == 1
        module.mark_seen()
        assert module.new_ideas == 0
        restarted = bench.restart()
        restarted.start()
        assert restarted.new_ideas == 0

    def test_new_accounts_make_a_new_idea(self, bench: _Bench) -> None:
        bench.receive().mark_seen()
        later = idea(period_end=date(2026, 10, 31))
        bench.publish(ideas=(later, idea("2")))
        bench.work()
        assert bench.module.new_ideas == 2

    def test_a_hidden_idea_is_not_seen(self, bench: _Bench) -> None:
        module = bench.receive(ideas=(idea("1"), idea("2", theme=Theme.HEALTH)))
        module.choose_theme("health", True)
        module.mark_seen()
        module.choose_theme("health", False)
        assert module.new_ideas == 1

    def test_the_memory_does_not_grow_forever(self, bench: _Bench) -> None:
        bench.settings.set("portfolio_seen_ideas", [str(n) for n in range(200)])
        bench.receive().mark_seen()
        saved = bench.settings.get("portfolio_seen_ideas")
        assert isinstance(saved, list) and len(saved) == 200
        assert saved[-1] == "1:2026-09-30"

    @pytest.mark.parametrize("saved", ["1:2026-09-30", 3, [4, None]])
    def test_a_damaged_memory_is_ignored(self, bench: _Bench, saved: object) -> None:
        bench.settings.set("portfolio_seen_ideas", saved)
        assert bench.receive().new_ideas == 1
