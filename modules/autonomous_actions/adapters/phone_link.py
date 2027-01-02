"""Lance un appel dans « Mobile connecté » (Phone Link), avec le téléphone relié à ce PC.

Le lien `tel:` y écrit le numéro, mais laisse la personne appuyer. Iris le fait à sa place par
l'accès prévu pour les lecteurs d'écran : ni souris ni clavier, et aucun autre bouton que
« Appeler », une fois que le bon numéro est écrit à côté.
"""

from __future__ import annotations

import logging
import platform
import re
import time
from collections.abc import Callable, Iterator
from functools import partial
from threading import Event, Thread
from typing import Any, Protocol, TypeVar

from PySide6.QtCore import QObject, Signal

from shared.phone_number import to_dial
from shared.ui_automation import connect

logger = logging.getLogger(__name__)
_T = TypeVar("_T")

# L'appli met plusieurs secondes à s'ouvrir, et la liaison avec le téléphone à se réveiller.
_TIMEOUT_S = 40.0
# Entre l'appui et le bouton « Raccrocher ».
_STARTS_S = 5.0
_RETRY_S = 0.25
_ANSWER_TIMEOUT_MS = 2_000
_PROGRAM = "phoneexperiencehost.exe"
_WINDOW_CLASS = "WinUIDesktopWin32WindowClass"
# Identifiants relevés dans l'appli : les mêmes dans toutes les langues.
_CALLS_TAB = "CallingNodeAutomationId"
# Où le lien écrit le numéro, et le bouton qui appelle ce numéro-là. La petite fenêtre d'abord ; le
# grand clavier sert quand la liaison dormait. Jamais `TextBox` : c'est la recherche de contacts.
_PLACES = (
    ("DialConfirmationPhoneNumber", "DialConfirmationDialButton"),
    # Quelqu'un qui n'est pas dans les contacts du téléphone : son numéro tient lieu de nom.
    ("DialConfirmationDisplayName", "DialConfirmationDialButton"),
    ("AccumulatorTextBlock", "ButtonCall"),
)
# Là tant qu'un appel dure, sur le bandeau ou sur le clavier.
# Le premier est celui de la petite fenêtre qui s'ouvre à chaque appel.
_END_BUTTONS = ("MiniEndButton", "EndCallButton", "KeypadEndCallButton")
# L'Amérique du Nord écrit ses numéros sans indicatif et sans zéro : « (212) 555-0100 ».
_NORTH_AMERICA = "1"
# L'indicatif de chaque pays, un, deux ou trois chiffres (UIT, E.164).
_COUNTRY = re.compile(
    r"[17]|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|[0-9]{3}", re.ASCII
)


class Keypad(Protocol):
    """Là où l'appli montre le numéro. Tout peut lever `AppNotReady`, sauf `is_calling`."""

    def number(self) -> str:
        """Le numéro écrit en ce moment."""
        ...

    def press_call(self) -> bool:
        """Appuie sur « Appeler », à côté du numéro lu en dernier. Faux si le bouton est éteint."""
        ...

    def is_calling(self) -> bool:
        """Un appel sonne ou dure. Faux dans le doute."""
        ...


class AppNotReady(Exception):
    """L'appli s'ouvre encore, montre autre chose, ou vient de se fermer. Rien n'a été pressé."""


class PressUnknown(Exception):
    """L'appli n'a pas répondu à l'appui : l'appel est peut-être parti. Ne pas appuyer encore."""


