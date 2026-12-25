"""Tests des zones de texte de PowerPoint, avec une présentation simulée.

Aucune vraie fenêtre n'est lue et aucune touche n'est tapée.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

if sys.platform != "win32":
    pytest.skip("Le modèle objet de PowerPoint n'existe que sous Windows.", allow_module_level=True)

import pythoncom

from modules.writing_coach import powerpoint_text_field as module
from modules.writing_coach.faults import Fault, Severity
from modules.writing_coach.powerpoint_text_field import PowerPointField, PowerPointReader
from shared.screen_area import ScreenBox

_WINDOW, _PANE = 42, 7
# Dans ces tests, un point de la diapositive fait un pixel, et une lettre dix pixels de large.
_LETTER, _LINE_HEIGHT = 10, 20
_SLIDE_VIEW, _NOTES = 1, 3


def _wide(text: str) -> bytes:
    """Un emoji y compte pour deux caractères, comme dans PowerPoint."""
    return text.encode("utf-16-le")


class FakeOffice:
    """Comme `OfficeObject` : propriétés en attributs, méthodes par `call`."""

    def call(self, name: str, *arguments: object) -> Any:
        return getattr(self, name)(*arguments)


class FakeText(FakeOffice):
    """`TextRange` : un morceau du texte d'une zone, compté à partir de 1."""

    def __init__(self, shape: FakeShape, start: int, length: int) -> None:
        self.shape, self.Start, self.Length = shape, start, length

    @property
    def Text(self) -> str:  # noqa: N802
        first = 2 * (self.Start - 1)
        return _wide(self.shape.content)[first : first + 2 * self.Length].decode("utf-16-le")

    @property
    def Parent(self) -> Any:  # noqa: N802
        # PowerPoint ne dit pas dans quelle case de tableau se trouve un texte, ni s'il est
        # dans les notes.
        is_unknown = self.shape.in_table or self.shape is self.shape.ppt.notes
        return None if is_unknown else SimpleNamespace(Parent=self.shape)

    def put(self, name: str, value: str) -> None:
        assert name == "Text"
        self.shape.ppt.write(self.Start, self.Length, value)

    def Characters(self, start: int, length: int) -> FakeText:  # noqa: N802
        return FakeText(self.shape, start, length)

    def Select(self) -> None:  # noqa: N802
        ppt = self.shape.ppt
        if self.shape is ppt.notes:
            raise pythoncom.com_error(-2147467259, "Select", None, None)
        ppt.active, ppt.chosen = self.shape, (self.Start, self.Length)

    @property
    def BoundLeft(self) -> float:  # noqa: N802
        self.shape.ppt.measures += 1
        return self.shape.text_left + _LETTER * (self.Start - 1)

    @property
    def BoundTop(self) -> float:  # noqa: N802
        return self.shape.text_top

    @property
    def BoundWidth(self) -> float:  # noqa: N802
        return _LETTER * self.Length

    BoundHeight = _LINE_HEIGHT


