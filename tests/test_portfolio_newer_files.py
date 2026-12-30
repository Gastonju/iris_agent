"""Tests des fichiers communs écrits par une version plus récente d'Iris.

Un Iris installé chez quelqu'un lit pendant des mois des fichiers préparés par la dernière version.
Un ajout ne doit rien lui enlever, et un vrai changement de forme doit lui dire de se mettre à jour.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_contents import read_contents, write_contents
from modules.portfolio.adapters.published_economy import read_economy, write_economy
from modules.portfolio.adapters.published_groups import UnreadableGroup, read_member
from modules.portfolio.adapters.published_histories import read_histories, write_histories
from modules.portfolio.adapters.published_ideas import read_books, write_books
from modules.portfolio.adapters.published_index_funds import read_index_funds, write_index_funds
from modules.portfolio.adapters.published_news import read_news, write_news
from modules.portfolio.adapters.published_quotes import read_directory, write_directory
from modules.portfolio.adapters.published_rates import read_rates, write_rates
from modules.portfolio.adapters.published_securities import read_securities
from modules.portfolio.adapters.published_trends import read_trends, write_trends
from modules.portfolio.adapters.published_young import read_young, write_young
from modules.portfolio.adapters.shared_feeds import Received, SharedFeeds
from modules.portfolio.adapters.typed_json import NewerVersion, typed
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import Country, Inflation, Position, Rates
from modules.portfolio.entities.idea import Argument, Doubt, EventKind
from modules.portfolio.entities.trend import Caveat
from shared.launcher.ideas_page import doubt_text
from shared.web_file import WebFile
from tests._companies import american, group_files
from tests._economy import economy_book
from tests._funds import contents_book, index_fund_book
from tests._holdings import FULL_YEAR, WORLD, closes, price_book, wave
from tests._ideas import APPLE, FILING, book, edition, idea
from tests._news import news_book
from tests._securities import securities_edition
from tests._statements import TODAY
from tests._trends import rates, trend_book
from tests._young import young_book

_IDEAS = write_books({Currency.EURO: book()})
_TRENDS = write_trends(dict.fromkeys(Currency, trend_book()))
_COMPANIES = [american("320193", APPLE)]
# Chaque fichier JSON, et sa lecture.
_FILES: dict[str, tuple[dict[str, Any], Callable[..., Any]]] = {
    "ideas": (_IDEAS, read_books),
    "trends": (_TRENDS, read_trends),
    "news": (write_news(news_book()), read_news),
    "economy": (write_economy(economy_book()), read_economy),
    "young": (write_young(young_book()), read_young),
    "contents": (write_contents(contents_book()), read_contents),
    "index_funds": (write_index_funds(index_fund_book()), read_index_funds),
    "rates": (write_rates(rates()), read_rates),
    "histories": (
        write_histories(price_book({WORLD: closes(wave(1, weeks=FULL_YEAR))})),
        read_histories,
    ),
    "directory": (write_directory(_COMPANIES, rates()), read_directory),
}
_each_file = pytest.mark.parametrize("name", _FILES)


def _content(name: str) -> tuple[Any, Callable[..., Any]]:
    written, read = _FILES[name]
    return json.loads(json.dumps(written)), read


def _with_extras(content: Any) -> Any:
    """Le même contenu, avec un champ de plus dans chaque objet dont les champs sont fixes."""
    if isinstance(content, list):
        return [_with_extras(item) for item in content]
    if not isinstance(content, dict):
        return content
    found = {key: _with_extras(value) for key, value in content.items()}
    # Un objet rangé par devise, par marché ou par titre n'a pas de champs fixes.
    is_record = all(key.islower() and key.replace("_", "").isalpha() for key in found)
    return found | ({"added_later": 1} if is_record and found else {})


class TestAdditions:
    """Ce qui est en plus est laissé de côté ; ce qui manque fait refuser le fichier."""

    @_each_file
    def test_one_more_field_changes_nothing(self, name: str) -> None:
        content, read = _content(name)
        assert read(content | {"added_later": 1}, TODAY) == read(content, TODAY)

    @pytest.mark.parametrize(
        "name", ["ideas", "trends", "news", "economy", "young", "contents", "index_funds"]
    )
    def test_one_more_field_at_every_level(self, name: str) -> None:
        content, read = _content(name)
        assert read(_with_extras(content), TODAY) == read(content, TODAY)

    @_each_file
    def test_one_field_less_is_refused(self, name: str) -> None:
        content, read = _content(name)
        # Les premiers fichiers d'idées n'avaient pas de date d'arrêt : ils doivent rester lisibles.
        for field in content.keys() - {"stopped_on"}:
            with pytest.raises((ValueError, KeyError)):
                read({key: value for key, value in content.items() if key != field}, TODAY)

    @_each_file
    def test_a_newer_version_is_not_a_damaged_file(self, name: str) -> None:
        content, read = _content(name)
        with pytest.raises(NewerVersion):
            read(content | {"version": content["version"] + 1}, TODAY)
        for version in (0, True, "2", None):
            with pytest.raises(ValueError):
                read(content | {"version": version}, TODAY)

    def test_a_new_subject_hides_only_itself(self) -> None:
        content, read = _content("trends")
        known = read(content, TODAY)
        for found in content["books"].values():
            newer = json.loads(json.dumps(found["trends"][0]))
            found["trends"].append(newer | {"topic": "moon_dust"})
            found["trends"][0]["links"].append({"topic": "moon_dust", "strength": 0.9})
        content["books"]["SEK"] = content["books"]["EUR"]
        assert read(content, TODAY) == known

    def test_a_new_event_or_a_new_hypothesis_hides_only_itself(self) -> None:
        content, read = _content("news")
        known = read(content, TODAY)
        event = content["book"]["events"][0]
        newer = json.loads(json.dumps(event))
        event["effects"].append(event["effects"][0] | {"topic": "moon_dust"})
        content["book"]["events"] += [
            newer | {"event": "moon_landing"},
            # Un événement connu, mais dont toutes les hypothèses portent sur du nouveau.
            newer | {"event": "bird_flu", "effects": [event["effects"][-1]]},
        ]
        assert read(content, TODAY) == known

    def test_a_new_argument_is_said_never_hidden(self) -> None:
        """Le taire ferait paraître la société plus solide qu'elle ne l'est."""
        content, read = _content("ideas")
        content["books"]["EUR"]["ideas"][0]["arguments"].insert(0, {"doubt": "fraud", "value": 1})
        (found, *_) = read(content, TODAY)[Currency.EURO].ideas
        assert found.arguments[0] == Argument(Doubt.NEEDS_UPDATE, 1.0)
        content, read = _content("trends")
        content["books"]["EUR"]["trends"][0]["caveats"] = ["bubble"]
        assert read(content, TODAY)[Currency.EURO].trends[0].caveats == (Caveat.NEEDS_UPDATE,)

    def test_a_new_kind_of_declared_event_hides_only_itself(self) -> None:
        content, read = _content("ideas")
        found = content["books"]["EUR"]["ideas"][0]
        event = {"kind": "restructuring", "day": found["high_day"], "source": FILING}
        found["events"] = [event | {"kind": "cyberattack"}, event]
        (known, *_) = read(content, TODAY)[Currency.EURO].ideas
        assert [each.kind for each in known.events] == [EventKind.RESTRUCTURING]
        # Sans rien d'autre à dire, la page demande de mettre Iris à jour.
        found["events"], found["arguments"] = (
            [event | {"kind": "cyberattack"}],
            [{"doubt": "declared_event", "value": None}],
        )
        (known, *_) = read(content, TODAY)[Currency.EURO].ideas
        assert known.events == ()
        assert doubt_text(known, known.arguments[0]).endswith("Mets Iris à jour.")

    def test_these_codes_are_never_published(self) -> None:
        text = json.dumps([_IDEAS, _TRENDS])
        assert Doubt.NEEDS_UPDATE == Caveat.NEEDS_UPDATE and Doubt.NEEDS_UPDATE not in text

    def test_companies_of_another_country(self) -> None:
        content, read = _content("directory")
        known = read(content, TODAY)
        row = content["companies"]["320193"][1][0]
        content["companies"]["DE0007164600"] = ["de", [["DE0007164600", *row[1:]]]]
        content["companies"]["320193"][1][0] = [*row, "added later"]
        assert read(content, TODAY) == known
        content["companies"]["320193"][0] = "??"
        with pytest.raises(ValueError):
            read(content, TODAY)

    def test_accounts_of_a_group(self) -> None:
        ((_, content),) = group_files(_COMPANIES).items()
        known = read_member("320193", content, TODAY)
        content["320193"]["added_later"] = 1
        assert read_member("320193", content, TODAY) == known
        del content["320193"]["quarters"]
        with pytest.raises(UnreadableGroup):
            read_member("320193", content, TODAY)

    def test_list_of_securities(self, tmp_path: Path) -> None:
        files = securities_edition(tmp_path)
        data = next(data for name, data in files.items() if name.startswith("securities"))
        text = gzip.decompress(data).decode()
        known = read_securities(text)
        rows = list(csv.reader(io.StringIO(text)))
        wider = [[*row, "added_later" if rank == 0 else "1"] for rank, row in enumerate(rows)]
        assert read_securities("\n".join(map(",".join, wider))) == known
        # Une liste d'avant l'ajout du code des sociétés se lit encore.
        older = read_securities("\n".join(",".join(row[:-1]) for row in rows))
        assert older == (known[0], tuple(replace(each, issuer="") for each in known[1]))
        for damaged in ([row[:-2] for row in rows], [wider[0], *rows[1:]]):
            with pytest.raises(ValueError):
                read_securities("\n".join(map(",".join, damaged)))


@dataclass(frozen=True)
class _InstalledStorage:
    """Une réserve, telle que la lit l'Iris 0.2.1."""

    day: date
    from_usual: float


