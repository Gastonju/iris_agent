"""Essai dans le vrai Word : un rapport d'une centaine de pages, jamais affiché ni enregistré."""

from __future__ import annotations

import re
import time
from typing import Any

import win32com.client
import win32gui

from modules.writing_coach import windows_text_field
from modules.writing_coach.windows_text_field import WindowsTextFieldReader
from scripts.check_writing_coach.stage import (
    FAILED,
    FILLER,
    OK,
    WRONG,
    children,
    play,
    replace_for_the_test,
    report,
    type_into,
)

# Word ne rend jamais plus de 65 000 caractères : le rapport en a deux fois plus.
_LINES_PER_HALF = 900
_EQUATION = "k=s/n"
_AFTER_EQUATION = "Après une équation"
_TABLE = "Dans un tableau"
_REVIEWED = "Avec le suivi des modifications"
_PLACES = ("Au début", "Au milieu", _AFTER_EQUATION, _TABLE, _REVIEWED, "À la fin")
_END, _NO_ALERTS = 0, 0
_TEXT_PATTERN, _PARAGRAPH = 10014, 4
_SETTLE_S = 0.3


class _Reader(WindowsTextFieldReader):
    """Lecteur d'Iris, tourné vers le Word de l'essai plutôt que vers la fenêtre active."""

    def __init__(self, page: int) -> None:
        super().__init__()
        self._page = page

    def _focused_element(self) -> Any:
        return self._automation.ElementFromHandle(self._page).BuildUpdatedCache(self._request)

    def scroll_to_cursor(self) -> None:
        """Un Word non affiché ne suit pas son curseur, et n'aurait rien à souligner."""
        raw = self._focused_element().GetCurrentPattern(_TEXT_PATTERN)
        pattern = raw.QueryInterface(self._api.IUIAutomationTextPattern)
        paragraph = pattern.GetSelection().GetElement(0)
        paragraph.ExpandToEnclosingUnit(_PARAGRAPH)
        paragraph.ScrollIntoView(True)


def _write_report(document: Any) -> None:
    filler = [FILLER] * _LINES_PER_HALF
    lines = [
        f"Au début : {WRONG}",
        *filler,
        f"Au milieu : {WRONG}",
        f"On pose {_EQUATION} avec s fixe. {_AFTER_EQUATION} : {WRONG}",
        *filler,
        "",
        f"{_REVIEWED} : {WRONG}",
        f"À la fin : {WRONG}",
    ]
    document.Content.Text = "\r".join(lines)
    equation = _found(document, _EQUATION)
    document.OMaths.Add(equation)
    document.OMaths(1).BuildUp()
    table = document.Tables.Add(document.Paragraphs(len(lines) - 2).Range, 2, 2)
    table.Cell(2, 2).Range.Text = f"{_TABLE} : {WRONG}"


def _found(document: Any, words: str) -> Any:
    place = document.Content
    place.Find.Execute(words)
    return place


def _play_all(document: Any, window: int) -> None:
    page = children(window, "_WwG")[0]
    replace_for_the_test(win32gui, "GetForegroundWindow", lambda: window)
    replace_for_the_test(windows_text_field, "type_text", type_into(page))
    reader = _Reader(page)
    for place in _PLACES:
        document.TrackRevisions = place == _REVIEWED
        cursor = _found(document, f"{place} : {WRONG}")
        cursor.Collapse(_END)
        cursor.Select()
        time.sleep(_SETTLE_S)
        reader.scroll_to_cursor()
        time.sleep(_SETTLE_S)
        if place == _AFTER_EQUATION:
            _check_equation(reader)

        def written() -> str:
            # Seulement s'il y en a : Word remonte sinon au début du rapport.
            if document.Revisions.Count:
                document.AcceptAllRevisions()
            return str(document.Content.Text)

        play(place, reader, written)
    document.TrackRevisions = False


def _check_equation(reader: WindowsTextFieldReader) -> None:
    field = reader.focused()
    text = "" if field is None else field.text() or ""
    is_hidden = re.search(r"On pose\s+avec s fixe", text) is not None
    report("Équation jamais lue comme des mots", OK if is_hidden else FAILED)


def main() -> None:
    """Ouvre Word, joue chaque cas, puis le referme normalement."""
    word = win32com.client.DispatchEx("Word.Application")
    try:
        word.DisplayAlerts = _NO_ALERTS
        document = word.Documents.Add()
        _write_report(document)
        _play_all(document, word.ActiveWindow.Hwnd)
        document.Saved = True
        document.Close(False)
    finally:
        word.Quit(False)
