"""Tests de la lecture des pages sous Windows, avec un navigateur simulé.

Aucune vraie fenêtre n'est lue.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

if sys.platform != "win32":
    pytest.skip("UI Automation n'existe que sous Windows.", allow_module_level=True)

import comtypes

from modules.tutor import windows_page as module
from modules.tutor.page import FIELD_MARK, Page
from modules.tutor.windows_page import WindowsPageReader
from tests._tutor_scene import WINDOW

_PAGE = "Exercice 1\r\nQuel prix ?\r\n110\r\nVérifier\r\nExercice 2"
_START, _END = 0, 1


class FakeRange:
    """Morceau de texte, avec les noms de l'interface Windows."""

    def __init__(self, text: str, start: int, end: int) -> None:
        self.text, self.ends = text, [start, end]

    def GetText(self, limit: int) -> str:  # noqa: N802
        return self.text[self.ends[0] : self.ends[1]][:limit]

    def MoveEndpointByRange(self, mine: int, other: FakeRange, its: int) -> None:  # noqa: N802
        self.ends[mine] = other.ends[its]


def _list(*items: Any) -> Any:
    return SimpleNamespace(Length=len(items), GetElement=lambda index: items[index])


class FakeElement:
    """Morceau de page : un champ, un texte, ou le document entier."""

    def __init__(self, **properties: Any) -> None:
        self.properties = properties
        self.inside: list[FakeElement] = []
        self.place = (0, 0)
        self.pattern: Any = None
        self.CurrentIsOffscreen = False
        self.CurrentFrameworkId = "Chrome"

    def GetCachedPropertyValue(self, property_id: int) -> Any:  # noqa: N802
        names = {
            module._CONTROL_TYPE: "type",
            module._NAME: "name",
            module._HAS_FOCUS: "focus",
            module._IS_PASSWORD: "password",
            module._IS_OFFSCREEN: "offscreen",
            module._VALUE: "value",
            module._ARIA_ROLE: "role",
        }
        return self.properties.get(names[property_id])

    def GetCurrentPropertyValue(self, property_id: int) -> Any:  # noqa: N802
        return self.GetCachedPropertyValue(property_id)

    def FindAll(self, _scope: int, _condition: object) -> Any:  # noqa: N802
        return _list(*self.inside)

    def FindAllBuildCache(self, _scope: int, _condition: object, _cache: object) -> Any:  # noqa: N802
        return _list(*self.inside)

    def GetCurrentPattern(self, _pattern_id: int) -> Any:  # noqa: N802
        return self.pattern


class FakeText:
    """Accès au texte d'un document, comme Chrome."""

    def __init__(self, text: str, seen: tuple[int, int] | None = None) -> None:
        self.text, self.seen = text, seen

    def QueryInterface(self, _interface: object) -> FakeText:  # noqa: N802
        return self

    @property
    def DocumentRange(self) -> FakeRange:  # noqa: N802
        return FakeRange(self.text, 0, len(self.text))

    def RangeFromChild(self, element: FakeElement) -> FakeRange:  # noqa: N802
        if element.place == (0, 0):
            raise ValueError("hors du texte")
        return FakeRange(self.text, *element.place)

    def GetVisibleRanges(self) -> Any:  # noqa: N802
        return _list(FakeRange(self.text, *self.seen)) if self.seen else _list()


def _field(value: str, *, label: str = "Ta réponse", place: int = -1, **more: Any) -> FakeElement:
    field = FakeElement(type=module._EDIT, name=label, value=value, **more)
    start = _PAGE.index(value) if place < 0 else place
    field.place = (start, start + len(value))
    return field


def _document(
    text: str, *inside: FakeElement, seen: tuple[int, int] | None = None, framework: str = "Chrome"
) -> FakeElement:
    document = FakeElement()
    document.pattern = FakeText(text, seen)
    document.inside = list(inside)
    document.CurrentFrameworkId = framework
    return document


def _read(*documents: FakeElement) -> Page | None:
    return _reader(*documents).read(WINDOW)


