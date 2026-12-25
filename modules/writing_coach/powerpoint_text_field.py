"""Zone de texte d'une diapositive PowerPoint.

PowerPoint ne montre pas ses diapositives aux lecteurs d'écran. Son texte se lit par son
« modèle objet », l'accès qu'Office ouvre aux autres programmes, sans rien installer.

Tant que l'on tient un de ses objets, PowerPoint reste ouvert, invisible, après que
l'utilisateur l'a fermé. Ils sont donc lâchés dès que sa fenêtre n'est plus devant.
"""

from __future__ import annotations

import ctypes
import logging
import re
import sys
from collections.abc import Hashable, Sequence
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

import comtypes
import pythoncom
import win32gui
import win32process

from modules.writing_coach.app_text import same, unified
from modules.writing_coach.faults import Fault, Severity, corrected
from modules.writing_coach.office_object import OfficeObject, office_object_of
from modules.writing_coach.text_field import Mark
from shared.screen_area import ScreenBox

logger = logging.getLogger(__name__)

_WINDOW_CLASS = "PPTFrameClass"
# Le volet qui montre la diapositive : son nom change selon la version.
_SLIDE_CLASSES = frozenset({"mdiClass", "paneClassDC"})
# Valeurs fixes de PowerPoint (`PpSelectionType`, `PpViewType`).
_TEXT_IS_SELECTED = 3
_NOTES_PANE = 3
# Sur la page de notes d'une diapositive : son image, puis le texte.
_NOTES_TEXT = 2

_WORD = re.compile(r"\S+")

# `AttributeError` : PowerPoint répond parfois « aucun objet » (`None`).
# `win32gui.error` : sa fenêtre vient d'être fermée.
_APP_ERRORS = (
    pythoncom.com_error,
    comtypes.COMError,
    win32gui.error,
    OSError,
    AttributeError,
)


class _ThreadFocus(ctypes.Structure):
    """`GUITHREADINFO` : ce qui a le clavier dans une fenêtre."""

    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


@dataclass(frozen=True)
class _Place:
    """Où est le curseur : de quoi reconnaître la zone de texte d'un relevé à l'autre."""

    slide: int
    pane: int
    shape: int
    # Case d'un tableau : ligne et colonne, à partir de 1.
    cell: tuple[int, int] | None = None


@dataclass(frozen=True)
class _Focus:
    """Objets de PowerPoint autour du curseur."""

    view: OfficeObject
    shape: OfficeObject
    place: _Place
    # Décalage des positions : dans un tableau, PowerPoint les compte depuis son coin.
    origin: tuple[float, float] = (0.0, 0.0)

    @property
    def text(self) -> Any:
        """Tout le texte de la zone."""
        return self.shape.TextFrame.TextRange

    @property
    def selected(self) -> Any:
        """Texte sélectionné en ce moment, ou place du curseur."""
        return self.view.Selection.TextRange

    def on_screen(self, left: float, top: float, width: float, height: float) -> ScreenBox:
        """Convertit des points de la diapositive en pixels de l'écran."""
        x = [self.view.call("PointsToScreenPixelsX", at) for at in (left, left + width)]
        y = [self.view.call("PointsToScreenPixelsY", at) for at in (top, top + height)]
        return _box(x[0], y[0], x[1], y[1])

    def box_of(self, words: Any) -> ScreenBox:
        """Place à l'écran d'un morceau du texte."""
        left, top = words.BoundLeft + self.origin[0], words.BoundTop + self.origin[1]
        return self.on_screen(left, top, words.BoundWidth, words.BoundHeight)


def is_powerpoint(window: int) -> bool:
    """Fenêtre d'édition de PowerPoint (pas le diaporama)."""
    try:
        return bool(win32gui.GetClassName(window) == _WINDOW_CLASS)
    except win32gui.error:
        return False