@dataclass(frozen=True)
class _InstalledEconomy:
    """L'économie, telle que la lit l'Iris 0.2.1 : il ne connaît pas le pétrole."""

    rates: tuple[Rates, ...] = ()
    inflation: tuple[Inflation, ...] = ()
    countries: tuple[Country, ...] = ()
    positions: tuple[Position, ...] = ()
    gas: _InstalledStorage | None = None


class TestOil:
    """Les réserves de pétrole sont arrivées dans un fichier déjà lu par des Iris installés."""

    def test_the_file_of_yesterday_is_still_read(self) -> None:
        content, read = _content("economy")
        for field in ("oil", "oil_emergency"):
            del content["book"][field]
        assert read(content, TODAY) == replace(economy_book(), oil=None, oil_emergency=None)
        # Les champs d'origine, eux, restent obligatoires.
        del content["book"]["gas"]
        with pytest.raises(ValueError):
            read(content, TODAY)

    def test_an_installed_iris_reads_the_new_file(self) -> None:
        content, _ = _content("economy")
        assert content["version"] == 1
        known = economy_book()
        assert known.gas is not None
        assert typed(_InstalledEconomy, content["book"]) == _InstalledEconomy(
            known.rates,
            known.inflation,
            known.countries,
            known.positions,
            _InstalledStorage(known.gas.day, known.gas.from_usual),
        )

    def test_an_edition_from_before_its_source_is_still_read(
        self, tmp_path: Path, site: _Site
    ) -> None:
        """Ni le pétrole ni sa mention n'y étaient."""

        def without_oil(content: Any) -> Any:
            del content["book"]["oil"], content["book"]["oil_emergency"]
            return content

        site.change("economy", without_oil)
        manifest = json.loads(site.files["manifest.json"])
        del manifest["sources"]["eia_oil"]
        site.files["manifest.json"] = json.dumps(manifest).encode()
        found = SharedFeeds(tmp_path / "pc", site).refresh(TODAY).economy
        assert found is not None
        assert found.content == replace(economy_book(), oil=None, oil_emergency=None)
        assert not any("Petroleum stocks" in notice for notice in found.notices)
        assert any("Natural gas storage" in notice for notice in found.notices)


