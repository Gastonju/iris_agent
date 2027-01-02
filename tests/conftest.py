"""Fixtures pytest partagées.

`qt_app` est scopée à la session (et non au module) : les widgets Qt,
mais aussi les `QObject` globaux comme `theme_manager`/`translator`
(`shared/ui_theme/theme.py`, `shared/i18n/translator.py`), restent valides
tant qu'une `QApplication` existe. Une fixture scopée au module serait
détruite entre deux fichiers de test et invaliderait ces singletons.

`fake_xlib` vit ici (pas dans `tests/_fake_xlib.py`, qui ne contient que les
classes factices) : une fixture définie dans `conftest.py` est disponible
dans tout `tests/` sans import — l'importer explicitement dans un fichier
de test ferait croire à `ruff` (F811) que chaque paramètre `fake_xlib`
« redéfinit » l'import.

`isolated_autostart` vit ici pour la même raison, partagée entre
`test_app_autostart.py` (registre Windows simulé, assertions sur son
contenu) et `test_onboarding_wizard.py` (écran "C'est prêt", qui appelle les
mêmes fonctions de module) — jamais dupliquée entre les deux (DRY).

`_close_zombie_home_windows` (autouse) existe à cause d'un crash rare
(`access violation`) observé pendant la suite complète : `HomeWindow`
se connecte à `theme_manager.theme_changed`/`translator.language_changed`
(globaux, durée de vie = tout le process) sans jamais se déconnecter. Qt
garde donc en vie indéfiniment toute `HomeWindow` créée dans un test, même
après la fin de ce test — elle reçoit encore les changements de thème/langue
des tests suivants et reconstruit son arbre de widgets (dont ses
`QQuickWidget` QML) en pleine suite, ce qui a fait planter PySide une fois.
Voir `.claude/registry.md` (Blocages, "Crash rare").
"""

from __future__ import annotations

import gc
import re
import socket
import sys
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from modules.autonomous_actions.adapters import icloud_contacts
from modules.finance_tracker import bank_connection
from modules.finance_tracker.adapters import bank_key, ledger_file
from modules.portfolio import claude_link, data_sources, methods
from modules.portfolio.adapters import holdings_file, mcp_client, own_reports_file
from modules.tutor import course
from modules.writing_coach.ai_review import Improve
from modules.writing_coach.writing_coach import WritingCoach
from shared import (
    ai_client,
    figure_explainer,
    pdf_answers,
    pdf_program,
    web_figures,
    web_file,
)
from shared.accounts import provider
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.home_window import HomeWindow
from shared.module_status import ModuleStatus
from shared.pdf_text import scanned_pages
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.security import sealed_file, sealed_text
from shared.ui_theme.theme import DEFAULT_THEME_NAME, theme_manager
from shared.voice import ear, microphone
from tests._fake_xlib import FakeXlibState, build_fake_xlib_modules
from tests._holdings import FakeVault
from tests._writing_coach_scene import FakeSession, MakeCoach, never_ask


@pytest.fixture(autouse=True)
def _no_real_relay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Aucun test n'appelle le vrai relais de l'IA, même quand son adresse est sur ce PC."""
    monkeypatch.setattr(ai_client, "_RELAY_FILE", tmp_path / "no_relay.txt")


@pytest.fixture(autouse=True)
def _no_real_account(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Aucun test ne parle à Google ou Outlook, même quand Iris y est connectée sur ce PC."""
    monkeypatch.setattr(provider, "_IDENTITY_FILE", tmp_path / "no_identity.json")