class PowerPointReader:
    """Trouve la zone de texte où l'on écrit, sur une diapositive ou dans les notes."""

    def __init__(self) -> None:
        """Prépare le lecteur, à n'utiliser que depuis un seul fil."""
        self._field: PowerPointField | None = None

    def focused(self, window: int) -> PowerPointField | None:
        """Zone de texte active de `window`, `None` si le curseur n'est pas dans un texte."""
        known = None if self._field is None else self._field.place
        pane, focus = 0, None
        try:
            pane = _focused_pane(window)
            focus = _focus_in(pane, known) if pane else None
        except _APP_ERRORS:
            logger.debug("PowerPoint ne répond pas.")
        if focus is None:
            self.release()
            return None
        if self._field is None or self._field.key != (window, focus.place):
            self.release()
            self._field = PowerPointField(window, pane, focus.place)
        self._field.focus = focus
        return self._field

    def release(self) -> None:
        """Lâche PowerPoint, qui peut alors se fermer."""
        if self._field is not None:
            self._field.focus = None
        self._field = None


class PowerPointField:
    """Une zone de texte, ou une case de tableau."""

    def __init__(self, window: int, pane: int, place: _Place) -> None:
        """Relie la zone de texte où se trouve le curseur.

        Args:
            window: Fenêtre de PowerPoint.
            pane: Volet qui montre la diapositive.
            place: Zone de texte.
        """
        self._window = window
        self._pane = pane
        self.place = place
        # Renouvelé à chaque relevé, `None` quand le curseur est ailleurs.
        self.focus: _Focus | None = None
        self._faults: list[tuple[list[tuple[int, int]], Severity]] = []
        self._drawn: tuple[object, tuple[Mark, ...]] | None = None

    @property
    def key(self) -> Hashable:
        """Fenêtre et zone de texte."""
        return self._window, self.place

    def text(self) -> str | None:
        """Texte de la zone, `None` si le curseur n'y est plus."""
        if self.focus is None:
            return None
        try:
            return unified(self.focus.text.Text)
        except _APP_ERRORS:
            return None

    def cursor(self) -> int:
        """Position du curseur dans `text`, 0 si elle est inconnue."""
        text = self.text()
        if self.focus is None or text is None:
            return 0
        try:
            return _characters(text, self.focus.selected.Start - 1)
        except _APP_ERRORS:
            return 0

    def area(self) -> ScreenBox | None:
        """Partie visible de la zone, `None` si elle a disparu."""
        if self.focus is None:
            return None
        try:
            pane = _box(*win32gui.GetWindowRect(self._pane))
            if self.place.pane == _NOTES_PANE:
                return pane
            shape = self.focus.shape
            box = self.focus.on_screen(shape.Left, shape.Top, shape.Width, shape.Height)
        except _APP_ERRORS:
            return None
        visible = box.clipped_to(pane)
        return visible if visible.width and visible.height else None

    def locate(self, text: str, faults: Sequence[Fault]) -> None:
        """Retient la place de chaque mot des fautes, comptée comme PowerPoint la compte."""
        self._drawn = None
        self._faults = [
            (
                [
                    _units(text, fault.start + word.start(), fault.start + word.end())
                    for word in _WORD.finditer(fault.wrong)
                ],
                fault.severity,
            )
            for fault in faults
        ]

    def marks(self) -> tuple[Mark, ...]:
        """Place actuelle à l'écran des mots à souligner."""
        area, focus = self.area(), self.focus
        # PowerPoint ne sait pas dire où est le texte des notes.
        if area is None or focus is None or self.place.pane == _NOTES_PANE or not self._faults:
            return ()
        try:
            # Demander la place de chaque mot est lent : seulement si quelque chose a bougé.
            whole = focus.box_of(focus.text)
            if self._drawn is None or self._drawn[0] != (whole, area):
                self._drawn = (whole, area), self._marks_in(area, focus)
        except _APP_ERRORS:
            return ()
        return self._drawn[1]

    def _marks_in(self, area: ScreenBox, focus: _Focus) -> tuple[Mark, ...]:
        # Les positions sont celles d'un texte droit. Un tableau l'est toujours, et
        # demander son angle à une case est une erreur.
        if self.place.cell is None and focus.shape.Rotation:
            return ()
        text = focus.text
        boxes = (
            (focus.box_of(text.call("Characters", *word)).clipped_to(area), severity)
            for words, severity in self._faults
            for word in words
        )
        return tuple(Mark(box, severity) for box, severity in boxes if box.width and box.height)

    def replace(self, text: str, fault: Fault) -> bool:
        """Vérifie que la faute est toujours à sa place, puis l'échange contre sa correction.

        Rien n'est sélectionné ni tapé : PowerPoint change le mot, garde sa mise en forme,
        et Ctrl+Z l'annule.
        """
        if self.focus is None or not same(self.text(), text):
            return False
        try:
            words = self.focus.text.call("Characters", *_units(text, fault.start, fault.end))
            if not same(unified(words.Text), fault.wrong):
                return False
            self.focus.view.Application.call("StartNewUndoEntry")
            words.put("Text", fault.fix)
        except _APP_ERRORS:
            return False
        logger.info("Correction écrite dans PowerPoint.")
        return same(self.text(), corrected(text, (fault,)))

    def put_cursor(self, text: str, position: int) -> None:
        """Place le curseur après le caractère `position` de `text`."""
        if self.focus is None or not same(self.text(), text):
            return
        try:
            start, _length = _units(text, position, position)
            self.focus.text.call("Characters", start, 0).call("Select")
        except _APP_ERRORS:
            # Toujours le cas dans les notes, où PowerPoint déplace lui-même le curseur.
            logger.info("Curseur laissé où PowerPoint l'a mis.")


