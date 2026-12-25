"""Tests du champ de texte Windows, avec une application simulée.

Aucune vraie fenêtre n'est lue et aucune touche n'est tapée.
"""

from __future__ import annotations

import os
import sys
import weakref
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

if sys.platform != "win32":
    pytest.skip("UI Automation n'existe que sous Windows.", allow_module_level=True)

from modules.writing_coach import app_text
from modules.writing_coach import windows_text_field as module
from modules.writing_coach.faults import Fault
from modules.writing_coach.windows_text_field import WindowsTextField, WindowsTextFieldReader
from shared.screen_area import ScreenBox

_WINDOW = 42
_START, _END = 0, 1


@dataclass
class FakeChild:
    """Élément rangé dans le texte de Word."""

    CurrentControlType: int
    place: list[int]
    CurrentAutomationId: str = ""

    def fits(self, ends: list[int]) -> bool:
        return ends[0] <= self.place[0] and self.place[1] <= ends[1]


class FakeApp:
    """Application avec un seul champ, un curseur et une saisie au clavier."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.selection = (len(content), len(content))
        self.locked = False
        self.read_only: object = False
        self.typed: list[str] = []
        self.boxes: list[float] = [100.0, 50.0, 60.0, 20.0]
        self.retouch = lambda text: text
        # Position à laquelle l'application sélectionne vraiment, quand elle se trompe.
        self.shift = 0
        # Word et Chrome décalent les étendues quand on tape avant leur fin, pas Firefox.
        self.ranges_follow = True
        self.ranges: weakref.WeakSet[FakeRange] = weakref.WeakSet()
        # Word ne rend jamais plus de 65 000 caractères, quoi qu'on lui demande.
        self.most_read = 1_000_000
        # Éléments que Word range dans son texte : pages, tableaux, équations.
        self.children: list[FakeChild] = []

    @property
    def DocumentRange(self) -> FakeRange:  # noqa: N802
        return FakeRange(self, 0, len(self.content))

    def GetSelection(self) -> Any:  # noqa: N802
        chosen = FakeRange(self, *self.selection)
        return SimpleNamespace(Length=1, GetElement=lambda _index: chosen)

    def type_text(self, text: str, window: int) -> bool:
        assert window == _WINDOW
        if self.locked:
            return False
        self.typed.append(text)
        start, end = self.selection
        self.content = self.retouch(self.content[:start] + text + self.content[end:])
        self.selection = (start + len(text),) * 2
        if self.ranges_follow:
            for known in self.ranges:
                known.ends = [
                    at + len(text) - (end - start) * (at >= end) if at >= end else at
                    for at in known.ends
                ]
        return True

    def RangeFromChild(self, child: FakeChild) -> FakeRange:  # noqa: N802
        return FakeRange(self, *child.place)


class FakeRange:
    """Morceau de texte, avec les noms de l'interface Windows."""

    def __init__(self, app: FakeApp, start: int, end: int) -> None:
        self.app, self.ends = app, [start, end]
        app.ranges.add(self)

    def GetText(self, limit: int) -> str:  # noqa: N802
        most = self.app.most_read if limit < 0 else min(limit, self.app.most_read)
        return self.app.content[self.ends[0] : self.ends[1]][:most]

    def CompareEndpoints(self, mine: int, other: FakeRange, its: int) -> int:  # noqa: N802
        return self.ends[mine] - other.ends[its]

    def ExpandToEnclosingUnit(self, unit: int) -> None:  # noqa: N802
        assert unit == module._PARAGRAPH
        end = self.app.content.find("\n", self.ends[0])
        self.ends = [
            self.app.content.rfind("\n", 0, self.ends[0]) + 1,
            len(self.app.content) if end < 0 else end + 1,
        ]

    def GetChildren(self) -> SimpleNamespace:  # noqa: N802
        """Enfants directs : ceux d'une page ou d'un tableau se demandent à leur étendue."""
        inside = [c for c in self.app.children if c.fits(self.ends) and c.place != self.ends]
        direct = [c for c in inside if not any(o is not c and c.fits(o.place) for o in inside)]
        return SimpleNamespace(Length=len(direct), GetElement=direct.__getitem__)

    def Clone(self) -> FakeRange:  # noqa: N802
        return FakeRange(self.app, *self.ends)

    def MoveEndpointByRange(self, mine: int, other: FakeRange, its: int) -> None:  # noqa: N802
        self.ends[mine] = other.ends[its]

    def MoveEndpointByUnit(self, mine: int, _unit: int, count: int) -> None:  # noqa: N802
        self.ends[mine] = max(0, min(len(self.app.content), self.ends[mine] + count))
        self.ends[1 - mine] = (max if mine == _START else min)(self.ends[1 - mine], self.ends[mine])

    def FindText(self, words: str, _back: bool, _case: bool) -> FakeRange | None:  # noqa: N802
        at = self.app.content.find(words, *self.ends)
        return FakeRange(self.app, at, at + len(words)) if at >= 0 else None

    def Select(self) -> None:  # noqa: N802
        self.app.selection = (self.ends[0] + self.app.shift, self.ends[1] + self.app.shift)

    def GetBoundingRectangles(self) -> list[float]:  # noqa: N802
        return self.app.boxes

    def GetAttributeValue(self, _attribute: int) -> object:  # noqa: N802
        return self.app.read_only


