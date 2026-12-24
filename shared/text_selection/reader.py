"""Lecture du texte sélectionné dans une autre application, par OS (Strategy).

Windows : UI Automation, l'accès prévu pour les lecteurs d'écran. Rien à
installer, et ni clavier ni presse-papiers ne sont touchés. Linux et macOS :
pas encore implémentés.
"""

from __future__ import annotations

import logging
import platform
import sys
import time
from dataclasses import dataclass
from typing import Any, Protocol

from shared.text_selection.selection import DragGesture, ScreenPoint, SelectionReading

logger = logging.getLogger(__name__)

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_CLSID_CUIAUTOMATION8 = "{e22ad333-b25f-460c-83d0-0581107395c9}"
_TEXT_PATTERN_ID = 10014
_VALUE_PROPERTY_ID = 30045
_DOCUMENT_CONTROL_TYPE_ID = 50030
_WINDOW_CONTROL_TYPE_ID = 50032

_CONNECTION_TIMEOUT_MS = 500
_TRANSACTION_TIMEOUT_MS = 1000
_MAX_ANCESTORS = 40
_MAX_SELECTION_CHARS = 50_000
# L'application met à jour sa sélection juste après le relâchement du bouton.
_SETTLE_DELAY_S = 0.06
# Chrome, Edge et les applis bâties dessus ne donnent accès à leurs pages qu'à la
# première demande : tant qu'aucun document n'est visible, l'appli se réveille.
_CHROMIUM_FRAMEWORK_ID = "Chrome"
_WAKE_UP_DEADLINE_S = 3.0
_AWAKE_DEADLINE_S = 0.5
_RETRY_DELAY_S = 0.15
# Lecteur PDF intégré à Chrome et à Edge (identifiant fixe de Chromium).
_CHROMIUM_PDF_VIEWER_URL = "chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/"
# Une appli peut publier sa sélection en plusieurs fois : un texte n'est retenu
# que si deux lectures de suite sont identiques, jamais un début de sélection.
_CONFIRM_DELAY_S = 0.08

_UNREADABLE = SelectionReading(text=None)
_NOTHING_SELECTED = SelectionReading(text="")


@dataclass(frozen=True)
class _Attempt:
    """Une lecture, et ce qu'il faut savoir pour décider d'en refaire une."""

    reading: SelectionReading
    may_improve: bool = False
    document_seen: bool = False


class SelectionReader(Protocol):
    """Demande à l'application visée le texte qui y est sélectionné."""

    def prepare(self) -> None:
        """Ouvre l'accès à l'avance, pour que la première lecture soit rapide."""
        ...

    def read(self, gesture: DragGesture) -> SelectionReading:
        """Lit la sélection laissée par `gesture`. Peut être lent : jamais sur le fil Qt."""
        ...

    def foreground_window_id(self) -> int:
        """Identifiant de la fenêtre au premier plan, `0` si inconnu. Immédiat."""
        ...