@pytest.fixture(autouse=True)
def _no_real_apple_login(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test ne lit ni ne change l'accès iCloud rangé dans le trousseau de ce PC."""
    vault = FakeVault()
    monkeypatch.setattr(icloud_contacts, "get_long_secret", vault.read)
    monkeypatch.setattr(icloud_contacts, "set_long_secret", vault.write)
    monkeypatch.setattr(icloud_contacts, "delete_long_secret", vault.delete)


@pytest.fixture(autouse=True)
def _no_real_portfolio(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Aucun test ne lit ni ne change le portefeuille et les plug-ins de ce PC, ni leurs clés."""
    for module in (holdings_file, claude_link, data_sources, methods, own_reports_file):
        monkeypatch.setattr(module, "portfolio_dir", lambda: tmp_path / "holdings")
    for keeper in (sealed_file, data_sources):
        monkeypatch.setattr(keeper, "SystemVault", FakeVault)
    consents = tmp_path / "linked_app.db"
    monkeypatch.setattr(
        claude_link, "SqliteConsentRepository", lambda: SqliteConsentRepository(consents)
    )


@pytest.fixture(autouse=True)
def _no_real_ledger(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Aucun test ne lit ni ne change les comptes de ce PC, la clé de sa banque ou son accord.

    La clé qui les chiffre : voir `_no_real_portfolio`.
    """
    monkeypatch.setattr(ledger_file, "finance_dir", lambda: tmp_path / "finance")
    vault = FakeVault()
    monkeypatch.setattr(bank_key, "get_long_secret", vault.read)
    monkeypatch.setattr(bank_key, "set_long_secret", vault.write)
    monkeypatch.setattr(bank_key, "delete_long_secret", vault.delete)
    consents = tmp_path / "bank_consents.db"
    monkeypatch.setattr(
        bank_connection, "SqliteConsentRepository", lambda: SqliteConsentRepository(consents)
    )


@pytest.fixture(autouse=True)
def sealing_vault(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    """Aucun test ne lit ni n'écrit dans le trousseau de ce PC la clé des textes chiffrés."""
    vault = FakeVault()
    monkeypatch.setattr(sealed_text, "get_long_secret", vault.read)
    monkeypatch.setattr(sealed_text, "set_long_secret", vault.write)
    return vault


@pytest.fixture(autouse=True)
def _no_real_picture_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Une page scannée reste vide : ce que lit Windows dépend des langues du PC."""
    monkeypatch.setattr(scanned_pages, "picture_reader", lambda: None)


@pytest.fixture(autouse=True)
def _pdf_read_here(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un PDF est lu dans le programme des tests : en lancer un autre prend une seconde.

    Le vrai petit programme a ses propres tests, dans `test_pdf_program.py`.
    """

    def run(question: bytes, _longest_s: float, cancelled: Event) -> bytes:
        reply = pdf_answers.answer(question)
        if cancelled.is_set():
            raise PdfError(PdfProblem.UNREADABLE)
        return reply

    monkeypatch.setattr(pdf_program, "_run", run)


@pytest.fixture(autouse=True)
def _no_real_look_at_figures(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test n'envoie d'image à l'IA, même avec une vraie clé dans le trousseau de ce PC."""

    def ask(*_: object, **__: object) -> dict[str, Any]:
        raise AiError(AiProblem.NO_KEY)

    monkeypatch.setattr(figure_explainer, "ask_ai", ask)


@pytest.fixture(autouse=True)
def _no_real_ear(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Un test commence sans l'oreille d'Iris, même quand elle est installée sur ce PC."""
    monkeypatch.setattr(ear, "ear_dir", lambda: tmp_path / "ear")


@pytest.fixture(autouse=True)
def _no_real_microphone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test n'ouvre le micro de ce PC."""
    monkeypatch.setattr(microphone, "_default_microphone", lambda: None)


@pytest.fixture(autouse=True)
def _no_real_link(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test n'ouvre le navigateur, l'appli de mail ou un dossier sur ce PC."""
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda _url: False)


@pytest.fixture(autouse=True)
def _no_real_web_site(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test ne va chercher un fichier sur un vrai site."""

    def connect() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404)))

    monkeypatch.setattr(web_file, "_client", connect)
    monkeypatch.setattr(mcp_client, "_client", connect)
    monkeypatch.setattr(web_file, "is_public", lambda _: True)
    web_figures.web_figures.cache_clear()
    course._web_pdf.cache_clear()


@pytest.fixture(autouse=True)
def _no_real_site(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test ne va sur Internet : il s'arrête net au lieu d'y attendre une réponse."""
    resolve = socket.getaddrinfo

    def resolve_here(host: str | None, *others: Any, **options: Any) -> Any:
        # Une adresse déjà en chiffres ne demande rien à personne.
        if host and host != "localhost" and not re.fullmatch(r"[\d.]+|[\da-fA-F:.]*:.*", host):
            raise AssertionError(f"ce test lit un vrai site : {host}")
        return resolve(host, *others, **options)

    monkeypatch.setattr(socket, "getaddrinfo", resolve_here)


@pytest.fixture(scope="session")
def qt_app() -> QApplication:
    """Fournit une instance `QApplication` unique pour toute la session de tests."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])


@pytest.fixture(scope="session", autouse=True)
def _no_cleaning_from_another_thread() -> Iterator[None]:
    """Python ne ramasse plus de lui-même les objets que les tests abandonnent.

    Il le ferait depuis n'importe quel fil. Détruit hors du fil de Qt, un objet laisse son minuteur
    inscrit, et Qt plante en le réveillant. Le ménage se fait à la fin de chaque fichier.
    """
    gc.disable()
    yield
    gc.enable()


@pytest.fixture(scope="module", autouse=True)
def _throw_qt_objects_away() -> Iterator[None]:
    """Jette, sur le fil de Qt, les objets que les tests d'un fichier ont abandonnés."""
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def _close_zombie_home_windows() -> Iterator[None]:
    """Détruit après chaque test toute `HomeWindow` encore ouverte.

    Sans ceci, une `HomeWindow` créée dans un test reste indéfiniment en vie
    (voir le docstring du module) et peut se reconstruire en pleine suite au
    passage d'un test sans rapport, ce qui a provoqué un crash PySide rare.
    """
    yield
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    # Gardés jusqu'à la fin : un bouton retient parfois seul la page qui le contient. Le détruire
    # détruirait alors cette page, donc lui-même une seconde fois, et Qt planterait.
    windows = app.topLevelWidgets()
    for widget in windows:
        if not isinstance(widget, HomeWindow):
            continue
        try:
            theme_manager.theme_changed.disconnect(widget._on_theme_changed)
        except (RuntimeError, TypeError):
            pass
        try:
            translator.language_changed.disconnect(widget._on_language_changed)
        except (RuntimeError, TypeError):
            pass
        widget.hide()
        widget.deleteLater()
    app.processEvents()
    # `processEvents()` seul ne suffit pas : les événements `DeferredDelete`
    # (posés par `deleteLater()`) ne sont livrés qu'au niveau de récursion 0
    # de la boucle d'événements, qu'aucun `app.exec()` ne tourne ici — sans
    # cet appel explicite, la `HomeWindow` reste vivante malgré `deleteLater()`.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def make_coach(qt_app: QApplication, tmp_path: Path) -> Iterator[MakeCoach]:
    """Construit des `WritingCoach` sans fil ni correcteur, réglages dans `tmp_path`.

    Les coachs d'un même test partagent leurs réglages, comme deux lancements d'Iris.
    """
    made: list[WritingCoach] = []

    def _make(*, ai_allowed: bool | None, improve_text: Improve = never_ask) -> WritingCoach:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        if ai_allowed is not None:
            consents.set_consent(ConsentFeature.CLOUD_WRITING, granted=ai_allowed)
        settings = SettingsStore(tmp_path / "settings.json")
        coach = WritingCoach(
            settings, consents, create_reader=lambda: None, improve_text=improve_text
        )
        coach._session = FakeSession()  # type: ignore[assignment]
        coach._status = ModuleStatus.RUNNING
        made.append(coach)
        return coach

    yield _make
    for coach in made:
        coach.stop()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


@pytest.fixture
def fake_xlib(monkeypatch: pytest.MonkeyPatch) -> FakeXlibState:
    """Injecte un `Xlib` factice dans `sys.modules`, pour les imports différés du code testé.

    `python-xlib` n'est pas installé sur cette machine de dev (marqué
    `sys_platform == "linux"` dans `requirements.txt`) : voir
    `tests/_fake_xlib.py` pour le détail des classes factices.
    """
    state = FakeXlibState()
    for module_name, fake_module in build_fake_xlib_modules(state).items():
        monkeypatch.setitem(sys.modules, module_name, fake_module)
    return state


class _FakeRegistryKey:
    """Remplace le handle de clé retourné par `winreg.OpenKey` (context manager)."""

    def __enter__(self) -> _FakeRegistryKey:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


@pytest.fixture
def isolated_autostart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Isole `shared/app_autostart.py` du vrai système (jamais le vrai registre Windows/XDG Linux).

    macOS n'a besoin d'aucune isolation : sa passerelle (`_MacAutostartGateway`)
    est déjà un no-op volontaire, voir `shared/app_autostart.py`.

    Returns:
        Le registre Windows simulé (`{nom_valeur: valeur}`), pour les
        assertions de `test_app_autostart.py`. Dictionnaire vide sur les
        autres OS (pas d'équivalent en mémoire pour un fichier XDG).
    """
    if sys.platform == "win32":
        import winreg

        store: dict[str, Any] = {}

        def fake_open_key(
            hkey: object, subkey: str, reserved: int = 0, access: int = 0
        ) -> _FakeRegistryKey:
            del hkey, subkey, reserved, access
            return _FakeRegistryKey()

        def fake_query_value_ex(key: _FakeRegistryKey, value_name: str) -> tuple[Any, int]:
            del key
            if value_name not in store:
                raise FileNotFoundError
            return store[value_name], winreg.REG_SZ

        def fake_set_value_ex(
            key: _FakeRegistryKey, value_name: str, reserved: int, value_type: int, value: Any
        ) -> None:
            del key, reserved, value_type
            store[value_name] = value

        def fake_delete_value(key: _FakeRegistryKey, value_name: str) -> None:
            del key
            if value_name not in store:
                raise FileNotFoundError
            del store[value_name]

        monkeypatch.setattr(winreg, "OpenKey", fake_open_key)
        monkeypatch.setattr(winreg, "QueryValueEx", fake_query_value_ex)
        monkeypatch.setattr(winreg, "SetValueEx", fake_set_value_ex)
        monkeypatch.setattr(winreg, "DeleteValue", fake_delete_value)
        return store
    if sys.platform.startswith("linux"):
        from shared import app_autostart

        monkeypatch.setattr(app_autostart, "_LINUX_AUTOSTART_DIR", tmp_path / "autostart")
    return {}