@pytest.fixture(autouse=True)
def _fast_and_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_CONFIRM_DELAY_S", 0)
    monkeypatch.setattr(app_text, "_CONFIRM_DELAY_S", 0)
    monkeypatch.setattr(module, "_SELECT_TIMEOUT_S", 0)
    monkeypatch.setattr(app_text, "_TYPE_TIMEOUT_S", 0)
    monkeypatch.setattr(module.win32gui, "GetForegroundWindow", lambda: _WINDOW)
    monkeypatch.setattr(module.win32gui, "GetWindowRect", lambda _window: (0, 0, 400, 300))
    monkeypatch.setattr(module, "_process_name", lambda _process_id: "mail.exe")


def _field(
    app: FakeApp,
    monkeypatch: pytest.MonkeyPatch,
    *,
    is_chromium: bool = True,
    is_word: bool = False,
) -> WindowsTextField:
    monkeypatch.setattr(module, "type_text", app.type_text)
    place = SimpleNamespace(left=10, top=10, right=390, bottom=290)
    element = SimpleNamespace(CurrentBoundingRectangle=place, CachedProcessId=1)
    return WindowsTextField(element, app, (_WINDOW, (1,)), is_chromium=is_chromium, is_word=is_word)


def _fault(text: str, wrong: str, fix: str, nth: int = 0) -> Fault:
    start = -1
    for _ in range(nth + 1):
        start = text.index(wrong, start + 1)
    return Fault(start, wrong, fix, "", "")


@pytest.mark.parametrize("is_chromium", [True, False])
def test_the_right_occurrence_is_replaced(
    monkeypatch: pytest.MonkeyPatch, is_chromium: bool
) -> None:
    app = FakeApp("il a un a ici\r\net a la fin")
    field = _field(app, monkeypatch, is_chromium=is_chromium)
    app.content = app.content.replace("\r\n", "\n")
    text = field.text()
    assert text == "il a un a ici\net a la fin"
    assert field.replace(text, _fault(text, "a", "à", nth=1))
    assert app.content == "il a un à ici\net a la fin"


@pytest.mark.parametrize("is_chromium", [True, False])
def test_nothing_is_typed_when_the_app_selects_something_else(
    monkeypatch: pytest.MonkeyPatch, is_chromium: bool
) -> None:
    app = FakeApp("je vous envoi ça")
    app.shift = 1
    field = _field(app, monkeypatch, is_chromium=is_chromium)
    assert not field.replace(app.content, _fault(app.content, "envoi", "envoie"))
    assert app.typed == []


class ChromeRange(FakeRange):
    """Après une ligne vide, Chrome compte le retour à la ligne et la lettre ensemble."""

    def MoveEndpointByUnit(self, mine: int, _unit: int, count: int) -> None:  # noqa: N802
        stops = [
            index
            for index in range(len(self.app.content) + 1)
            # Vers l'avant, impossible de s'arrêter entre les deux.
            if count < 0 or not (index and self.app.content[index - 1] == "\v")
        ]
        for _ in range(abs(count)):
            ahead = [stop for stop in stops if (stop > self.ends[mine]) == (count > 0)]
            ahead = [stop for stop in ahead if stop != self.ends[mine]]
            if ahead:
                self.ends[mine] = min(ahead) if count > 0 else max(ahead)
        self.ends[1 - mine] = (max if mine == _START else min)(self.ends[1 - mine], self.ends[mine])


def test_a_word_after_an_empty_line_is_replaced_in_chrome(monkeypatch: pytest.MonkeyPatch) -> None:
    """« A+ » seul sur sa ligne : Chrome ne sélectionnait que « + »."""
    app = FakeApp("Merci.\n\vA+\nGaston")
    monkeypatch.setattr(
        FakeApp, "DocumentRange", property(lambda self: ChromeRange(self, 0, len(self.content)))
    )
    monkeypatch.setattr(ChromeRange, "FindText", lambda *_words: None)
    field = _field(app, monkeypatch)
    text = field.text()
    assert text is not None
    assert field.replace(text, _fault(text, "A+", "Bien cordialement"))
    assert app.content == "Merci.\n\vBien cordialement\nGaston"


