"""Champ de texte lu et corrigé par UI Automation, sous Windows.

Aucun texte ne sort de ce fichier autrement que par ses valeurs de retour :
jamais dans un log (voir `security.md`).
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Iterator, Sequence
from functools import lru_cache
from itertools import islice
from typing import Any

import comtypes
import psutil
import win32gui

from modules.writing_coach.faults import Fault, Severity, corrected
from modules.writing_coach.text_field import Mark
from modules.writing_coach.windows_typing import type_text
from shared import ui_automation
from shared.screen_area import ScreenBox

logger = logging.getLogger(__name__)

_TRANSACTION_TIMEOUT_MS = 1000

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_TEXT_PATTERN = 10014
_IS_READ_ONLY = 40015
_RUNTIME_ID = 30000
_PROCESS_ID = 30002
_CONTROL_TYPE = 30003
_AUTOMATION_ID = 30011
_CLASS_NAME = 30012
_IS_PASSWORD = 30019
_FRAMEWORK_ID = 30024
_ARIA_ROLE = 30101
_FOCUS_PROPERTIES = (
    _RUNTIME_ID,
    _PROCESS_ID,
    _CONTROL_TYPE,
    _AUTOMATION_ID,
    _CLASS_NAME,
    _IS_PASSWORD,
    _FRAMEWORK_ID,
    _ARIA_ROLE,
)
_EDIT, _GROUP, _DOCUMENT = 50004, 50026, 50030
_DESCENDANTS = 4
_START, _END = 0, 1
_CHARACTER = 0

_CHROMIUM = "Chrome"
_CHROMIUM_CLASS_START = "Chrome_"
_ADDRESS_BAR_CLASS_START = "Omnibox"
_ADDRESS_BAR_ID = "urlbar-input"
_SEARCH_ROLE = "searchbox"
# Du code, des commandes ou des secrets : ni du français, ni l'affaire d'Iris.
_EXCLUDED_APPS = frozenset(
    {
        "code.exe",
        "cursor.exe",
        "devenv.exe",
        "idea64.exe",
        "pycharm64.exe",
        "webstorm64.exe",
        "rstudio.exe",
        "sublime_text.exe",
        "notepad++.exe",
        "sqldeveloper64w.exe",
        "windowsterminal.exe",
        "conhost.exe",
        "openconsole.exe",
        "powershell.exe",
        "cmd.exe",
        "mintty.exe",
        "putty.exe",
        "keepass.exe",
        "keepassxc.exe",
        "1password.exe",
        "bitwarden.exe",
    }
)

_MAX_CHARS = 100_000
# Un navigateur rend certaines espaces insécables, Word courbe les apostrophes.
_AUTO_CHANGES = str.maketrans({"\xa0": " ", "\u202f": " ", "’": "'"})
# Un retour à la ligne pris dans la mesure donne un trait d'un pixel, pas un mot.
_MIN_BOX_WIDTH_PX = 4
# Firefox y ajoute parfois le bout de la ligne d'avant : bien plus étroit qu'une lettre.
_LINE_BREAK_RATIO = 1 / 3
# De quoi rendre un mot court (« a ») unique dans le texte, sans changer de ligne.
_CONTEXT_CHARS = (12, 40, 0)
_COUNT_ATTEMPTS = 3

# Une appli confirme sa sélection après coup, et parfois en deux fois.
_SELECT_TIMEOUT_S = 0.35
_CONFIRM_DELAY_S = 0.08
_TYPE_TIMEOUT_S = 1.5
_TYPE_TIMEOUT_PER_CHAR_S = 0.02
_POLL_DELAY_S = 0.02

# `ValueError` : comtypes la lève quand l'application répond par un objet vide.
_APP_ERRORS = (comtypes.COMError, OSError, ValueError)


class WindowsTextFieldReader:
    """Trouve le champ actif et décide s'il s'agit d'un endroit où l'on rédige."""

    def __init__(self) -> None:
        """Ouvre l'accès, à n'utiliser ensuite que depuis ce fil."""
        self._automation, self._api = ui_automation.connect(
            transaction_timeout_ms=_TRANSACTION_TIMEOUT_MS
        )
        self._request = self._automation.CreateCacheRequest()
        for property_id in _FOCUS_PROPERTIES:
            self._request.AddProperty(property_id)
        self._field: WindowsTextField | None = None
        self._woken_window = 0

    def focused(self) -> WindowsTextField | None:
        """Champ actif, `None` si ce n'est pas un endroit où l'on rédige du texte."""
        try:
            window = win32gui.GetForegroundWindow()
            element = self._focused_element()
            if not window or not element or not self._may_be_written_in(element, window):
                return None
            key = (window, tuple(element.GetCachedPropertyValue(_RUNTIME_ID)))
            if self._field is not None and self._field.key == key:
                return self._field
            raw = element.GetCurrentPattern(_TEXT_PATTERN)
            if not raw:
                return None
            pattern = raw.QueryInterface(self._api.IUIAutomationTextPattern)
            if not _is_writable(pattern):
                return None
            is_chromium = element.GetCachedPropertyValue(_FRAMEWORK_ID) == _CHROMIUM
            self._field = WindowsTextField(element, pattern, key, is_chromium=is_chromium)
            return self._field
        except _APP_ERRORS:
            return None

    def _focused_element(self) -> Any:
        return self._automation.GetFocusedElementBuildCache(self._request)

    def _may_be_written_in(self, element: Any, window: int) -> bool:
        get = element.GetCachedPropertyValue
        process_id = get(_PROCESS_ID)
        if process_id == os.getpid() or _process_name(process_id) in _EXCLUDED_APPS:
            return False
        if get(_CONTROL_TYPE) not in (_EDIT, _GROUP, _DOCUMENT):
            if str(get(_CLASS_NAME)).startswith(_CHROMIUM_CLASS_START):
                self._wake(window)
            return False
        return not (
            get(_IS_PASSWORD)
            or get(_ARIA_ROLE) == _SEARCH_ROLE
            or get(_AUTOMATION_ID) == _ADDRESS_BAR_ID
            or str(get(_CLASS_NAME)).startswith(_ADDRESS_BAR_CLASS_START)
        )

    def _wake(self, window: int) -> None:
        """Chrome et les applis bâties dessus n'ouvrent leurs pages qu'à la première demande."""
        if window == self._woken_window:
            return
        self._woken_window = window
        is_document = self._automation.CreatePropertyCondition(_CONTROL_TYPE, _DOCUMENT)
        self._automation.ElementFromHandle(window).FindFirst(_DESCENDANTS, is_document)


class WindowsTextField:
    """Un champ de texte. Chrome et les autres ne se mesurent pas de la même façon.

    Chrome décale d'un caractère par ligne ce qu'il trouve par recherche : il faut
    y compter les caractères. Firefox et Word oublient des retours à la ligne dans
    le texte qu'ils rendent : il faut y chercher les mots.
    """

    def __init__(
        self, element: Any, pattern: Any, key: tuple[int, tuple[int, ...]], *, is_chromium: bool
    ) -> None:
        """Relie un champ déjà reconnu comme modifiable.

        Args:
            element: Élément UI Automation du champ.
            pattern: Son accès au texte.
            key: Fenêtre et identifiant du champ.
            is_chromium: Champ d'une page Chrome, Edge, Electron…
        """
        self._element = element
        self._pattern = pattern
        self._key = key
        self._find: Callable[[str, int, int], Any] = self._count if is_chromium else self._search
        self._find_otherwise = self._search if is_chromium else self._count
        self._ranges: list[tuple[Any, Severity]] = []

    @property
    def key(self) -> tuple[int, tuple[int, ...]]:
        """Fenêtre et identifiant du champ."""
        return self._key

    def text(self) -> str | None:
        """Tout le texte du champ, `None` si l'application ne répond pas."""
        try:
            return _unified(self._pattern.DocumentRange.GetText(_MAX_CHARS))
        except _APP_ERRORS:
            return None

    def cursor(self) -> int:
        """Position du curseur dans `text`, à quelques caractères près. 0 si elle est inconnue."""
        try:
            return len(self._text_before(self._pattern.GetSelection().GetElement(0)))
        except _APP_ERRORS:
            return 0

    def area(self) -> ScreenBox | None:
        """Partie visible du champ, `None` s'il a disparu."""
        try:
            field = self._element.CurrentBoundingRectangle
            window = win32gui.GetWindowRect(self._key[0])
        except (*_APP_ERRORS, win32gui.error):
            return None
        visible = _box(field.left, field.top, field.right, field.bottom).clipped_to(_box(*window))
        return visible if visible.width and visible.height else None

    def locate(self, text: str, faults: Sequence[Fault]) -> None:
        """Retrouve chaque faute ; celles que l'application ne situe pas sont laissées."""
        self._ranges = []
        for fault in faults:
            try:
                found = self._find(text, fault.start, fault.end)
            except _APP_ERRORS:
                continue
            if found:
                self._ranges.append((found, fault.severity))

    def marks(self) -> tuple[Mark, ...]:
        """Place actuelle à l'écran des fautes localisées et visibles."""
        area = self.area()
        if area is None:
            return ()
        marks = []
        for text_range, severity in self._ranges:
            try:
                flat = [round(value) for value in text_range.GetBoundingRectangles() or ()]
            except _APP_ERRORS:
                continue
            pieces = [ScreenBox(*flat[i : i + 4]) for i in range(0, len(flat) - 3, 4)]
            for piece in pieces:
                if len(pieces) > 1 and piece.width < piece.height * _LINE_BREAK_RATIO:
                    continue
                box = piece.clipped_to(area)
                if box.width >= _MIN_BOX_WIDTH_PX and box.height:
                    marks.append(Mark(box, severity))
        return tuple(marks)

    def replace(self, text: str, fault: Fault) -> bool:
        """Sélectionne la faute, vérifie que c'est bien elle, puis tape la correction."""
        current = self.text()
        try:
            if current is None or _letters(current) != _letters(text):
                return False
            if not self._select(current, fault):
                return False
        except _APP_ERRORS:
            return False
        window = self._key[0]
        if not type_text(fault.fix, window):
            return False
        logger.info("Correction tapée dans %s.", _process_name(self._element.CachedProcessId))
        expected = corrected(text, (fault,))
        timeout_s = _TYPE_TIMEOUT_S + len(fault.fix) * _TYPE_TIMEOUT_PER_CHAR_S
        # Lettres seules : Firefox oublie un retour à la ligne quand toute une ligne change.
        if not _until(lambda: _letters(self.text()) == _letters(expected), timeout_s):
            return False
        # Une espace finale peut encore être en route.
        _until(lambda: _same(self.text(), expected), _CONFIRM_DELAY_S)
        return True

    def put_cursor(self, text: str, position: int) -> None:
        """Place le curseur après la dernière lettre de `text[:position]`."""
        current = self.text()
        if current is None or _letters(current) != _letters(text):
            return
        text, position = current, _end_of_letter(current, len(_letters(text[:position])))
        line_start = text.rfind("\n", 0, position) + 1
        if line_start == position:
            return
        try:
            found = self._find(text, max(line_start, position - _CONTEXT_CHARS[0]), position)
            if found:
                found.MoveEndpointByRange(_START, found, _END)
                found.Select()
        except _APP_ERRORS:
            logger.info("Curseur laissé après la dernière correction.")

    def _select(self, text: str, fault: Fault) -> bool:
        for candidate in self._candidates(text, fault):
            candidate.Select()
            if _until(lambda: self._is_selected(text, fault), _SELECT_TIMEOUT_S):
                time.sleep(_CONFIRM_DELAY_S)
                if self._is_selected(text, fault):
                    return True
        return False

    def _candidates(self, text: str, fault: Fault) -> Iterator[Any]:
        for find in (self._find, self._find_otherwise):
            found = find(text, fault.start, fault.end)
            if found:
                yield found

    def _is_selected(self, text: str, fault: Fault) -> bool:
        """Le bon mot, et au bon endroit : « a » apparaît souvent dix fois dans un mail."""
        selection = self._pattern.GetSelection()
        if not selection or not selection.Length:
            return False
        selected = selection.GetElement(0)
        if not _same(_unified(selected.GetText(_MAX_CHARS)), fault.wrong):
            return False
        return _letters(self._text_before(selected)) == _letters(text[: fault.start])

    def _text_before(self, text_range: Any) -> str:
        before = self._pattern.DocumentRange
        before.MoveEndpointByRange(_END, text_range, _START)
        return _unified(before.GetText(_MAX_CHARS))

    def _count(self, text: str, start: int, end: int) -> Any:
        """Trouve `text[start:end]` en comptant les caractères depuis le début."""
        wanted = text[start:end]
        skipped = start
        for _ in range(_COUNT_ATTEMPTS):
            piece = self._pattern.DocumentRange
            piece.MoveEndpointByRange(_END, piece, _START)
            piece.MoveEndpointByUnit(_END, _CHARACTER, skipped + len(wanted))
            piece.MoveEndpointByUnit(_START, _CHARACTER, skipped)
            found = _unified(piece.GetText(_MAX_CHARS))
            if found == wanted:
                return piece
            extra_lines = len(found) - len(found.lstrip("\n"))
            if found[extra_lines:] == wanted:
                piece.MoveEndpointByUnit(_START, _CHARACTER, extra_lines)
                if _unified(piece.GetText(_MAX_CHARS)) != wanted:
                    # Après une ligne vide, Chrome compte le retour et la lettre ensemble.
                    # Reculer d'un cran s'arrête entre les deux.
                    piece.MoveEndpointByUnit(_START, _CHARACTER, -1)
                return piece
            # Un emoji composé compte pour une seule position : on corrige l'écart.
            gap = start - len(self._text_before(piece))
            if not gap:
                return None
            skipped += gap
        return None

    def _search(self, text: str, start: int, end: int) -> Any:
        """Trouve `text[start:end]` en cherchant les mots qui l'entourent."""
        wanted = text[start:end]
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", end)
        line_end = len(text) if line_end < 0 else line_end
        for margin in _CONTEXT_CHARS:
            left, right = max(line_start, start - margin), min(line_end, end + margin)
            context = text[left:right]
            if margin and text.count(context) > 1:
                continue
            found = self._nth(context, text.count(context, 0, left))
            if not found:
                continue
            found.MoveEndpointByUnit(_START, _CHARACTER, start - left)
            found.MoveEndpointByUnit(_END, _CHARACTER, end - right)
            if _unified(found.GetText(_MAX_CHARS)) == wanted:
                return found
        return None

    def _nth(self, words: str, skipped: int) -> Any:
        rest = self._pattern.DocumentRange
        for remaining in range(skipped, -1, -1):
            found = rest.FindText(words, False, False)
            if not found or not remaining:
                return found
            rest.MoveEndpointByRange(_START, found, _END)
        return None