class PhoneLink(QObject):
    """Un appel à la fois : le suivant abandonne celui qui n'est pas parti."""

    # Vrai si « Appeler » a été pressé. Faux : c'est à la personne de le faire.
    finished = Signal(bool)

    # Du fil de l'appel au fil Qt : l'annulation de cet appel, et sa réponse.
    _answered = Signal(object, bool)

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
        self._cancelled, self._pressed = Event(), Event()
        self._answered.connect(self._on_answered)

    @property
    def has_called(self) -> bool:
        """« Appeler » a été pressé pour le dernier numéro, ou l'a peut-être été. Même annulé."""
        return self._pressed.is_set()

    def call(self, number: str) -> None:
        """Appelle ce numéro dès que l'appli, déjà en train de s'ouvrir, est prête.

        Args:
            number: Numéro rendu par `to_dial`.
        """
        self.stop()
        self._cancelled, self._pressed = Event(), Event()
        work = partial(self._work, number, self._cancelled, self._pressed)
        Thread(target=work, name="phone-link", daemon=True).start()

    def stop(self) -> None:
        """N'appuiera plus sur rien. Un appel déjà parti continue."""
        self._cancelled.set()

    def _work(self, number: str, cancelled: Event, pressed: Event) -> None:
        try:
            keypad = self._open_keypad()
            try:
                is_called = place_call(keypad, number, cancelled)
            except PressUnknown:
                # Noté avant de chercher l'appel : un clic sur « Annuler » doit déjà le savoir.
                pressed.set()
                logger.warning("Phone Link n'a pas répondu à l'appui.")
                is_called = _has_started(keypad)
            if is_called:
                pressed.set()
        except Exception as error:
            # Le type seul : jamais le numéro.
            logger.error("Appel par Phone Link en échec : %s.", type(error).__name__)
            is_called = False
        self._answered.emit(cancelled, is_called)

    def _on_answered(self, cancelled: Event, is_called: bool) -> None:
        # Relu ici, sur le fil Qt : un « stop » a pu arriver pendant le trajet.
        if not cancelled.is_set():
            logger.info("Phone Link : %s.", "appel lancé" if is_called else "bouton introuvable")
            self.finished.emit(is_called)


def create_phone_link(parent: QObject | None = None) -> PhoneLink | None:
    """`None` hors de Windows : l'appli d'appels du système demande elle-même de valider."""
    return PhoneLink(parent) if platform.system() == "Windows" else None


def place_call(
    keypad: Keypad, number: str, cancelled: Event, *, timeout_s: float = _TIMEOUT_S
) -> bool:
    """Attend le numéro, que le lien fait écrire, et appuie sur « Appeler ». Bloquant.

    N'appuie que si le numéro lu juste avant est le bon : l'appli a pu en montrer un autre.

    Args:
        keypad: Le clavier d'appel.
        number: Numéro à appeler.
        cancelled: Levé pour ne plus appeler.
        timeout_s: Attente maximale.

    Returns:
        Faux si le temps est écoulé, ou si l'appel a été annulé.

    Raises:
        PressUnknown: Iris a appuyé, sans savoir si l'appel est parti.
    """
    end, is_shown = time.monotonic() + timeout_s, False
    # Déjà là : ce n'est pas celui qu'on demande.
    is_other_call = keypad.is_calling()
    while not cancelled.is_set() and time.monotonic() < end:
        try:
            if shown := keypad.number():
                is_shown = _is_same_number(shown, number)
                if is_shown and not cancelled.is_set() and keypad.press_call():
                    return True
        except AppNotReady:
            pass
        if is_shown and not is_other_call and keypad.is_calling():
            # Le bon numéro était là : la personne a appuyé avant Iris.
            return True
        cancelled.wait(_RETRY_S)
    return False


def _has_started(keypad: Keypad) -> bool:
    """La petite fenêtre se ferme parfois avant d'avoir répondu à l'appui."""
    end = time.monotonic() + _STARTS_S
    while time.monotonic() < end:
        if keypad.is_calling():
            return True
        time.sleep(_RETRY_S)
    return False


