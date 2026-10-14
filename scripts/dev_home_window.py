"""Lance l'écran d'accueil seul, pour vérification visuelle en développement.

Usage :
    python scripts/dev_home_window.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from shared.launcher.home_window import HomeWindow  # noqa: E402


def main() -> None:
    """Affiche la fenêtre d'accueil dans une boucle Qt autonome."""
    app = QApplication(sys.argv)
    # Le style natif "windowsvista" (par défaut sur Windows) ignore parfois
    # border-radius/border définis en feuille de style Qt (coins qui
    # restent carrés malgré la QSS). "Fusion" est le style Qt qui respecte
    # fidèlement la feuille de style — indispensable vu à quel point cette
    # interface dépend de QSS personnalisée (cartes, pilules, pastilles...).
    app.setStyle("Fusion")
    window = HomeWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
