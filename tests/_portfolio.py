"""Vrai module Portfolio, avec une édition de la tâche de nuit déjà reçue, et ce qu'il affiche."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from modules.portfolio.adapters.ideas_feed import IdeasFeed
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.portfolio import Portfolio
from shared.app_settings import SettingsStore
from shared.web_file import WebFile
from tests._statements import TODAY


def started_portfolio(folder: Path, files: Path | None, today: date = TODAY) -> Portfolio:
    """Démarre un module qui a déjà demandé la dernière édition.

    Args:
        folder: Dossier vide, pour ses copies et ses réglages.
        files: Édition en ligne, `None` si Internet ne répond pas.
        today: Date du jour.
    """

    def download(address: str, max_bytes: int) -> WebFile | None:
        del max_bytes
        name = address.rpartition("/")[2]
        return None if files is None else WebFile(address, (files / name).read_bytes())

    module = Portfolio(
        SettingsStore(folder / "settings.json"),
        IdeasFeed(folder / "pc", download),
        run=lambda work: work(),
        today=lambda: today,
        shared_feeds=SharedFeeds(folder / "shared", download),
    )
    module.start()
    module._ask()
    return module


def shown_text(widget: QWidget) -> str:
    """Tout ce qui est affiché. L'ancien contenu d'une page disparaît au tour de boucle suivant."""
    texts = [label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)]
    plain = re.sub(r"<[^>]+>", "", "\n".join(texts))
    return plain.replace("&#x27;", "'").replace("\xa0", " ").replace("\u202f", " ")


def shown_button(widget: QWidget, text: str) -> QPushButton:
    """Premier bouton affiché qui porte ce texte."""
    return next(
        found
        for found in widget.findChildren(QPushButton)
        if found.text() == text and found.isVisibleTo(widget)
    )
