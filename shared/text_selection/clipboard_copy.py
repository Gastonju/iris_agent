"""Copie de la sélection à la place de l'utilisateur, en lui rendant son presse-papiers.

Recours pour les applications qui n'exposent pas leur texte (ex. Acrobat).
Seulement après un clic sur la barre, jamais à chaque sélection : Ctrl+C n'est
pas anodin partout, et la copie passe par l'historique du presse-papiers.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QMimeData, QObject, QTimer
from PySide6.QtGui import QClipboard, QGuiApplication

logger = logging.getLogger(__name__)

_COPY_TIMEOUT_MS = 1200
# Une application pose souvent ses formats en plusieurs fois.
_RESTORE_DELAY_MS = 200


def send_copy_shortcut() -> None:
    """Envoie Ctrl+C à l'application au premier plan."""
    import pyautogui

    pyautogui.hotkey("ctrl", "c")


def send_select_all_and_copy() -> None:
    """Envoie Ctrl+A puis Ctrl+C à l'application au premier plan."""
    import pyautogui

    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "c")


class SelectionCopier(QObject):
    """Copie la sélection de l'application au premier plan, une demande à la fois."""

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        clipboard: QClipboard | None = None,
        send_shortcut: Callable[[], None] = send_copy_shortcut,
        timeout_ms: int = _COPY_TIMEOUT_MS,
    ) -> None:
        """Prépare le copieur.

        Args:
            parent: Parent Qt, le cas échéant.
            clipboard: Presse-papiers (celui du système par défaut).
            send_shortcut: Envoi du raccourci de copie.
            timeout_ms: Attente maximale du texte copié.
        """
        super().__init__(parent)
        self._clipboard = clipboard if clipboard is not None else QGuiApplication.clipboard()
        self._send_shortcut = send_shortcut
        self._on_done: Callable[[str], None] | None = None
        self._saved: QMimeData | None = None
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(timeout_ms)
        self._timeout.timeout.connect(self._give_up)

    def copy(self, on_done: Callable[[str], None]) -> None:
        """Copie la sélection, puis rend le presse-papiers d'origine.

        Args:
            on_done: Appelé une fois avec le texte, vide si rien n'a été copié.
        """
        if self._on_done is not None:
            return
        self._on_done = on_done
        self._saved = _clone(self._clipboard.mimeData())
        self._clipboard.dataChanged.connect(self._on_clipboard_changed)
        self._timeout.start()
        try:
            self._send_shortcut()
        except Exception:
            # pyautogui lève ses propres exceptions (souris dans un coin de l'écran...).
            logger.warning("Raccourci de copie non envoyé.", exc_info=True)
            self._give_up()

    def _on_clipboard_changed(self) -> None:
        text = self._clipboard.text()
        if not text.strip():
            return
        self._finish(text)
        QTimer.singleShot(_RESTORE_DELAY_MS, self, self._restore)

    def _give_up(self) -> None:
        # Sans changement constaté, le contenu d'origine est toujours en place.
        self._saved = None
        self._finish("")

    def _finish(self, text: str) -> None:
        self._timeout.stop()
        self._clipboard.dataChanged.disconnect(self._on_clipboard_changed)
        on_done, self._on_done = self._on_done, None
        if on_done is not None:
            on_done(text)

    def _restore(self) -> None:
        saved, self._saved = self._saved, None
        if saved is None:
            return
        if saved.formats():
            self._clipboard.setMimeData(saved)
        else:
            self._clipboard.clear()


def _clone(source: QMimeData | None) -> QMimeData:
    """Copie tous les formats : l'original disparaît dès que le presse-papiers change."""
    clone = QMimeData()
    if source is None:
        return clone
    for mime_format in source.formats():
        clone.setData(mime_format, source.data(mime_format))
    if source.hasImage():
        clone.setImageData(source.imageData())
    return clone