def _is_writable(pattern: Any) -> bool:
    """L'endroit du curseur est modifiable. Une page web a aussi un curseur, mais figé."""
    selection = pattern.GetSelection()
    if not selection or not selection.Length:
        return False
    # `is False` : l'application peut aussi répondre « partagé » ou « inconnu ».
    return selection.GetElement(0).GetAttributeValue(_IS_READ_ONLY) is False


def _box(left: int, top: int, right: int, bottom: int) -> ScreenBox:
    return ScreenBox(left, top, right - left, bottom - top)


def _unified(text: str | None) -> str:
    """Un seul caractère de fin de ligne, quelle que soit l'application.

    Une image ou un paragraphe vide (`\\ufffc`) coupe aussi la phrase.
    """
    text = (text or "").replace("\r\n", "\n")
    return text.translate({ord("\r"): "\n", ord("\x0b"): "\n", ord("\ufffc"): "\n"})


def _same(first: str | None, second: str) -> bool:
    """Même texte, aux retouches près que l'application fait seule pendant la frappe."""
    return first is not None and first.translate(_AUTO_CHANGES) == second.translate(_AUTO_CHANGES)


def _letters(text: str | None) -> str:
    """Texte sans espaces ni retours à la ligne, que chaque application rend à sa façon."""
    return "".join(_unified(text).translate(_AUTO_CHANGES).split())


def _end_of_letter(text: str, rank: int) -> int:
    """Position juste après la lettre numéro `rank`, espaces non comptées."""
    letters = (index for index, char in enumerate(text) if not char.isspace())
    return next(islice(letters, rank - 1, None)) + 1 if rank else 0


@lru_cache(maxsize=64)
def _process_name(process_id: int) -> str:
    try:
        return str(psutil.Process(process_id).name()).lower()
    except psutil.Error:
        return ""


def _until(condition: Callable[[], bool], timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_DELAY_S)
    return True
