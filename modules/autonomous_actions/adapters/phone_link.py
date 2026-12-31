"""Lance un appel dans « Mobile connecté » (Phone Link), avec le téléphone relié à ce PC.

Le lien `tel:` ouvre l'appli, mais laisse la personne aller sur « Appels », retaper le numéro et
appuyer. Iris le fait à sa place par l'accès prévu pour les lecteurs d'écran : ni souris ni clavier,
et aucun autre bouton que « Appeler », une fois que le bon numéro est écrit.
"""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable
from threading import Event, Thread
from typing import Any, Protocol, TypeVar

from PySide6.QtCore import QObject, Signal

from shared.ui_automation import connect

logger = logging.getLogger(__name__)
_T = TypeVar("_T")

# L'appli met plusieurs secondes à s'ouvrir la première fois.
_TIMEOUT_S = 20.0
_RETRY_S = 0.25
_ANSWER_TIMEOUT_MS = 2_000
_PROGRAM = "phoneexperiencehost.exe"
_WINDOW_CLASS = "WinUIDesktopWin32WindowClass"
# Identifiants relevés dans l'appli : les mêmes dans toutes les langues.
_CALLS_TAB, _NUMBER_FIELD, _CALL_BUTTON = "CallingNodeAutomationId", "TextBox", "ButtonCall"
# Le même numéro s'écrit « +33 6 12… » ou « 06 12… » : ses neuf derniers chiffres ne changent pas.
_LAST_DIGITS = 9


class Keypad(Protocol):
    """Le clavier d'appel de l'appli. Peut lever `AppNotReady` à tout moment."""

    def number(self) -> str:
        """Le numéro écrit en ce moment."""
        ...

    def write(self, number: str) -> None:
        """Remplace le numéro écrit."""
        ...

    def press_call(self) -> bool:
        """Appuie sur « Appeler ». Faux si le bouton est éteint."""
        ...


class AppNotReady(Exception):
    """L'appli s'ouvre encore, montre autre chose, ou vient de se fermer."""


class PhoneLink(QObject):
    """Un appel à la fois : le suivant abandonne celui qui n'est pas parti."""

    # Vrai si « Appeler » a été pressé. Faux : c'est à la personne de le faire.
    finished = Signal(bool)

    def __init__(
        self, parent: QObject | None = None, *, open_keypad: Callable[[], Keypad] | None = None
    ) -> None:
        """Ne touche encore à rien.

        Args:
            parent: Parent Qt, le cas échéant.
            open_keypad: Donne le clavier d'appel, depuis le fil qui s'en servira.
        """
        super().__init__(parent)
        self._open_keypad = open_keypad or _WindowsKeypad
        self._cancelled = Event()

    def call(self, number: str) -> None:
        """Appelle ce numéro dès que l'appli, déjà en train de s'ouvrir, est prête.

        Args:
            number: Numéro rendu par `to_dial`.
        """
        self.stop()
        self._cancelled = Event()
        Thread(
            target=self._work, args=(number, self._cancelled), name="phone-link", daemon=True
        ).start()

    def stop(self) -> None:
        """N'appuiera plus sur rien. Un appel déjà parti continue."""
        self._cancelled.set()

    def _work(self, number: str, cancelled: Event) -> None:
        try:
            is_called = place_call(self._open_keypad(), number, cancelled)
        except Exception as error:
            # Le type seul : jamais le numéro.
            logger.error("Appel par Phone Link en échec : %s.", type(error).__name__)
            is_called = False
        if not cancelled.is_set():
            logger.info("Phone Link : %s.", "appel lancé" if is_called else "bouton introuvable")
            self.finished.emit(is_called)


def create_phone_link(parent: QObject | None = None) -> PhoneLink | None:
    """`None` hors de Windows : l'appli d'appels du système demande elle-même de valider."""
    return PhoneLink(parent) if platform.system() == "Windows" else None