def test_nothing_is_typed_at_the_same_word_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("a a b")
    app.shift = 2
    field = _field(app, monkeypatch)
    assert not field.replace(app.content, _fault(app.content, "a", "à"))
    assert app.typed == []


def test_nothing_is_typed_when_the_text_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça demain")
    field = _field(app, monkeypatch)
    text = "je vous envoi ça"
    assert not field.replace(text, _fault(text, "envoi", "envoie"))
    assert app.typed == []


def test_an_unexpected_result_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça")
    app.retouch = str.upper
    field = _field(app, monkeypatch)
    assert not field.replace(app.content, _fault(app.content, "envoi", "envoie"))


def test_automatic_changes_of_the_app_are_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("dis moi si ya un truc")
    app.retouch = lambda text: text.replace("'", "’").replace(" un", "\xa0un")
    field = _field(app, monkeypatch)
    assert field.replace(app.content, _fault(app.content, "si ya", "s'il y a"))
    # Le texte attendu ensuite a toujours l'apostrophe droite et l'espace ordinaire.
    text = "dis moi s'il y a un truc"
    assert field.replace(text, _fault(text, "dis moi", "dis-moi"))
    assert app.content == "dis-moi s’il y a\xa0un truc"


def test_a_forgotten_line_break_is_not_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Firefox ne rend plus le retour à la ligne après une ligne remplacée en entier."""
    text = "Salut Paul.\nje vous envoi ça\nPaul a écrit : merci"
    app = FakeApp(text)
    field = _field(app, monkeypatch, is_chromium=False)
    app.retouch = lambda now: now.replace("ce texte.\n", "ce texte.")
    line, name = _fault(text, "je vous envoi ça", "Voici ce texte."), _fault(text, "Paul.", "Léa.")
    assert field.replace(text, line)
    expected = "Salut Paul.\nVoici ce texte.\nPaul a écrit : merci"
    assert field.replace(expected, name)
    assert app.content == "Salut Léa.\nVoici ce texte.Paul a écrit : merci"
    expected = expected.replace("Paul.", "Léa.")
    field.put_cursor(expected, expected.index("\nPaul"))
    assert app.content[: app.selection[0]].endswith("ce texte.")


def test_a_refused_key_stroke_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça")
    app.locked = True
    field = _field(app, monkeypatch)
    assert not field.replace(app.content, _fault(app.content, "envoi", "envoie"))


@pytest.mark.parametrize("is_chromium", [True, False])
def test_the_cursor_goes_after_our_text(monkeypatch: pytest.MonkeyPatch, is_chromium: bool) -> None:
    app = FakeApp("Bonjour,\nmerci beaucoup.\n\nLe mail cité")
    field = _field(app, monkeypatch, is_chromium=is_chromium)
    position = app.content.index("\n\n")
    app.selection = (0, 0)
    field.put_cursor(app.content, position)
    assert app.selection == (position, position)


def test_the_place_of_the_cursor_is_known(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("Bonjour,\r\nmerci beaucoup.")
    field = _field(app, monkeypatch)
    app.selection = (app.content.index("merci"),) * 2
    assert field.cursor() == (field.text() or "").index("merci")
    monkeypatch.setattr(app, "GetSelection", lambda: SimpleNamespace(GetElement=_no_answer))
    assert field.cursor() == 0


def _no_answer(_index: int) -> object:
    raise ValueError("NULL COM pointer access")


def _boxes(field: WindowsTextField) -> tuple[ScreenBox, ...]:
    return tuple(mark.box for mark in field.marks())


def test_marks_stay_inside_the_visible_field(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça")
    field = _field(app, monkeypatch)
    field.locate(app.content, [_fault(app.content, "envoi", "envoie")])
    assert _boxes(field) == (ScreenBox(100, 50, 60, 20),)
    app.boxes = [370.0, 50.0, 60.0, 20.0]
    assert _boxes(field) == (ScreenBox(370, 50, 20, 20),)
    app.boxes = [100.0, 900.0, 60.0, 20.0]
    assert _boxes(field) == ()
    app.boxes = [100.0, 50.0, 1.0, 20.0]
    assert _boxes(field) == ()


def test_the_end_of_the_previous_line_is_not_underlined(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça")
    field = _field(app, monkeypatch, is_chromium=False)
    field.locate(app.content, [_fault(app.content, "envoi", "envoie")])
    app.boxes = [300.0, 30.0, 6.0, 20.0, 20.0, 50.0, 60.0, 20.0]
    assert _boxes(field) == (ScreenBox(20, 50, 60, 20),)


def test_an_app_that_stops_answering_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FakeApp("je vous envoi ça")
    field = _field(app, monkeypatch)

    def broken(_self: object) -> None:
        raise OSError

    monkeypatch.setattr(FakeApp, "DocumentRange", property(broken))
    assert field.text() is None
    assert not field.replace(app.content, _fault(app.content, "envoi", "envoie"))
    field.locate(app.content, [_fault(app.content, "envoi", "envoie")])
    assert _boxes(field) == ()


# ─── Choix du champ ───────────────────────────────────────────────────────────


def _reader(
    monkeypatch: pytest.MonkeyPatch, app: FakeApp, **properties: object
) -> WindowsTextFieldReader:
    values: dict[int, object] = {
        module._RUNTIME_ID: (1, 2),
        module._PROCESS_ID: 1,
        module._CONTROL_TYPE: module._EDIT,
        module._AUTOMATION_ID: "",
        module._CLASS_NAME: "",
        module._IS_PASSWORD: False,
        module._FRAMEWORK_ID: "Chrome",
        module._ARIA_ROLE: "textbox",
    }
    values.update({getattr(module, name): value for name, value in properties.items()})
    element = SimpleNamespace(
        GetCachedPropertyValue=values.__getitem__,
        CachedProcessId=1,
        GetCurrentPattern=lambda _pattern: SimpleNamespace(QueryInterface=lambda _api: app),
    )
    monkeypatch.setattr(
        module.ui_automation,
        "connect",
        lambda **_: (
            SimpleNamespace(CreateCacheRequest=lambda: SimpleNamespace(AddProperty=lambda _: None)),
            SimpleNamespace(IUIAutomationTextPattern=None),
        ),
    )
    reader = WindowsTextFieldReader()
    monkeypatch.setattr(reader, "_focused_element", lambda: element)
    return reader


def test_a_text_box_is_recognised_and_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = _reader(monkeypatch, FakeApp("Bonjour"))
    field = reader.focused()
    assert field is not None
    assert field.text() == "Bonjour"
    assert reader.focused() is field


@pytest.mark.parametrize(
    "properties",
    [
        {"_IS_PASSWORD": True},
        {"_ARIA_ROLE": "searchbox"},
        {"_CONTROL_TYPE": 50003},
        {"_CLASS_NAME": "OmniboxViewViews"},
        {"_AUTOMATION_ID": "urlbar-input"},
        {"_PROCESS_ID": os.getpid()},
    ],
)
def test_other_fields_are_never_read(
    monkeypatch: pytest.MonkeyPatch, properties: dict[str, object]
) -> None:
    assert _reader(monkeypatch, FakeApp("secret"), **properties).focused() is None


@pytest.mark.parametrize("answer", [True, None, 0, "mixte"])
def test_text_that_cannot_be_edited_is_ignored(
    monkeypatch: pytest.MonkeyPatch, answer: object
) -> None:
    app = FakeApp("Une page web")
    app.read_only = answer
    assert _reader(monkeypatch, app).focused() is None


@pytest.mark.parametrize("name", ["code.exe", "windowsterminal.exe", "keepass.exe"])
def test_code_terminals_and_password_managers_are_never_read(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(module, "_process_name", lambda _process_id: name)
    assert _reader(monkeypatch, FakeApp("secret")).focused() is None


# ─── Longs documents ──────────────────────────────────────────────────────────

_LINE = "Le modèle suppose que le capital augmente peu à peu.\n"
_WORD = {"_FRAMEWORK_ID": "Win32", "_CLASS_NAME": "_WwG", "_CONTROL_TYPE": module._DOCUMENT}
_FIREFOX = {"_FRAMEWORK_ID": "Gecko"}
_APPS = pytest.mark.parametrize(
    "properties", [_WORD, _FIREFOX, {}], ids=["word", "firefox", "chrome"]
)


def _report(monkeypatch: pytest.MonkeyPatch, properties: dict[str, object]) -> FakeApp:
    """Rapport de 90 000 caractères, une faute au milieu et une à la fin."""
    lines = [_LINE] * 1700
    lines[850] = "MILIEU je vous envoi mon rapport.\n"
    app = FakeApp("".join(lines) + "FIN je vous envoi mon rapport.")
    if properties is _WORD:
        app.most_read = 65_000
    app.ranges_follow = properties is not _FIREFOX
    monkeypatch.setattr(module, "type_text", app.type_text)
    return app


@_APPS
@pytest.mark.parametrize("place", ["MILIEU", "FIN"])
def test_a_long_report_is_corrected_where_the_cursor_is(
    monkeypatch: pytest.MonkeyPatch, properties: dict[str, object], place: str
) -> None:
    app = _report(monkeypatch, properties)
    app.selection = (app.content.index(place) + 3,) * 2
    field = _reader(monkeypatch, app, **properties).focused()
    assert field is not None
    text = field.text() or ""
    line = f"{place} je vous envoi mon rapport."
    assert text.count(line) == 1
    assert text[field.cursor() - 3 :].startswith(place)
    start = text.index(line) + line.index("envoi")
    before = app.content
    assert field.replace(text, Fault(start, "envoi", "envoie", "", ""))
    assert app.content == before.replace(line, line.replace("envoi", "envoie"))
    assert field.text() == text.replace(line, line.replace("envoi", "envoie"))


@_APPS
def test_typing_in_a_long_report_stays_in_the_same_field(
    monkeypatch: pytest.MonkeyPatch, properties: dict[str, object]
) -> None:
    """Sinon Iris croirait à chaque lettre découvrir un nouveau texte, et ne dirait rien."""
    app = _report(monkeypatch, properties)
    reader = _reader(monkeypatch, app, **properties)
    field = reader.focused()
    assert field is not None
    for typed in (" Merci", " de", " votre", " réponse."):
        app.type_text(typed, _WINDOW)
        assert reader.focused() is field
        assert (field.text() or "").endswith(typed)


@pytest.mark.parametrize(("here", "there"), [("FIN", "MILIEU"), ("MILIEU", "FIN")])
def test_going_to_another_page_opens_another_part(
    monkeypatch: pytest.MonkeyPatch, here: str, there: str
) -> None:
    app = _report(monkeypatch, _WORD)
    reader = _reader(monkeypatch, app, **_WORD)
    app.selection = (app.content.index(here),) * 2
    first = reader.focused()
    app.selection = (app.content.index(there),) * 2
    second = reader.focused()
    assert first is not None and second is not None
    assert second.key != first.key
    assert there in (second.text() or "")
    assert here not in (second.text() or "")


@pytest.mark.parametrize(("properties", "is_cut"), [(_WORD, True), (_FIREFOX, False)])
def test_a_text_that_becomes_long_is_then_read_by_parts(
    monkeypatch: pytest.MonkeyPatch, properties: dict[str, object], is_cut: bool
) -> None:
    app = FakeApp("Court.\n")
    reader = _reader(monkeypatch, app, **properties)
    before = reader.focused()
    assert before is not None and before.text() == app.content
    app.type_text(_LINE * 400, _WINDOW)
    # Le relevé en cours lit encore tout, le suivant ouvre une partie.
    assert before.text() == app.content
    after = reader.focused()
    assert after is not None
    assert (after.key != before.key) is is_cut
    assert (len(after.text() or "") < len(app.content)) is is_cut


# ─── Équations de Word ────────────────────────────────────────────────────────


def _with_equation(content: str, spoken: str, *around: tuple[int, str]) -> FakeApp:
    """Texte dont l'équation, lue à voix haute, est rangée dans chaque élément `around`."""
    app = FakeApp(content)
    at = content.index(spoken)
    app.children = [FakeChild(kind, [0, len(content)], name) for kind, name in around]
    app.children.append(FakeChild(module._CUSTOM, [at, at + len(spoken)]))
    return app


@pytest.mark.parametrize(
    "around",
    [
        [],
        [(module._CUSTOM, "UIA_AutomationId_Word_Page_3")],
        [(module._TABLE, "")],
        [(module._TABLE_CELL, "")],
    ],
    ids=["texte", "page", "tableau", "case"],
)
def test_an_equation_is_never_read_as_words(
    monkeypatch: pytest.MonkeyPatch, around: list[tuple[int, str]]
) -> None:
    content = "On pose k equals s over n puis on envoi le tout"
    app = _with_equation(content, "k equals s over n", *around)
    field = _field(app, monkeypatch, is_chromium=False, is_word=True)
    text = field.text()
    assert text is not None
    assert text.split() == ["On", "pose", "puis", "on", "envoi", "le", "tout"]
    # Même longueur : la faute qui suit est corrigée au bon endroit.
    assert text.index("envoi") == content.index("envoi")
    assert field.replace(text, _fault(text, "envoi", "envoie"))
    assert app.content == content.replace("envoi", "envoie")


def test_equations_are_not_looked_for_outside_word(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _with_equation("On pose k equals s", "k equals s")
    assert _field(app, monkeypatch, is_word=False).text() == app.content