def _reader(*documents: FakeElement) -> WindowsPageReader:
    reader = WindowsPageReader.__new__(WindowsPageReader)
    window = FakeElement()
    window.inside = list(documents)
    fake: Any = reader
    fake._automation = SimpleNamespace(
        ElementFromHandle=lambda _handle: window, CreatePropertyCondition=lambda *_: None
    )
    fake._api = SimpleNamespace(IUIAutomationTextPattern=None)
    fake._request = fake._is_edit = fake._is_text_or_edit = None
    fake._document = None
    return reader


def test_the_answer_is_taken_out_of_the_text() -> None:
    page = _read(_document(_PAGE, _field("110", focus=True)))
    assert page is not None
    assert page.text == f"Exercice 1\nQuel prix ?\n{FIELD_MARK}\nVérifier\nExercice 2"
    [answer] = page.fields
    assert (answer.label, answer.value, answer.has_focus) == ("Ta réponse", "110", True)


def test_the_visible_part_is_located_in_the_cleaned_text() -> None:
    start = _PAGE.index("Quel prix")
    page = _read(_document(_PAGE, _field("110"), seen=(start, _PAGE.index("Exercice 2"))))
    assert page is not None
    first, last = page.visible
    assert page.text[first:last].strip() == f"Quel prix ?\n{FIELD_MARK}\nVérifier"


def test_an_empty_field_still_has_its_place() -> None:
    page = _read(_document("Prix : \r\nFin", _field("", place=7)))
    assert page is not None
    assert page.text == f"Prix : {FIELD_MARK}\nFin"


def test_a_page_with_a_password_is_never_read() -> None:
    assert _read(_document(_PAGE, _field("110", password=True))) is None


def test_a_search_field_and_an_essay_are_not_answers() -> None:
    essay = "mot " * 200
    text = f"cherche\r\n{essay}\r\nfin"
    search = _field("cherche", place=0, role="searchbox")
    search.place = (0, 7)
    long_text = FakeElement(type=module._EDIT, name="", value=essay)
    long_text.place = (9, 9 + len(essay))
    # Le tout premier caractère : (0, 7) n'est pas « hors du texte ».
    page = _read(_document(text, search, long_text))
    assert page is not None
    assert page.fields == ()


def test_a_field_drawn_outside_the_text_is_ignored() -> None:
    outside = FakeElement(type=module._EDIT, name="Zoom", value="100 %")
    page = _read(_document(_PAGE, outside, _field("110")))
    assert page is not None
    assert [answer.value for answer in page.fields] == ["110"]


def test_the_document_with_the_most_text_is_the_pdf() -> None:
    page = _read(_document("barre d'outils"), _document(_PAGE))
    assert page is not None
    assert "Exercice 1" in page.text


def test_a_pdf_of_this_computer_is_found_by_its_address(tmp_path: Path) -> None:
    file = tmp_path / "Cours n°4.pdf"
    file.touch()
    # Le lecteur de PDF est un document à part, dans la page qui porte l'adresse.
    around = _document("barre d'outils")
    around.properties["value"] = file.as_uri()
    page = _read(around, _document(_PAGE))
    assert page is not None
    assert page.pdf == file


def test_the_boxes_of_the_pdf_viewer_are_not_answers(tmp_path: Path) -> None:
    """« Numéro de page » et « Zoom » faisaient passer tous les cours pour des exercices."""
    file = tmp_path / "Lecture 4.pdf"
    file.touch()
    text = "1 / 73\r\nChapter 4"
    shown = _document(text, _field("1", label="Page number", place=0, focus=True))
    shown.properties["value"] = file.as_uri()
    page = _read(shown)
    assert page is not None
    assert page.fields == ()
    assert FIELD_MARK not in page.text


@pytest.mark.parametrize(
    ("label", "is_answer"),
    [
        ("Votre e-mail *", False),
        ("Nom", False),
        ("Laisser un commentaire", False),
        ("Add a comment…", False),
        ("Page number", False),
        ("Nom de la molécule", True),
        ("Comment évolue le prix ?", True),
        ("", True),
    ],
)
def test_what_is_asked_to_a_visitor_is_not_an_exercise(label: str, is_answer: bool) -> None:
    page = _read(_document(_PAGE, _field("110", label=label)))
    assert page is not None
    assert bool(page.fields) is is_answer
    # Ce que la personne a tapé dans un tel champ n'est jamais gardé.
    assert "110" not in page.text


