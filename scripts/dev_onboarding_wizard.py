"""Lance la présentation (onboarding) seule, pour vérification visuelle en développement.

Usage :
    python scripts/dev_onboarding_wizard.py
    python scripts/dev_onboarding_wizard.py --lang en
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.focus_guard.constants import WORK_HOURS_END_H, WORK_HOURS_START_H  # noqa: E402
from shared.i18n import translator  # noqa: E402
from shared.launcher.onboarding_wizard import OnboardingWizard  # noqa: E402

logger = logging.getLogger(__name__)


def main() -> None:
    """Affiche la présentation dans une boucle Qt autonome."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lang", choices=["fr", "en"], default="fr", help="Langue d'interface (défaut : fr)."
    )
    args = parser.parse_args()

    app = QApplication(sys.argv)
    # Voir `scripts/dev_home_window.py` : le style natif Windows ignore
    # parfois le QSS (border-radius/border) dont dépend toute cette UI.
    app.setStyle("Fusion")
    translator.set_language(args.lang)
    wizard = OnboardingWizard(office_hours=(WORK_HOURS_START_H, WORK_HOURS_END_H))
    wizard.completed.connect(lambda: logger.info("completed émis — la présentation s'est fermée."))
    wizard.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