class _WindowsSelectionReader:
    """UI Automation via `comtypes`. À n'utiliser que depuis un seul et même fil (règle COM)."""

    def __init__(self) -> None:
        self._automation: Any = None
        self._api: Any = None

    def prepare(self) -> None:
        self._connect()

    def read(self, gesture: DragGesture) -> SelectionReading:
        time.sleep(_SETTLE_DELAY_S)
        deadline = time.monotonic() + _WAKE_UP_DEADLINE_S
        awake = False
        previous: str | None = None
        while True:
            attempt = self._attempt(gesture)
            text = attempt.reading.text
            if not text and not attempt.may_improve:
                return attempt.reading
            if attempt.document_seen and not awake:
                awake = True
                deadline = min(deadline, time.monotonic() + _AWAKE_DEADLINE_S)
            if (text and text == previous) or time.monotonic() >= deadline:
                return attempt.reading
            previous = text
            time.sleep(_CONFIRM_DELAY_S if text else _RETRY_DELAY_S)

    def foreground_window_id(self) -> int:
        # Garde nécessaire à `mypy --strict` (voir `shared/animation_preference.py`).
        if sys.platform != "win32":
            return 0

        import ctypes

        return int(ctypes.windll.user32.GetForegroundWindow())

    def _connect(self) -> Any:
        if self._automation is None:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            self._api = comtypes.client.GetModule("UIAutomationCore.dll")
            automation = comtypes.client.CreateObject(
                _CLSID_CUIAUTOMATION8, interface=self._api.IUIAutomation2
            )
            automation.ConnectionTimeout = _CONNECTION_TIMEOUT_MS
            automation.TransactionTimeout = _TRANSACTION_TIMEOUT_MS
            self._automation = automation
        return self._automation

    def _attempt(self, gesture: DragGesture) -> _Attempt:
        import comtypes

        try:
            return self._read_once(gesture)
        except (comtypes.COMError, OSError):
            # Appli encore en train de se réveiller, figée, fermée entre-temps ou
            # lancée en administrateur : seule la première s'arrange en insistant.
            logger.info("Sélection illisible par UI Automation.")
            return _Attempt(_UNREADABLE, may_improve=True)

    def _read_once(self, gesture: DragGesture) -> _Attempt:
        automation = self._connect()
        best = _Attempt(_UNREADABLE)
        # Le point de départ du geste est sur le texte ; l'arrivée est souvent
        # dans une marge. L'élément actif sert de recours.
        for element in (
            self._element_at(gesture.press),
            self._element_at(gesture.release),
            automation.GetFocusedElement(),
        ):
            if not element:
                continue
            if element.CurrentIsPassword:
                return _Attempt(_NOTHING_SELECTED)
            attempt = self._selection_around(element)
            if attempt.reading.text:
                return attempt
            best = _merge(best, attempt)
        return best

    def _element_at(self, point: ScreenPoint) -> Any:
        return self._automation.ElementFromPoint(self._api.tagPOINT(point.x, point.y))

    def _selection_around(self, element: Any) -> _Attempt:
        """Remonte de `element` vers sa fenêtre jusqu'à trouver du texte sélectionné."""
        walker = self._automation.ControlViewWalker
        is_chromium = element.CurrentFrameworkId == _CHROMIUM_FRAMEWORK_ID
        reading = _UNREADABLE
        document_seen = False
        in_pdf = False
        for _ in range(_MAX_ANCESTORS):
            if not element:
                break
            pattern = element.GetCurrentPattern(_TEXT_PATTERN_ID)
            if pattern:
                reading = self._read_pattern(
                    pattern.QueryInterface(self._api.IUIAutomationTextPattern)
                )
                if reading.text:
                    return _Attempt(reading, may_improve=is_chromium, document_seen=True)
            control_type = element.CurrentControlType
            if control_type == _WINDOW_CONTROL_TYPE_ID:
                break
            if control_type == _DOCUMENT_CONTROL_TYPE_ID:
                # Les pages du PDF sont un document dans celui du lecteur ; les
                # boutons et les miniatures appartiennent au lecteur lui-même.
                in_pdf = in_pdf or (document_seen and self._is_pdf_viewer(element))
                document_seen = True
            element = walker.GetParentElement(element)
        if in_pdf:
            reading = SelectionReading(text="", in_pdf=True)
        return _Attempt(reading, may_improve=is_chromium, document_seen=document_seen)

    def _is_pdf_viewer(self, document: Any) -> bool:
        address = document.GetCurrentPropertyValue(_VALUE_PROPERTY_ID)
        return isinstance(address, str) and address.startswith(_CHROMIUM_PDF_VIEWER_URL)

    def _read_pattern(self, pattern: Any) -> SelectionReading:
        ranges = pattern.GetSelection()
        if not ranges or not ranges.Length:
            return _NOTHING_SELECTED
        parts = [ranges.GetElement(i).GetText(_MAX_SELECTION_CHARS) for i in range(ranges.Length)]
        return SelectionReading(text="\n".join(part for part in parts if part))


def _merge(best: _Attempt, other: _Attempt) -> _Attempt:
    """Réunit deux lectures sans texte, en gardant la plus instructive."""
    keep_best = other.reading.text is None or best.reading.in_pdf
    return _Attempt(
        best.reading if keep_best else other.reading,
        may_improve=best.may_improve or other.may_improve,
        document_seen=best.document_seen or other.document_seen,
    )


class _UnsupportedSelectionReader:
    """Linux et macOS : pas encore implémenté."""

    def prepare(self) -> None:
        return

    def read(self, gesture: DragGesture) -> SelectionReading:
        del gesture
        return _UNREADABLE

    def foreground_window_id(self) -> int:
        return 0


def selection_reader() -> SelectionReader:
    """Choisit l'implémentation selon l'OS courant."""
    if platform.system() == "Windows":
        return _WindowsSelectionReader()
    return _UnsupportedSelectionReader()
