"""Tests de l'onglet « Actualité » : les faits, les suppositions et les prix restent séparés."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import Event, NewsBook, Stage, Verdict
from modules.portfolio.entities.trend import Topic
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.use_cases.event_recipes import EXPECTED
from scripts.market_data.press_subjects import TOPICS
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import news_page, press_links
from shared.launcher.ideas_page import IdeasPage
from shared.launcher.news_page import (
    EVENT_TEXTS,
    STAGE_LABELS,
    STAGE_TEXTS,
    VERDICT_LABELS,
    NewsPage,
    most_unusual_attention,
)
from shared.launcher.overview_page import OverviewPage
from shared.launcher.trends_page import TOPIC_LABELS
from shared.ui_theme.theme import THEMES, theme_manager
from tests._ideas import book, edition, idea
from tests._news import READ_UNTIL, attention, event, headline, news_book
from tests._portfolio import shown_button, shown_text, started_portfolio
from tests._statements import TODAY
from tests._trends import trend, trend_book

Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec l'actualité demandée déjà reçue."""
    del qt_app
    made: list[Portfolio] = []

    def _make(news: NewsBook | None = None, today: date = TODAY) -> Portfolio:
        ideas = book(ideas=(idea("1", name="Alphatronics Inc."),))
        trends = dict.fromkeys(Currency, trend_book(trend(Topic.SEMICONDUCTORS)))
        files = edition(tmp_path / f"robot{len(made)}", ideas, trends=trends, news=news)
        module = started_portfolio(tmp_path / f"pc{len(made)}", files, today=today)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio) -> NewsPage:
    return NewsPage(theme_manager.current, module)


def _links(page: QWidget) -> str:
    return "\n".join(
        found.text() for found in page.findChildren(QLabel) if "<a href" in found.text()
    )


class TestEvents:
    def test_an_event_is_read_without_a_click(self, make: Make) -> None:
        page = _page(make(news_book()))
        said = shown_text(page)
        assert "Attaques sur la route du pétrole" in said and "On en parle moins" in said
        assert "34\nsites cette semaine, depuis le 28 février 2026" in said
        assert 'href="https://www.reuters.com/markets/hormuz-1"' in _links(page)
        assert "Ce qu'on peut en supposer" not in said

    def test_facts_assumptions_and_prices_are_kept_apart(self, make: Make) -> None:
        page = _page(make(news_book()))
        shown_button(page, "Détail").click()
        said = shown_text(page)
        titles = [
            "Ce que la presse rapporte",
            "Ce qu'on peut en supposer",
            "Ce que les prix ont fait depuis",
            "Ce qui rendrait ces suppositions fausses",
        ]
        assert [said.index(title) for title in titles] == sorted(map(said.index, titles))
        assert "ne prouve pas que l'événement en est la cause" in said
        shown_button(page, "Fermer").click()
        assert "Ce qu'on peut en supposer" not in shown_text(page)

    def test_a_wrong_assumption_is_shown_as_wrong(self, make: Make) -> None:
        page = _page(make(news_book()))
        shown_button(page, "Détail").click()
        lines = shown_text(page).splitlines()
        oil, krone, india = (lines.index(n) for n in ("Pétrole", "Couronne norvégienne", "Inde"))
        # Les gagnants attendus d'abord, puis les perdants.
        assert lines[oil + 1 : oil + 5] == ["hausse", "+85 %", "+16 %", "Comme prévu"]
        assert lines[krone + 1 : krone + 3] == ["hausse", "pas mesurable"]
        assert lines[india + 1 : india + 5] == ["baisse", "+9 %", "+16 %", "À l'inverse"]
        assert oil < krone < india

    def test_an_event_older_than_a_year_has_no_invented_start(self, make: Make) -> None:
        old = event(since=READ_UNTIL - timedelta(363))
        assert "depuis un an au moins" in shown_text(_page(make(news_book(events=(old,)))))

    def test_a_quiet_week(self, make: Make) -> None:
        said = shown_text(_page(make(news_book(events=()))))
        assert "Aucun des événements suivis ne revient dans la presse cette semaine." in said


class TestSubjects:
    def test_attention_and_price_are_side_by_side(self, make: Make) -> None:
        page = _page(make(news_book()))
        said = shown_text(page)
        assert "7,5 titres sur 1 000 ce mois-ci, contre 3,1 d'habitude." in said
        assert "+122 %" in said and "On en parle de plus en plus" in said
        assert "Un sujet dont on parle n'est pas un sujet qui rapporte." in said
        # Le pétrole n'a pas de cours cette nuit : un tiret, jamais un zéro.
        assert "–" in said.splitlines()

    def test_articles_open_with_what_to_think_of_them(self, make: Make) -> None:
        page = _page(make(news_book()))
        shown_button(page, "Articles").click()
        assert "Cela ne dit pas si le sujet rapporte." in shown_text(page)
        assert "Chip sales jump to a record" in _links(page)

    def test_a_subject_without_any_article_says_so(self, make: Make) -> None:
        page = _page(make(news_book(attention=(attention(headlines=()),))))
        shown_button(page, "Articles").click()
        assert "Aucun article à proposer cette semaine" in shown_text(page)

    def test_the_unusual_comes_first(self) -> None:
        steady = attention(Topic.GAS, stage=Stage.STEADY, share=20.0)
        small = attention(Topic.GOLD, stage=Stage.EMERGING, share=1.0)
        hyped = attention(Topic.SPACE, stage=Stage.OVERHEATED, share=4.0)
        ranked = most_unusual_attention([steady, small, hyped])
        assert [item.topic for item in ranked] == [Topic.SPACE, Topic.GOLD, Topic.GAS]

    def test_every_subject_is_one_click_away(self, make: Make) -> None:
        page = _page(make(news_book(attention=tuple(attention(topic) for topic in TOPICS))))
        labels = set(TOPIC_LABELS.values())
        assert sum(line in labels for line in shown_text(page).splitlines()) == 8
        shown_button(page, f"Voir les {len(TOPICS)} sujets").click()
        assert sum(line in labels for line in shown_text(page).splitlines()) == len(TOPICS)


