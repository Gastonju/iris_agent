"""Lance l'Aide à la lecture seule, avec la vraie IA.

Usage :
    python scripts/dev_article_reader.py

Sélectionner du texte dans une autre fenêtre, ou ouvrir un article web ou un PDF et
cliquer sur la fleur d'Iris en bas à droite. Chaque résumé ou explication envoie le texte à Groq
avec la clé du trousseau, après un premier accord demandé dans le panneau.
Le thème et la langue sont ceux des Réglages d'Iris, relus chaque seconde : les
changer dans l'app change aussi ce qui est affiché ici. Rien ne s'affiche si le
module est éteint dans Iris. Fermer Iris avant, sinon tout apparaît en double.
Ctrl+C pour arrêter.
"""

from __future__ import annotations

import logging
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.article_reader.article_reader import ArticleReader  # noqa: E402
from modules.focus_guard.window_watcher import get_active_window  # noqa: E402
from shared.app_settings import SettingsStore  # noqa: E402
from shared.i18n.translator import translator  # noqa: E402
from shared.iris_memory.adapters.sqlite_consent_repository import (  # noqa: E402
    SqliteConsentRepository,
)
from shared.iris_memory.use_cases.manage_consent import ConsentManager  # noqa: E402
from shared.page_corner.page_corner import PageCorner
from shared.text_selection.assistant import SelectionAssistant  # noqa: E402
from shared.ui_theme.theme import theme_manager  # noqa: E402

_SETTINGS_CHECK_MS = 1000


def main() -> None:
    """Démarre la barre de sélection, le bouton des PDF et le panneau."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    reader = ArticleReader(
        SettingsStore(),
        SelectionAssistant(get_active_window),
        ConsentManager(SqliteConsentRepository()),
        PageCorner(app),
    )
    app.aboutToQuit.connect(reader.stop)
    reader.start()
    _follow_app_appearance()
    # Ce minuteur rend aussi la main à Python, sans quoi Ctrl+C serait ignoré.
    settings_timer = QTimer()
    settings_timer.timeout.connect(_follow_app_appearance)
    settings_timer.start(_SETTINGS_CHECK_MS)
    signal.signal(signal.SIGINT, lambda *_args: app.quit())
    logging.getLogger(__name__).info("Aide à la lecture prête. Ctrl+C pour arrêter.")
    sys.exit(app.exec())


def _follow_app_appearance() -> None:
    settings = SettingsStore()
    theme_manager.set_theme(str(settings.get("theme")))
    translator.set_language(str(settings.get("language")))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Bavards, et sans intérêt pour l'essai.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    main()