def place_call(
    keypad: Keypad, number: str, cancelled: Event, *, timeout_s: float = _TIMEOUT_S
) -> bool:
    """Écrit le numéro et appuie sur « Appeler ». Bloquant.

    N'appuie que si le numéro lu juste avant est le bon : l'appli a pu en montrer un autre.

    Args:
        keypad: Le clavier d'appel.
        number: Numéro à composer.
        cancelled: Levé pour ne plus appeler.
        timeout_s: Attente maximale.

    Returns:
        Faux si le temps est écoulé, ou si l'appel a été annulé.
    """
    end = time.monotonic() + timeout_s
    while not cancelled.is_set() and time.monotonic() < end:
        try:
            if not _is_same_number(keypad.number(), number):
                keypad.write(number)
            elif not cancelled.is_set() and keypad.press_call():
                return True
        except AppNotReady:
            pass
        cancelled.wait(_RETRY_S)
    return False


def _is_same_number(shown: str, wanted: str) -> bool:
    one, other = ("".join(filter(str.isdecimal, text)) for text in (shown, wanted))
    if min(len(one), len(other)) < _LAST_DIGITS:
        return one == other
    return one[-_LAST_DIGITS:] == other[-_LAST_DIGITS:]


class _WindowsKeypad:
    """Le vrai clavier. À n'utiliser que depuis le fil qui l'a créé."""

    def __init__(self) -> None:
        self._automation, self._api = connect(transaction_timeout_ms=_ANSWER_TIMEOUT_MS)

    def number(self) -> str:
        return self._ask(lambda: str(self._value_of_number().CurrentValue or ""))

    def write(self, number: str) -> None:
        self._ask(lambda: self._value_of_number().SetValue(number))

    def press_call(self) -> bool:
        return self._ask(self._press_call)

    def _press_call(self) -> bool:
        button = self._find(self._window(), _CALL_BUTTON)
        if button is None or not button.CurrentIsEnabled:
            return False
        self._pattern(button, "Invoke").Invoke()
        return True

    def _value_of_number(self) -> Any:
        window = self._window()
        if self._find(window, _CALL_BUTTON) is None:
            # Une autre page de l'appli est affichée.
            if (tab := self._find(window, _CALLS_TAB)) is not None:
                self._pattern(tab, "SelectionItem").Select()
            raise AppNotReady
        fields = window.FindAll(self._api.TreeScope_Descendants, self._has_id(_NUMBER_FIELD))
        if fields.Length != 1:
            # Laquelle est celle du numéro ? Le texte irait peut-être dans un message.
            raise AppNotReady
        return self._pattern(fields.GetElement(0), "Value")

    def _window(self) -> Any:
        import psutil

        of_class = self._automation.CreatePropertyCondition(
            self._api.UIA_ClassNamePropertyId, _WINDOW_CLASS
        )
        windows = self._automation.GetRootElement().FindAll(self._api.TreeScope_Children, of_class)
        for index in range(windows.Length):
            window = windows.GetElement(index)
            try:
                name = psutil.Process(window.CurrentProcessId).name()
            except psutil.Error:
                continue
            if name.lower() == _PROGRAM:
                return window
        raise AppNotReady

    def _find(self, window: Any, automation_id: str) -> Any | None:
        # Une recherche sans résultat rend un pointeur vide, qui vaut faux.
        found = window.FindFirst(self._api.TreeScope_Descendants, self._has_id(automation_id))
        return found or None

    def _has_id(self, automation_id: str) -> Any:
        return self._automation.CreatePropertyCondition(
            self._api.UIA_AutomationIdPropertyId, automation_id
        )

    def _pattern(self, element: Any, name: str) -> Any:
        found = element.GetCurrentPattern(getattr(self._api, f"UIA_{name}PatternId"))
        if not found:
            raise AppNotReady
        return found.QueryInterface(getattr(self._api, f"IUIAutomation{name}Pattern"))

    def _ask(self, question: Callable[[], _T]) -> _T:
        import comtypes

        try:
            return question()
        except (comtypes.COMError, OSError, ValueError):
            # L'appli a changé de page, ou ne répond pas à temps.
            raise AppNotReady from None
