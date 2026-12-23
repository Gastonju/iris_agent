"""Lance l'écran d'accueil seul, pour vérification visuelle en développement.

Usage :
    python scripts/dev_home_window.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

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
    # Sans icône système ici (contrairement à `main.py`), "Réduire dans la
    # barre des tâches à la fermeture" n'a aucun moyen de rouvrir ou quitter
    # la fenêtre une fois masquée — fermer la croix la cache indéfiniment,
    # et le processus ne rend jamais la main (retour de Gaston, 2026-12-17 :
    # "le terminal bug" en quittant).
    window = HomeWindow(minimize_to_tray_on_close=False)
    # `showMaximized()` seul (sans `show()` avant) ne mémorise jamais la
    # géométrie "normale" de la fenêtre : Qt restaurerait alors vers la
    # taille plein écran elle-même, et le bouton central de la barre de
    # titre ne rétrécirait plus jamais la fenêtre après le premier agrandissement.
    window.show()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
