"""Ouvre un lien dans l'appli de la personne, et remplit son presse-papiers."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QUrl, qInstallMessageHandler
from PySide6.QtGui import QDesktopServices, QGuiApplication

from shared.phone_number import to_dial

logger = logging.getLogger(__name__)

# Les seuls sites que fabrique `use_cases/links.py`.
_SITES = ("www.google.com", "wa.me")
_NO_PORT = -1


class QtDesktop:
    """`Desktop` réel. À n'utiliser que sur le fil Qt."""

    def __init__(self, start_call: Callable[[str], None] | None = None) -> None:
        """Ne touche encore à rien.

        Args:
            start_call: Lance l'appel dans l'appli que le lien `tel:` vient d'ouvrir. Sans lui, la
                personne appuie elle-même sur « Appeler ».
        """
        self._start_call = start_call

    def open(self, address: str) -> bool:
        """Ouvre une adresse fabriquée par `links.py`. Rend faux si rien ne s'ouvre."""
        url = QUrl(address, QUrl.ParsingMode.StrictMode)
        if not _is_expected(url):
            logger.error("Lien refusé : ni e-mail, ni numéro, ni site attendu.")
            return False
        # Quand rien ne s'ouvre, Qt écrit le lien entier : destinataire, numéro et texte.
        messages = qInstallMessageHandler(lambda *_: None)
        try:
            is_opened = QDesktopServices.openUrl(url)
        finally:
            qInstallMessageHandler(messages)
        if is_opened and url.scheme() == "tel" and self._start_call is not None:
            self._start_call(url.path())
        return is_opened

    def copy(self, text: str) -> None:
        """Met un texte dans le presse-papiers."""
        QGuiApplication.clipboard().setText(text)


def _is_expected(url: QUrl) -> bool:
    if not url.isValid():
        return False
    if url.scheme() == "mailto":
        return True
    if url.scheme() == "tel":
        # Un numéro seul : « * » ou « # » commanderaient le téléphone.
        number = to_dial(url.path())
        return bool(number) and url.toString() == f"tel:{number}"
    is_plain = not url.userInfo() and url.port() == _NO_PORT
    return url.scheme() == "https" and url.host() in _SITES and is_plain
