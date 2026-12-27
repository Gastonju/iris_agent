"""Vrai module Portfolio, avec une édition de la tâche de nuit déjà reçue, et ce qu'il affiche."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import QLabel, QMenu, QPushButton, QWidget

from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.holdings_file import HoldingsFile, NotesFile
from modules.portfolio.adapters.securities_feed import SecuritiesFeed
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.claude_link import ClaudeLink, LinkPermissions
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.data_sources import DataSources
from modules.portfolio.holdings import Holdings
from modules.portfolio.methods import Methods
from modules.portfolio.notes import Notes
from modules.portfolio.own_reports import OwnReports
from modules.portfolio.plugins import Plugins
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.security_catalog import SecurityCatalog
from shared.app_settings import SettingsStore
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.web_file import WebFile
from tests._holdings import FakeVault
from tests._statements import TODAY


def plugins_in(folder: Path, vault: FakeVault | None = None) -> Plugins:
    """Des plug-ins gardés dans ce dossier, dont les travaux lents se font tout de suite."""
    folder.mkdir(parents=True, exist_ok=True)
    consents = ConsentManager(SqliteConsentRepository(folder / "consents.db"))
    return Plugins(
        ClaudeLink(LinkPermissions(consents), folder, ("python", "iris_mcp.py")),
        Methods(folder, run=lambda work: work()),
        DataSources(folder, run=lambda work: work(), vault=vault or FakeVault()),
    )


def started_portfolio(
    folder: Path,
    files: Path | None,
    today: date = TODAY,
    vault: FakeVault | None = None,
    securities: Mapping[str, bytes] | None = None,
) -> Portfolio:
    """Démarre un module qui a déjà demandé la dernière édition.

    Args:
        folder: Dossier vide, pour ses copies et ses réglages.
        files: Édition en ligne, `None` si Internet ne répond pas.
        today: Date du jour.
        vault: Coffre où est la clé du portefeuille (un vide par défaut).
        securities: Liste des titres en ligne (voir `securities_edition`), aucune par défaut.
    """

    def download(address: str, max_bytes: int) -> WebFile | None:
        del max_bytes
        name = address.rpartition("/")[2]
        return None if files is None else WebFile(address, (files / name).read_bytes())

    def download_list(address: str, max_bytes: int) -> WebFile | None:
        del max_bytes
        content = (securities or {}).get(address.rpartition("/")[2])
        return None if content is None else WebFile(address, content)

    module = Portfolio(
        SettingsStore(folder / "settings.json"),
        SharedFeeds(folder / "shared", download),
        run=lambda work: work(),
        today=lambda: today,
        securities=SecurityCatalog(
            SecuritiesFeed(folder / "securities", download_list),
            run=lambda work: work(),
            today=lambda: today,
        ),
        holdings=Holdings(
            HoldingsFile(folder / "holdings", vault or FakeVault()),
            HoldingsFeeds(folder / "shared", download),
            run=lambda work: work(),
            today=lambda: today,
            notes=Notes(
                NotesFile(folder / "holdings", vault or FakeVault()),
                run=lambda work: work(),
                today=lambda: today,
            ),
        ),
        companies=CompanySheets(
            CompanyFeed(folder / "companies", download),
            run=lambda work: work(),
            today=lambda: today,
            own_reports=OwnReports(folder, run=lambda work: work(), today=lambda: today),
        ),
        plugins=plugins_in(folder, vault),
    )
    module.start()
    module._ask()
    return module


def shown_text(widget: QWidget) -> str:
    """Tout ce qui est affiché. L'ancien contenu d'une page disparaît au tour de boucle suivant."""
    return _plain(
        label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)
    )


def told_text(widget: QWidget) -> str:
    """Ce qui est affiché, puis ce que disent les « i », les bulles et les dessins."""
    around = [
        text
        for child in widget.findChildren(QWidget)
        if child.isVisibleTo(widget)
        for text in (child.accessibleName(), child.accessibleDescription(), child.toolTip())
        if text
    ]
    return "\n".join((shown_text(widget), _plain(around)))


def _plain(texts: Iterable[str]) -> str:
    """Le texte sans ses balises, avec des espaces ordinaires."""
    plain = re.sub(r"<[^>]+>", "", "\n".join(texts))
    return plain.replace("&#x27;", "'").replace("\xa0", " ").replace("\u202f", " ")


def shown_button(widget: QWidget, text: str) -> QPushButton:
    """Premier bouton affiché qui porte ce texte."""
    return next(
        found
        for found in widget.findChildren(QPushButton)
        if found.text() == text and found.isVisibleTo(widget)
    )


def pick(widget: QWidget, name: str, choice: str) -> None:
    """Prend un choix dans le bouton déroulant affiché qui porte ce nom accessible."""
    button = next(
        found
        for found in widget.findChildren(QPushButton)
        if found.accessibleName() == name and found.isVisibleTo(widget)
    )
    (menu,) = button.findChildren(QMenu)
    next(action for action in menu.actions() if action.text() == choice).trigger()