class TestSafety:
    def test_a_title_cannot_change_the_page(self, make: Make) -> None:
        bad = headline('<img src=x> "Oil" & <a href="https://evil.com">prices</a>')
        page = _page(make(news_book(events=(event(headlines=(bad,)),))))
        links = _links(page)
        assert "<img" not in links and 'href="https://evil.com"' not in links
        assert "&lt;img src=x&gt;" in links

    def test_the_sources_are_always_there(self, make: Make) -> None:
        said = shown_text(_page(make(news_book())))
        for text in (
            "32 252 titres en anglais, lus sur 3 730 sites",
            "ne lit pas les articles",
            "The GDELT Project (https://www.gdeltproject.org/)",
            "Market data by Sparcero",
            "Source: ECB statistics.",
            "Euronext",
        ):
            assert text in said.replace("\u202f", " ").replace("\xa0", " "), text


class TestNothingToShow:
    def test_a_source_down_is_not_blamed_on_the_connection(self, make: Make) -> None:
        said = shown_text(_page(make()))
        assert "Pas d'actualité récente" in said and "Ton ordinateur n'y est pour rien" in said
        assert "connecté à Internet" not in said

    def test_nothing_received_at_all(self, make: Make) -> None:
        module = make()
        module._known = type(module._known)()
        said = shown_text(_page(module))
        assert "Pas d'actualité récente" in said and "connecté à Internet" in said

    def test_old_news_is_not_news(self, make: Make) -> None:
        page = _page(make(news_book(), today=TODAY + timedelta(days=15)))
        assert "Pas d'actualité récente" in shown_text(page)

    def test_still_starting(self, make: Make) -> None:
        module = make()
        module._known, module._has_asked = type(module._known)(), False
        assert "Iris va chercher l'actualité…" in shown_text(_page(module))

    def test_paused(self, make: Make) -> None:
        module = make(news_book())
        page = _page(module)
        module.set_enabled(False)
        assert "Iris ne va plus chercher l'actualité." in shown_text(page)
        shown_button(page, "Activer").click()
        assert "Événements en cours" in shown_text(page)


class TestElsewhere:
    """L'actualité se voit aussi sur la vue d'ensemble et sur les idées."""

    def test_on_the_overview(self, make: Make) -> None:
        opened: list[str] = []
        page = OverviewPage(
            theme_manager.current, make(news_book()), on_open=opened.append, on_search=str
        )
        said = shown_text(page)
        assert "Dans l'actualité" in said and "Attaques sur la route du pétrole" in said
        assert "The GDELT Project" in said
        assert "Pas d'actualité récente" in shown_text(
            OverviewPage(theme_manager.current, make(), on_open=str, on_search=str)
        )

    def test_articles_on_an_idea(self, make: Make) -> None:
        cited = {"1": (headline("Alphatronics shares sink"),)}
        page = IdeasPage(theme_manager.current, make(news_book(companies=cited)), on_company=print)
        page.show_list()
        assert "Dans la presse cette semaine" in shown_text(page)
        links = _links(page)
        assert "Alphatronics shares sink" in links
        assert 'href="https://news.google.com/search?q=Alphatronics+Inc."' in links

    def test_an_idea_nobody_wrote_about(self, make: Make) -> None:
        page = IdeasPage(theme_manager.current, make(news_book()), on_company=print)
        page.show_list()
        assert "Dans la presse" not in shown_text(page)
        assert "Chercher des articles sur Alphatronics Inc." in _links(page)


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(STAGE_LABELS) == set(STAGE_TEXTS) == set(news_page._STAGE_ORDER) == set(Stage)
    assert set(VERDICT_LABELS) == set(Verdict)
    assert set(EVENT_TEXTS) == set(EXPECTED) == set(Event)
    assert {topic for topics in EXPECTED.values() for topic in topics} <= set(TOPIC_LABELS)


def test_every_text_of_the_page_is_translated() -> None:
    texts = {"Actualité", *STAGE_LABELS.values(), *STAGE_TEXTS.values(), *VERDICT_LABELS.values()}
    texts |= {text for told in EVENT_TEXTS.values() for text in told}
    for module in (news_page, press_links):
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                if isinstance(node.args[0], ast.Constant):
                    texts.add(node.args[0].value)
    assert len(texts) > 60
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    page = NewsPage(THEMES[theme_name], make(news_book()))
    shown_button(page, "Details").click()
    said = shown_text(page)
    for text in (
        "34\nsites this week, since 28 February 2026",
        "What can be assumed from it",
        "As expected",
        "7.5 headlines in 1,000 this month, against 3.1 usually.",
    ):
        assert text in said, text
    assert {
        label.textFormat() for label in page.findChildren(QLabel) if "<a href" in label.text()
    } == {Qt.TextFormat.RichText}
