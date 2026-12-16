"""Lance la présentation (onboarding) seule, pour vérification visuelle en développement.

Usage :
    python scripts/dev_onboarding_wizard.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from shared.launcher.onboarding_wizard import OnboardingWizard  # noqa: E402

logger = logging.getLogger(__name__)


def main() -> None:
    """Affiche la présentation dans une boucle Qt autonome."""
    app = QApplication(sys.argv)
    # Voir `scripts/dev_home_window.py` : le style natif Windows ignore
    # parfois le QSS (border-radius/border) dont dépend toute cette UI.
    app.setStyle("Fusion")
    wizard = OnboardingWizard()
    wizard.completed.connect(lambda: logger.info("completed émis — la présentation s'est fermée."))
    wizard.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
