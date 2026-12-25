"""Essai dans le vrai PowerPoint : une présentation jamais enregistrée."""

from __future__ import annotations

import threading
import time
from typing import Any

import pythoncom
import win32com.client
import win32con
import win32gui

from modules.writing_coach import powerpoint_text_field
from modules.writing_coach.powerpoint_text_field import PowerPointField, PowerPointReader
from scripts.check_writing_coach.stage import (
    FAILED,
    OK,
    WRONG,
    play,
    press,
    report,
    windows,
)

_WINDOW_CLASS, _QUESTION_CLASS = "PPTFrameClass", "NUIDialog"
_TITLE, _LIST, _TABLE = "Dans un titre avec un emoji", "Dans une liste", "Dans un tableau"
_TILTED, _GROUPED, _NOTES = "Dans une zone penchée", "Dans un groupe", "Dans les notes"
# Valeurs fixes de PowerPoint (`PpSlideLayout`, `MsoTextOrientation`).
_TITLE_AND_TEXT, _HORIZONTAL = 2, 1
_SLIDE_PANE, _NOTES_PANE = 2, 3
_NOTES_TEXT = 2
_SLIDE_HEIGHT_PERCENT = 60
_CLOSE_QUESTIONS_EVERY_S = 0.4
_OPENING_S = 5.0
_SETTLE_S = 0.5


class _Reader:
    """Lecteur d'Iris, tourné vers le PowerPoint de l'essai."""

    def __init__(self, window: int) -> None:
        self._window, self._slides = window, PowerPointReader()

    def focused(self) -> PowerPointField | None:
        return self._slides.focused(self._window)

    def release(self) -> None:
        self._slides.release()


def _close_questions() -> None:
    """Referme les questions de Microsoft par leur croix, sans y répondre pour la personne.

    Tant que l'une d'elles est ouverte, PowerPoint ne répond plus aux autres programmes.
    """
    while True:
        for question in windows(_QUESTION_CLASS):
            win32gui.PostMessage(question, win32con.WM_CLOSE, 0, 0)
        time.sleep(_CLOSE_QUESTIONS_EVERY_S)


def _shapes(slide: Any) -> dict[str, Any]:
    """Remplit la diapositive : une zone de texte par endroit à essayer."""
    title, body = slide.Shapes(1), slide.Shapes(2)
    title.TextFrame.TextRange.Text = f"Bilan 🙂 {_TITLE} : {WRONG}"
    body.TextFrame.TextRange.Text = f"Premier point\r{_LIST} : {WRONG}"
    cell = slide.Shapes.AddTable(2, 2, 60, 300, 600, 80).Table.Cell(2, 2).Shape
    cell.TextFrame.TextRange.Text = f"{_TABLE} : {WRONG}"
    tilted = slide.Shapes.AddTextbox(_HORIZONTAL, 640, 60, 240, 60)
    tilted.TextFrame.TextRange.Text = f"{_TILTED} : {WRONG}"
    tilted.Rotation = 20
    grouped = slide.Shapes.AddTextbox(_HORIZONTAL, 60, 420, 500, 40)
    grouped.TextFrame.TextRange.Text = f"{_GROUPED} : {WRONG}"
    other = slide.Shapes.AddTextbox(_HORIZONTAL, 600, 420, 100, 40)
    slide.Shapes.Range([grouped.Name, other.Name]).Group()
    return {_TITLE: title, _LIST: body, _TABLE: cell, _TILTED: tilted, _GROUPED: grouped}


def _play_all(presentation: Any, window: int) -> None:
    slide = presentation.Slides.Add(1, _TITLE_AND_TEXT)
    reader = _Reader(window)
    for place, shape in _shapes(slide).items():
        text = shape.TextFrame.TextRange
        text.Characters(text.Length + 1, 0).Select()
        time.sleep(_SETTLE_S)
        # Un texte penché est corrigé, mais PowerPoint ne donne pas la place de ses mots.
        play(place, reader, _reading(shape), has_lines=place != _TILTED)
    _play_notes(presentation.Windows(1), slide, reader)
    slide.Shapes(1).Select()
    time.sleep(_SETTLE_S)
    report("Forme choisie sans curseur", FAILED if reader.focused() else OK, "rien à relire")
    reader.release()


def _play_notes(view: Any, slide: Any, reader: _Reader) -> None:
    notes = slide.NotesPage.Shapes.Placeholders(_NOTES_TEXT)
    notes.TextFrame.TextRange.Text = f"{_NOTES} : {WRONG}"
    view.SplitVertical = _SLIDE_HEIGHT_PERCENT
    # Le curseur se met au début des notes. PowerPoint refuse qu'un programme l'y déplace.
    view.Panes(_NOTES_PANE).Activate()
    time.sleep(_SETTLE_S)
    press(powerpoint_text_field._focused_pane(windows(_WINDOW_CLASS)[0]), win32con.VK_END)
    time.sleep(_SETTLE_S)
    play(_NOTES, reader, _reading(notes), has_lines=False)
    view.Panes(_SLIDE_PANE).Activate()


def _reading(shape: Any) -> Any:
    return lambda: str(shape.TextFrame.TextRange.Text)


def main() -> None:
    """Ouvre PowerPoint, joue chaque cas, puis le referme normalement."""
    threading.Thread(target=_close_questions, daemon=True).start()
    powerpoint = win32com.client.DispatchEx("PowerPoint.Application")
    presentation = powerpoint.Presentations.Add(True)
    try:
        time.sleep(_OPENING_S)
        _play_all(presentation, windows(_WINDOW_CLASS)[0])
    finally:
        presentation.Saved = True
        # Tenir un de ses objets l'empêcherait de se fermer.
        del presentation, powerpoint
        for window in windows(_WINDOW_CLASS):
            win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
        pythoncom.CoUninitialize()