def _is_same_number(shown: str, wanted: str) -> bool:
    """Le même, chiffre pour chiffre, ou écrit comme dans son pays : « 06 12… » pour « +33 6 12… ».

    Dans le doute, non : Iris n'appuie pas.
    """
    # Vide si « * » ou « # » s'y trouve : ils commanderaient le téléphone.
    written = to_dial(shown)
    if not written or written == wanted:
        return bool(written)
    if written.startswith("+") or not wanted.startswith("+"):
        return False
    digits = wanted[1:]
    if digits.startswith(_NORTH_AMERICA):
        return written in (digits, digits[1:])
    line = _COUNTRY.sub("", digits, count=1)
    # Le zéro de l'Italie fait partie du numéro, même après l'indicatif.
    return written == (line if line.startswith("0") else f"0{line}")


class _Windows:
    """Les fenêtres de l'appli. À n'utiliser que depuis le fil qui l'a créé."""

    def __init__(self) -> None:
        self._automation, self._api = connect(transaction_timeout_ms=_ANSWER_TIMEOUT_MS)

    def _windows(self, class_name: str = "") -> Iterator[Any]:
        """Celles de l'appli, de ce genre s'il est donné.

        Listées sans rien demander à personne : UI Automation interrogerait aussi celles d'Iris, qui
        ne répondent pas pendant qu'elle se ferme.
        """
        import psutil
        import win32gui
        import win32process

        found: list[int] = []
        win32gui.EnumWindows(lambda window, _: found.append(window), None)
        for window in found:
            try:
                if not win32gui.IsWindowVisible(window):
                    continue
                if class_name and win32gui.GetClassName(window) != class_name:
                    continue
                name = psutil.Process(win32process.GetWindowThreadProcessId(window)[1]).name()
            except (psutil.Error, win32gui.error, ValueError):
                # Fermée entre-temps.
                continue
            if name.lower() == _PROGRAM:
                yield self._automation.ElementFromHandle(window)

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

    def _end_button(self) -> Any | None:
        # Le bandeau de l'appel a parfois sa propre fenêtre.
        for window in self._windows():
            for automation_id in _END_BUTTONS:
                if (button := self._find(window, automation_id)) is not None:
                    return button
        return None


class OngoingCall(_Windows):
    """L'appel en cours dans l'appli. Peut lever `AppNotReady` à tout moment."""

    def is_on(self) -> bool:
        """« Raccrocher » est affiché : l'appel sonne ou dure."""
        return self._ask(self._end_button) is not None

    def hang_up(self) -> bool:
        """Raccroche. Faux s'il n'y a pas de bouton pour le faire."""
        return self._ask(self._hang_up)

    def _hang_up(self) -> bool:
        button = self._end_button()
        if button is None:
            return False
        self._pattern(button, "Invoke").Invoke()
        return True


class _WindowsKeypad(_Windows):
    """Le vrai clavier."""

    def __init__(self) -> None:
        super().__init__()
        # Celui qui appelle le numéro lu : l'autre fenêtre a le sien, et parfois un autre numéro.
        self._button: Any | None = None

    def number(self) -> str:
        return self._ask(self._number)

    def press_call(self) -> bool:
        return self._ask(self._press_call)

    def is_calling(self) -> bool:
        try:
            return self._ask(self._end_button) is not None
        except AppNotReady:
            return False

    def _press_call(self) -> bool:
        import comtypes

        if self._button is None or not self._button.CurrentIsEnabled:
            return False
        press = self._pattern(self._button, "Invoke")
        try:
            press.Invoke()
        except (comtypes.COMError, OSError):
            # Trop tard pour savoir : un second appui appellerait deux fois.
            raise PressUnknown from None
        return True

    def _number(self) -> str:
        self._button = None
        windows = list(self._windows(_WINDOW_CLASS))
        for number_id, button_id in _PLACES:
            for window in windows:
                shown, button = self._find(window, number_id), self._find(window, button_id)
                if shown is not None and button is not None:
                    self._button = button
                    return str(shown.CurrentName or "")
        for window in windows:
            # Une autre page de l'appli est affichée.
            if (tab := self._find(window, _CALLS_TAB)) is not None:
                self._pattern(tab, "SelectionItem").Select()
        raise AppNotReady
