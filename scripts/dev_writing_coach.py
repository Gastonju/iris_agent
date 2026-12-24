"""Lance Writing Coach et Email Coach seuls, pour l'essayer dans ses propres applications.

Usage :
    python scripts/build_language_tool.py     (une seule fois)
    python scripts/dev_writing_coach.py

Attendre « Correcteur prêt », puis écrire dans un mail, une messagerie ou un
document. Mêmes réglages, même thème et même accord pour l'IA que dans Iris.
Ctrl+C dans le terminal pour arrêter.
"""

from __future__ import annotations

import logging
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.email_coach.email_coach import EmailCoach  # noqa: E402
from modules.writing_coach.writing_coach import WritingCoach  # noqa: E402
from shared.app_settings import SettingsStore  # noqa: E402
from shared.appearance import restore_appearance  # noqa: E402
from shared.iris_memory.adapters.sqlite_consent_repository import (  # noqa: E402
    SqliteConsentRepository,
)
from shared.iris_memory.use_cases.manage_consent import ConsentManager  # noqa: E402

_CTRL_C_CHECK_MS = 300


def main() -> None:
    """Démarre les deux modules."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    settings = SettingsStore()
    restore_appearance(settings)
    coach = WritingCoach(
        settings,
        ConsentManager(SqliteConsentRepository()),
        create_mail_check=EmailCoach(settings).create_check,
    )
    app.aboutToQuit.connect(coach.stop)
    coach.start()
    # Qt ne rend la main à Python, donc à Ctrl+C, que si un minuteur tourne.
    signal.signal(signal.SIGINT, lambda *_args: app.quit())
    ctrl_c_timer = QTimer()
    ctrl_c_timer.timeout.connect(lambda: None)
    ctrl_c_timer.start(_CTRL_C_CHECK_MS)
    logging.getLogger(__name__).info("Démarrage du correcteur, environ 30 secondes…")
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Bavard, et sans intérêt pour l'essai.
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    main()