def test_a_web_page_has_no_file() -> None:
    document = _document(_PAGE)
    document.properties["value"] = "https://example.org/cours.pdf"
    page = _read(document)
    assert page is not None
    assert page.pdf is None
    assert page.address == "https://example.org/cours.pdf"


def test_the_address_follows_a_site_that_never_changes_its_title() -> None:
    document = _document(_PAGE)
    document.properties["value"] = "https://example.org/"
    reader = _reader(document)
    home = reader.read(WINDOW)
    document.properties["value"] = "https://example.org/lecon/3"
    lesson = reader.read(WINDOW)
    assert home is not None and lesson is not None
    assert (home.address, lesson.address) == ("https://example.org/", "https://example.org/lecon/3")


def test_the_address_is_the_one_of_the_tab_on_screen(tmp_path: Path) -> None:
    """Firefox donne les pages de tous les onglets, dans leur ordre d'ouverture."""
    file = tmp_path / "Autre cours.pdf"
    file.touch()
    behind, shown = _document("Autre cours, dans un autre onglet"), _document(_PAGE)
    behind.properties["value"] = file.as_uri()
    behind.CurrentIsOffscreen = True
    shown.properties["value"] = "https://example.org/lecon/3"
    page = _read(behind, shown)
    assert page is not None
    assert (page.address, page.pdf) == ("https://example.org/lecon/3", None)


def test_a_word_document_has_no_address() -> None:
    page = _read(_document(_PAGE))
    assert page is not None
    assert page.address == ""


def test_firefox_is_read_piece_by_piece() -> None:
    def text(name: str, **more: Any) -> FakeElement:
        return FakeElement(type=module._TEXT, name=name, **more)

    answer = FakeElement(type=module._EDIT, name="Ta réponse", value="110")
    page = _read(
        _document(
            "Exercice 1Quel prix ?110Vérifier",
            text("Exercice 1", offscreen=True),
            text("Quel prix ?"),
            text("Quel prix ?"),
            answer,
            # Firefox répète le contenu du champ.
            text("110"),
            text("Vérifier"),
            framework="Gecko",
        )
    )
    assert page is not None
    assert page.text == f"Exercice 1\nQuel prix ?\n{FIELD_MARK}\nVérifier"
    assert page.text[slice(*page.visible)].startswith("Quel prix ?")


def test_an_application_that_stops_answering_gives_nothing_then_recovers() -> None:
    document = _document(_PAGE, _field("110"))
    reader = _reader(document)
    assert reader.read(WINDOW) is not None
    working = document.pattern

    class _Broken:
        @property
        def DocumentRange(self) -> FakeRange:  # noqa: N802
            raise comtypes.COMError(-2147220991, "", (None,) * 5)

    fake: Any = reader
    fake._document = module._Document(WINDOW, document, _Broken(), False, None, True, None)
    assert reader.read(WINDOW) is None
    document.pattern = working
    assert reader.read(WINDOW) is not None


def test_icons_of_the_page_are_not_taken_for_answers() -> None:
    page = _read(_document(f"Menu {FIELD_MARK}\ue001\r\nExercice 1"))
    assert page is not None
    assert FIELD_MARK not in page.text


@pytest.mark.parametrize(
    ("process", "expected"), [("chrome.exe", True), ("winword.exe", True), ("keepass.exe", False)]
)
def test_only_study_applications_are_looked_at(
    monkeypatch: pytest.MonkeyPatch, process: str, expected: bool
) -> None:
    api = SimpleNamespace(
        GetForegroundWindow=lambda: 1,
        IsIconic=lambda _window: False,
        GetWindowText=lambda _window: "TD 1",
        GetWindowRect=lambda _window: (10, 20, 110, 220),
        error=OSError,
    )
    monkeypatch.setattr(module, "win32gui", api)
    monkeypatch.setattr(module, "_process_name", lambda _window: process)
    window = _reader().active()
    assert (window is not None) is expected
    if window is not None:
        assert (window.area.width, window.area.height) == (100, 200)