class _Site:
    """Une édition en ligne. Compte ce qui est demandé."""

    def __init__(self, files: Path) -> None:
        self.files = {path.name: path.read_bytes() for path in files.iterdir()}
        self.asked: list[str] = []

    def __call__(self, address: str, _max_bytes: int) -> WebFile | None:
        name = address.rpartition("/")[2]
        self.asked.append(name)
        return WebFile(address, self.files[name]) if name in self.files else None

    def change(self, dataset: str, change: Callable[[Any], Any]) -> None:
        """Modifie un fichier, et le manifeste avec lui."""
        manifest = json.loads(self.files["manifest.json"])
        entry = manifest["datasets"][dataset]
        content = change(json.loads(gzip.decompress(self.files[entry["file"]])))
        data = gzip.compress(json.dumps(content).encode(), mtime=0)
        self.files[entry["file"]] = data
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        self.files["manifest.json"] = json.dumps(manifest).encode()


@pytest.fixture
def site(tmp_path: Path) -> _Site:
    return _Site(
        edition(
            tmp_path / "robot",
            book(),
            trends=dict.fromkeys(Currency, trend_book()),
            news=news_book(),
            economy=economy_book(),
            young=young_book(),
        )
    )


class TestRound:
    """Les cinq fichiers sont demandés ensemble."""

    def test_the_manifest_is_asked_once_a_round(self, tmp_path: Path, site: _Site) -> None:
        feeds = SharedFeeds(tmp_path / "pc", site)
        first = feeds.refresh(TODAY)
        assert None not in (first.ideas, first.trends, first.news, first.economy, first.young)
        assert site.asked.count("manifest.json") == 1 and len(site.asked) == 6
        site.asked.clear()
        assert feeds.refresh(TODAY) == first
        assert site.asked == ["manifest.json"]

    def test_without_internet_the_manifest_is_tried_again(self, tmp_path: Path) -> None:
        feeds = SharedFeeds(tmp_path / "pc", lambda *_: None)
        assert feeds.refresh(TODAY) == Received()

    @pytest.mark.parametrize("dataset", ["ideas", "trends", "news", "economy", "young-companies"])
    def test_a_newer_file_says_so_and_the_others_are_read(
        self, tmp_path: Path, site: _Site, dataset: str
    ) -> None:
        feeds = SharedFeeds(tmp_path / "pc", site)
        before = feeds.refresh(TODAY)
        assert not before.needs_update
        site.change(dataset, lambda content: content | {"version": 99})
        after = feeds.refresh(TODAY)
        assert after.needs_update
        known = (after.ideas, after.trends, after.news, after.economy, after.young)
        assert known.count(None) == 1
        # Ce qui était déjà là reste affiché, et la prochaine bonne édition efface le message.
        assert feeds.saved(TODAY) == before
        kept = before.updated(after)
        assert kept.needs_update and kept.ideas == before.ideas

    def test_a_damaged_file_does_not_ask_for_an_update(self, tmp_path: Path, site: _Site) -> None:
        site.change("trends", lambda content: content | {"books": {}})
        found = SharedFeeds(tmp_path / "pc", site).refresh(TODAY)
        assert found.trends is None and not found.needs_update

    def test_a_newer_manifest_needs_an_update_too(self, tmp_path: Path, site: _Site) -> None:
        manifest = json.loads(site.files["manifest.json"]) | {"schema_version": 2}
        site.files["manifest.json"] = json.dumps(manifest).encode()
        assert SharedFeeds(tmp_path / "pc", site).refresh(TODAY).needs_update


def test_an_idea_of_a_new_kind_leaves_the_others(tmp_path: Path) -> None:
    ideas = (idea("1"), idea("2"))
    content = json.loads(json.dumps(write_books({Currency.EURO: book(ideas=ideas)})))
    content["books"]["EUR"]["ideas"][0]["theme"] = "space_mining"
    assert read_books(content, TODAY)[Currency.EURO].ideas == ideas[1:]
    assert read_books(content, TODAY + timedelta(1))[Currency.EURO].tracked == book().tracked