class FakeShape:
    """Une zone de texte, ou l'intérieur d'une case de tableau."""

    HasTable = False

    def __init__(
        self, ppt: FakePowerPoint, content: str, place: tuple[int, int] = (100, 50)
    ) -> None:
        self.ppt, self.content = ppt, content
        self.Left, self.Top = place
        self.text_left, self.text_top = place
        self.Width, self.Height, self.Id = 600, 100, len(ppt.shapes) + 2
        self.in_table = False
        self.angle = 0.0
        ppt.shapes.append(self)

    @property
    def TextFrame(self) -> Any:  # noqa: N802
        return SimpleNamespace(TextRange=FakeText(self, 1, len(_wide(self.content)) // 2))

    @property
    def Rotation(self) -> float:  # noqa: N802
        if self.in_table:
            raise pythoncom.com_error(-2147024809, "Rotation", None, None)
        return self.angle


class FakeTable(FakeOffice):
    """Un tableau. Le texte de ses cases est placé par rapport à son coin."""

    HasTable = True
    Id = 99
    Left, Top = 200, 150

    def __init__(self, ppt: FakePowerPoint, rows: int, columns: int) -> None:
        self.ppt, self.asked = ppt, 0
        self.Table = self
        self.Rows, self.Columns = SimpleNamespace(Count=rows), SimpleNamespace(Count=columns)
        self.cells = {}
        for row in range(1, rows + 1):
            for column in range(1, columns + 1):
                left, top = 120 * (column - 1), 30 * (row - 1)
                shape = FakeShape(ppt, "", (self.Left + left, self.Top + top))
                shape.in_table, shape.Width, shape.Height = True, 120, 30
                shape.text_left, shape.text_top = left, top
                self.cells[row, column] = shape
        ppt.table = self

    def Cell(self, row: int, column: int) -> Any:  # noqa: N802
        self.asked += 1
        shape = self.cells[row, column]
        return SimpleNamespace(Shape=shape, Selected=self.ppt.active is shape)


class FakePowerPoint(FakeOffice):
    """`DocumentWindow` : la fenêtre, sa sélection et sa page de notes."""

    def __init__(self) -> None:
        self.shapes: list[FakeShape] = []
        self.table: FakeTable | None = None
        self.active: FakeShape | None = None
        self.chosen = (1, 0)
        self.scroll = 0
        self.measures = 0
        self.locked = False
        self.busy = False
        self.written: list[str] = []
        self.undo_entries = 0
        self.pane_kind = _SLIDE_VIEW
        self.notes = FakeShape(self, "")
        placeholders = SimpleNamespace(call=lambda _name, index: {2: self.notes}[index])
        page = SimpleNamespace(Shapes=SimpleNamespace(Placeholders=placeholders))
        self.View = SimpleNamespace(Slide=SimpleNamespace(SlideID=256, NotesPage=page))
        self.Application = SimpleNamespace(call=self._application)

    def open(self, _pane: int, _kind: str) -> FakePowerPoint:
        if self.busy:
            raise pythoncom.com_error(-2147418111, "Call was rejected by callee.", None, None)
        return self

    def _application(self, name: str) -> None:
        assert name == "StartNewUndoEntry"
        self.undo_entries += 1

    @property
    def ActivePane(self) -> Any:  # noqa: N802
        return SimpleNamespace(ViewType=self.pane_kind)

    @property
    def Selection(self) -> Any:  # noqa: N802
        if self.active is None:
            return SimpleNamespace(Type=2)
        text = FakeText(self.active, *self.chosen)
        shapes = SimpleNamespace(call=lambda _name, _index: self.table)
        return SimpleNamespace(Type=3, TextRange=text, ShapeRange=shapes)

    def PointsToScreenPixelsX(self, points: float) -> int:  # noqa: N802
        return round(points)

    def PointsToScreenPixelsY(self, points: float) -> int:  # noqa: N802
        return round(points) - self.scroll

    def click(self, shape: FakeShape, position: int = 0) -> None:
        self.active, self.chosen = shape, (position + 1, 0)

    def write(self, start: int, length: int, new: str) -> None:
        """Change des caractères. Le curseur suit tout seul, comme dans PowerPoint."""
        assert self.active is not None
        if self.locked:
            raise pythoncom.com_error(-2147467259, "Presentation cannot be modified.", None, None)
        old = _wide(self.active.content)
        first, end = 2 * (start - 1), 2 * (start - 1 + length)
        self.active.content = (old[:first] + _wide(new) + old[end:]).decode("utf-16-le")
        if self.chosen[0] >= start + length:
            self.chosen = (self.chosen[0] + len(_wide(new)) // 2 - length, 0)
        self.written.append(new)


@pytest.fixture
def ppt(monkeypatch: pytest.MonkeyPatch) -> FakePowerPoint:
    made = FakePowerPoint()
    monkeypatch.setattr(module, "_focused_pane", lambda _window: _PANE)
    monkeypatch.setattr(module, "office_object_of", made.open)
    monkeypatch.setattr(module.win32gui, "GetWindowRect", lambda _pane: (0, 0, 900, 500))
    return made


def _open(reader: PowerPointReader) -> PowerPointField:
    field = reader.focused(_WINDOW)
    assert field is not None
    return field


def _fault(text: str, wrong: str, fix: str) -> Fault:
    return Fault(text.index(wrong), wrong, fix, "", "")


def _boxes(field: PowerPointField) -> list[ScreenBox]:
    return [mark.box for mark in field.marks()]


def test_a_title_with_an_emoji_is_corrected_after_it(ppt: FakePowerPoint) -> None:
    title = FakeShape(ppt, "Bravo 🙂 les résultat sont bon")
    ppt.click(title, 5)
    field = _open(PowerPointReader())
    text = field.text()
    assert text == title.content
    assert field.cursor() == 5
    assert field.replace(text, _fault(text, "résultat", "résultats"))
    assert title.content == "Bravo 🙂 les résultats sont bon"
    field.put_cursor(title.content, len("Bravo 🙂 les"))
    assert ppt.chosen == (len("Bravo 🙂 les") + 2, 0)
    assert field.cursor() == len("Bravo 🙂 les")


def test_a_curled_apostrophe_is_not_a_difference(ppt: FakePowerPoint) -> None:
    body = FakeShape(ppt, "s’il y a des erreur")
    ppt.click(body, len(body.content))
    field = _open(PowerPointReader())
    text = "s'il y a des erreur"
    assert field.replace(text, _fault(text, "erreur", "erreurs"))
    assert body.content == "s’il y a des erreurs"
    field.put_cursor("s'il y a des erreurs", 4)
    assert field.cursor() == 4


def test_each_correction_can_be_undone_alone(ppt: FakePowerPoint) -> None:
    title = FakeShape(ppt, "des erreur ici")
    ppt.click(title)
    field = _open(PowerPointReader())
    assert field.replace(title.content, _fault(title.content, "ici", "là"))
    assert field.replace(title.content, _fault(title.content, "erreur", "erreurs"))
    assert ppt.undo_entries == 2


def test_every_paragraph_and_forced_line_is_read(ppt: FakePowerPoint) -> None:
    body = FakeShape(ppt, "Les ventes\ra monté\x0bde 3 %")
    ppt.click(body)
    field = _open(PowerPointReader())
    assert field.text() == "Les ventes\na monté\nde 3 %"
    assert field.replace(field.text() or "", _fault(field.text() or "", "a monté", "ont monté"))
    assert body.content == "Les ventes\ront monté\x0bde 3 %"


def test_each_word_is_underlined_where_it_is(ppt: FakePowerPoint) -> None:
    body = FakeShape(ppt, "Il a des erreur")
    ppt.click(body)
    field = _open(PowerPointReader())
    field.locate(body.content, [_fault(body.content, "des erreur", "des erreurs")])
    assert _boxes(field) == [ScreenBox(150, 50, 30, 20), ScreenBox(190, 50, 60, 20)]
    assert {mark.severity for mark in field.marks()} == {Severity.SERIOUS}
    assert field.area() == ScreenBox(100, 50, 600, 100)


def test_the_lines_follow_the_slide_without_measuring_for_nothing(ppt: FakePowerPoint) -> None:
    body = FakeShape(ppt, "un deux trois quatre")
    ppt.click(body)
    reader = PowerPointReader()
    field = _open(reader)
    field.locate(body.content, [_fault(body.content, "un deux trois quatre", "")])
    first = _boxes(field)
    ppt.measures = 0
    assert _boxes(_open(reader)) == first
    assert ppt.measures == 1
    ppt.scroll = 30
    assert [box.top for box in _boxes(_open(reader))] == [20] * 4
    ppt.scroll = 1000
    assert _open(reader).area() is None
    assert _boxes(_open(reader)) == []


def test_the_right_cell_of_a_table_is_corrected_and_underlined(ppt: FakePowerPoint) -> None:
    table = FakeTable(ppt, 3, 3)
    table.cells[1, 1].content = table.cells[2, 3].content = "des erreur"
    ppt.click(table.cells[2, 3], 2)
    reader = PowerPointReader()
    field = _open(reader)
    text = field.text() or ""
    field.locate(text, [_fault(text, "erreur", "erreurs")])
    assert _boxes(field) == [ScreenBox(200 + 240 + 40, 150 + 30, 60, 20)]
    assert field.replace(text, _fault(text, "erreur", "erreurs"))
    assert (table.cells[1, 1].content, table.cells[2, 3].content) == ("des erreur", "des erreurs")
    # Toutes les cases ne sont pas demandées à chaque fois : un tableau peut en avoir cent.
    table.asked = 0
    assert _open(reader) is field
    assert table.asked <= 2
    ppt.click(table.cells[1, 1])
    assert _open(reader).key != field.key


def test_a_removed_row_is_not_an_error(ppt: FakePowerPoint) -> None:
    table = FakeTable(ppt, 3, 1)
    ppt.click(table.cells[3, 1])
    reader = PowerPointReader()
    _open(reader)
    table.Rows.Count = 2
    ppt.click(table.cells[1, 1])
    assert _open(reader).place.cell == (1, 1)


def test_a_tilted_text_is_corrected_but_not_underlined(ppt: FakePowerPoint) -> None:
    tilted = FakeShape(ppt, "des erreur")
    tilted.angle = 30.0
    ppt.click(tilted)
    field = _open(PowerPointReader())
    fault = _fault(tilted.content, "erreur", "erreurs")
    field.locate(tilted.content, [fault])
    assert _boxes(field) == []
    assert field.replace(tilted.content, fault)
    assert tilted.content == "des erreurs"


def test_notes_are_corrected_without_lines(ppt: FakePowerPoint) -> None:
    """Des notes, PowerPoint ne dit ni la zone de texte, ni la place des mots à l'écran."""
    notes = ppt.notes
    notes.content = "des erreur ici"
    ppt.pane_kind = _NOTES
    ppt.click(notes, len(notes.content))
    field = _open(PowerPointReader())
    fault = _fault(notes.content, "erreur", "erreurs")
    field.locate(notes.content, [fault])
    assert _boxes(field) == []
    assert field.area() == ScreenBox(0, 0, 900, 500)
    assert field.replace(notes.content, fault)
    assert notes.content == "des erreurs ici"
    # Il refuse aussi qu'on y place le curseur, mais le garde au bon endroit.
    field.put_cursor(notes.content, 0)
    assert field.cursor() == len("des erreurs ici")


def test_a_field_is_kept_until_the_person_goes_elsewhere(ppt: FakePowerPoint) -> None:
    title, body = FakeShape(ppt, "Titre"), FakeShape(ppt, "Texte")
    ppt.click(title)
    reader = PowerPointReader()
    first = _open(reader)
    ppt.write(1, 0, "Mon ")
    assert _open(reader) is first
    assert first.text() == "Mon Titre"
    ppt.click(body)
    second = _open(reader)
    assert second.key != first.key
    # L'ancien champ ne retient plus PowerPoint, et ne lit surtout pas le nouveau.
    assert first.focus is None
    assert first.text() is None


def _closed_window(_window: int) -> int:
    raise module.win32gui.error(1400, "GetClassName", "Invalid window handle.")


def test_a_closed_window_has_no_pane() -> None:
    assert module._focused_pane(_WINDOW) == 0


@pytest.mark.parametrize("why", ["forme choisie", "ruban", "occupé", "fermé"])
def test_powerpoint_is_let_go_as_soon_as_nobody_writes(
    ppt: FakePowerPoint, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """Tenir un objet de PowerPoint l'empêcherait de se fermer."""
    title = FakeShape(ppt, "Titre")
    ppt.click(title)
    reader = PowerPointReader()
    field = _open(reader)
    if why == "forme choisie":
        ppt.active = None
    elif why == "ruban":
        monkeypatch.setattr(module, "_focused_pane", lambda _window: 0)
    elif why == "fermé":
        monkeypatch.setattr(module, "_focused_pane", _closed_window)
    else:
        ppt.busy = True
    assert reader.focused(_WINDOW) is None
    assert field.focus is None
    assert (field.text(), field.cursor(), field.area(), field.marks()) == (None, 0, None, ())
    assert not field.replace("Titre", _fault("Titre", "Titre", "Titres"))
    assert ppt.written == []


def test_nothing_is_written_when_the_text_changed(ppt: FakePowerPoint) -> None:
    title = FakeShape(ppt, "des erreur ici")
    ppt.click(title)
    field = _open(PowerPointReader())
    assert not field.replace("des erreur", _fault("des erreur", "erreur", "erreurs"))
    assert not field.replace(title.content, Fault(5, "erreur", "erreurs", "", ""))
    assert ppt.written == []


def test_a_presentation_that_cannot_be_changed_is_reported(ppt: FakePowerPoint) -> None:
    title = FakeShape(ppt, "des erreur")
    ppt.click(title)
    ppt.locked = True
    field = _open(PowerPointReader())
    assert not field.replace(title.content, _fault(title.content, "erreur", "erreurs"))
    assert title.content == "des erreur"


def test_a_powerpoint_that_stops_answering_is_not_an_error(
    ppt: FakePowerPoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = FakeShape(ppt, "des erreur")
    ppt.click(title)
    field = _open(PowerPointReader())
    fault = _fault(title.content, "erreur", "erreurs")
    field.locate(title.content, [fault])

    def closed(_self: object) -> None:
        raise pythoncom.com_error(-2147023174, "The RPC server is unavailable.", None, None)

    monkeypatch.setattr(FakeShape, "TextFrame", property(closed))
    assert field.text() is None
    assert field.marks() == ()
    assert not field.replace(title.content, fault)
    field.put_cursor(title.content, 2)