def _focused_pane(window: int) -> int:
    """Volet de la diapositive s'il a le clavier, 0 sinon (ruban, recherche, PowerPoint figé)."""
    # Garde nécessaire à `mypy --strict` (voir `shared/animation_preference.py`).
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    if user32.IsHungAppWindow(wintypes.HWND(window)):
        return 0
    info = _ThreadFocus(cbSize=ctypes.sizeof(_ThreadFocus))
    thread_id = win32process.GetWindowThreadProcessId(window)[0]
    # Fenêtre fermée : fil numéro 0, que Windows prendrait pour celui de la fenêtre active.
    if not thread_id or not user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
        return 0
    if not info.hwndFocus:
        return 0
    focused: int = info.hwndFocus
    return focused if win32gui.GetClassName(focused) in _SLIDE_CLASSES else 0


def _focus_in(pane: int, known: _Place | None) -> _Focus | None:
    """Zone de texte où se trouve le curseur, `None` s'il n'est pas dans un texte."""
    view = office_object_of(pane, "DocumentWindow")
    selection = view.Selection
    if selection.Type != _TEXT_IS_SELECTED:
        return None
    frame = selection.TextRange.Parent
    slide, active_pane = view.View.Slide.SlideID, view.ActivePane.ViewType
    if frame is not None:
        shape = frame.Parent
        return _Focus(view, shape, _Place(slide, active_pane, shape.Id))
    if active_pane == _NOTES_PANE:
        shape = view.View.Slide.NotesPage.Shapes.Placeholders.call("Item", _NOTES_TEXT)
        return _Focus(view, shape, _Place(slide, active_pane, shape.Id))
    # Dans un tableau, PowerPoint ne dit pas la case : c'est celle qui est sélectionnée.
    table_shape = selection.ShapeRange.call("Item", 1)
    if not table_shape.HasTable:
        return None
    cell = _selected_cell(table_shape.Table, None if known is None else known.cell)
    if cell is None:
        return None
    place = _Place(slide, active_pane, table_shape.Id, cell)
    origin = table_shape.Left, table_shape.Top
    return _Focus(view, table_shape.Table.call("Cell", *cell).Shape, place, origin)


def _selected_cell(table: Any, known: tuple[int, int] | None) -> tuple[int, int] | None:
    rows, columns = table.Rows.Count, table.Columns.Count
    # Le plus souvent, le curseur est resté dans la même case : inutile de les demander toutes.
    if known is not None and known[0] <= rows and known[1] <= columns:
        if table.call("Cell", *known).Selected:
            return known
    cells = ((row, column) for row in range(1, rows + 1) for column in range(1, columns + 1))
    return next((cell for cell in cells if table.call("Cell", *cell).Selected), None)


def _box(left: int, top: int, right: int, bottom: int) -> ScreenBox:
    return ScreenBox(left, top, right - left, bottom - top)


def _units(text: str, start: int, end: int) -> tuple[int, int]:
    """Début (à partir de 1) et longueur, un emoji comptant pour deux comme dans PowerPoint."""
    before, inside = (
        len(part.encode("utf-16-le")) // 2 for part in (text[:start], text[start:end])
    )
    return before + 1, inside


def _characters(text: str, units: int) -> int:
    """Nombre de caractères de `text` dans ses `units` premières unités de PowerPoint."""
    return len(text.encode("utf-16-le")[: 2 * units].decode("utf-16-le", errors="ignore"))
