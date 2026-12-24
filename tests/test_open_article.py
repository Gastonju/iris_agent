"""Tests de la lecture d'un article dans le navigateur, simulé. Aucune vraie fenêtre n'est lue."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from modules.article_reader import open_article as module
from modules.article_reader.open_article import OpenArticle, article_pages
from modules.article_reader.open_pdf import ReaderWindow
from modules.article_reader.reading import Problem, ReadingError
from tests.test_web_article import ADDRESS, HEADLINES, STORY

WINDOW = ReaderWindow(7, "Le loup revient - Navigateur", (0, 0, 800, 600))


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_other_systems_find_no_article(system: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: system)
    pages = article_pages()
    assert pages.find(WINDOW) is None
    with pytest.raises(ReadingError):
        pages.read(OpenArticle(7, "Le loup", ADDRESS))


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="UI Automation")


class FakeElement:
    """Fenêtre, page ou morceau de page, avec les noms de l'interface Windows."""

    def __init__(self, text: str = "", *inside: FakeElement, hidden: bool = False, **what: Any):
        self.text, self.inside, self.what = text, inside, what
        self.CurrentIsOffscreen = hidden
        self.CurrentName = what.get("title", "")

    def GetCurrentPropertyValue(self, _property_id: int) -> object:  # noqa: N802
        return self.what.get("address")

    def _matching(self, condition: tuple[int, object]) -> list[FakeElement]:
        name = {
            module._CONTROL_TYPE_PROPERTY_ID: "kind",
            module._ARIA_ROLE_PROPERTY_ID: "role",
            module._AUTOMATION_ID_PROPERTY_ID: "id",
        }[condition[0]]
        return [element for element in self.inside if element.what.get(name) == condition[1]]

    def FindAll(self, _scope: int, condition: tuple[int, object]) -> Any:  # noqa: N802
        found = self._matching(condition)
        return SimpleNamespace(Length=len(found), GetElement=lambda index: found[index])

    def FindFirst(self, _scope: int, condition: tuple[int, object]) -> Any:  # noqa: N802
        return next(iter(self._matching(condition)), None)

    def GetCurrentPattern(self, _pattern_id: int) -> Any:  # noqa: N802
        return self

    def QueryInterface(self, _interface: object) -> Any:  # noqa: N802
        return self

    @property
    def DocumentRange(self) -> Any:  # noqa: N802
        return SimpleNamespace(GetText=lambda _limit: self.text)

    def RangeFromChild(self, element: FakeElement) -> Any:  # noqa: N802
        if element.CurrentIsOffscreen:
            raise ValueError("NULL COM pointer access")
        return element.DocumentRange


def _tab(
    address: str, *inside: FakeElement, title: str = "Le loup", hidden: bool = False, text: str = ""
) -> FakeElement:
    kind = module._DOCUMENT_CONTROL_TYPE_ID
    what = {"kind": kind, "address": address, "title": title}
    return FakeElement(text or HEADLINES, *inside, hidden=hidden, **what)


def _article(text: str = STORY, *, hidden: bool = False) -> FakeElement:
    return FakeElement(text, hidden=hidden, role="article")


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Accès au navigateur ; `tabs` dit ce qu'il affiche."""
    monkeypatch.setattr(module, "process_name", lambda _window_id: "firefox.exe")
    access: Any = module._WindowsArticlePages()
    access.tabs = [_tab(ADDRESS, _article())]
    access._automation = SimpleNamespace(
        ElementFromHandle=lambda _window_id: FakeElement("", *access.tabs),
        CreatePropertyCondition=lambda property_id, value: (property_id, value),
    )
    access._api = SimpleNamespace(IUIAutomationTextPattern=None)
    return access


@windows_only
def test_an_open_article_is_found_then_read(pages: Any) -> None:
    article = pages.find(WINDOW)
    assert article == OpenArticle(7, "Le loup", ADDRESS)
    source = pages.read(article)
    assert source.text == STORY
    assert not source.is_excerpt
    assert "journal.test" not in repr(article)


@windows_only
def test_only_the_tab_on_screen_is_read(pages: Any) -> None:
    """Firefox donne les pages de tous les onglets, dans leur ordre d'ouverture."""
    pages.tabs = [_tab(ADDRESS, _article(), hidden=True), _tab("https://boutique.test/panier")]
    assert pages.find(WINDOW) is None
    pages.tabs.append(_tab(f"{ADDRESS}-2", _article()))
    pages.tabs[1].CurrentIsOffscreen = True
    assert pages.find(WINDOW) == OpenArticle(7, "Le loup", f"{ADDRESS}-2")


@windows_only
def test_another_program_is_never_read(pages: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "process_name", lambda _window_id: "slack.exe")
    assert pages.find(WINDOW) is None


@windows_only
def test_a_pdf_in_firefox_is_not_an_article(pages: Any) -> None:
    """Il ne donne le texte que des pages proches de celle affichée."""
    viewer = FakeElement(id="viewerContainer")
    pages.tabs = [_tab("https://revue.test/lire/le-loup", viewer, text=STORY)]
    assert pages.find(WINDOW) is None


@windows_only
def test_a_hidden_part_of_the_page_does_not_stop_the_reading(pages: Any) -> None:
    pages.tabs = [_tab(ADDRESS, _article(hidden=True), _article())]
    assert pages.find(WINDOW) == OpenArticle(7, "Le loup", ADDRESS)


@windows_only
def test_a_page_left_before_the_click_is_never_read(pages: Any) -> None:
    article = pages.find(WINDOW)
    pages.tabs = [_tab("https://journal.test/2026/le-lynx", _article(), title="Le lynx")]
    with pytest.raises(ReadingError) as error:
        pages.read(article)
    assert error.value.problem is Problem.PAGE_LEFT


@windows_only
@pytest.mark.parametrize(
    "tab",
    [
        _tab(f"{ADDRESS}#les-bergers", _article(), title="Les bergers"),
        _tab("https://www.journal.com/le-loup?source=accueil", _article()),
        _tab(ADDRESS, _article(), title="(1) Le loup"),
    ],
    ids=["intertitre", "adresse réécrite", "titre modifié"],
)
def test_a_page_that_changes_its_address_or_title_is_still_the_same(
    pages: Any, tab: FakeElement
) -> None:
    article = pages.find(WINDOW)
    pages.tabs = [tab]
    assert pages.read(article).text == STORY


@windows_only
def test_an_article_for_subscribers_is_marked_as_cut(pages: Any) -> None:
    notice = f"{STORY}\nLa suite est réservée aux abonnés."
    pages.tabs = [_tab(ADDRESS, _article(), text=notice)]
    assert pages.read(pages.find(WINDOW)).is_excerpt


@windows_only
def test_a_browser_that_does_not_answer_is_ignored(pages: Any) -> None:
    def _fail(_window_id: int) -> None:
        raise OSError("texte secret")

    pages._automation.ElementFromHandle = _fail
    assert pages.find(WINDOW) is None
