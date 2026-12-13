"""Lance Focus Guard seul, pour vérification manuelle en développement.

Usage :
    python scripts/dev_focus_guard.py
    python scripts/dev_focus_guard.py --pomodoro
    python scripts/dev_focus_guard.py --pomodoro --fast   # Pomodoro 20s/10s/15s, alertes à 10s
    python scripts/dev_focus_guard.py --fast --fast-seconds 5
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from modules.focus_guard import constants, pomodoro  # noqa: E402
from modules.focus_guard.focus_guard import build_focus_guard  # noqa: E402
from modules.focus_guard.mode import FocusMode  # noqa: E402
from modules.focus_guard.widgets import DistractionNotification  # noqa: E402
from modules.focus_guard.window_actions import (  # noqa: E402
    close_active_distraction,
    minimize_active_window,
)

logger = logging.getLogger(__name__)


def _apply_fast_test_overrides(seconds: int) -> None:
    """Raccourcit Pomodoro/seuils d'alerte pour tester un cycle complet en quelques minutes.

    Ne modifie jamais `constants.py` sur le disque — patch en mémoire valable
    uniquement pour ce process, `main.py` garde les vraies durées (25 min de
    travail, etc.) même si ce script a tourné juste avant.

    Args:
        seconds: Durée de base ("20" -> Pomodoro 20s/10s/15s, seuil d'alerte
            et cooldown à `seconds`, reprise productive à `seconds / 2`).
    """
    constants.DISTRACTION_THRESHOLD_POMODORO_S = seconds
    constants.DISTRACTION_THRESHOLD_FREE_S = seconds
    constants.ALERT_COOLDOWN_S = seconds
    constants.DISTRACTION_RECOVERY_S = max(1, seconds // 2)
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.WORK] = seconds
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.SHORT_BREAK] = max(1, seconds // 2)
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.LONG_BREAK] = seconds
    logger.info(
        "Mode test rapide activé : Pomodoro %ss travail, seuil/cooldown d'alerte %ss.",
        seconds,
        seconds,
    )


def main() -> None:
    """Démarre Focus Guard dans une boucle Qt autonome (mode libre par défaut)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pomodoro", action="store_true", help="Démarre directement en mode Pomodoro."
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Raccourcit Pomodoro et seuils d'alerte pour tester vite (voir --fast-seconds).",
    )
    parser.add_argument(
        "--fast-seconds",
        type=int,
        default=20,
        help="Durée de base en mode --fast (défaut : 20s).",
    )
    args = parser.parse_args()

    if args.fast:
        _apply_fast_test_overrides(args.fast_seconds)

    app = QApplication(sys.argv)
    guard = build_focus_guard()

    # Référence gardée en vie tant que la popup est affichée (sinon PyQt6 la
    # détruit dès la fin de ce callback, avant que l'utilisateur ne la voie).
    popups: list[DistractionNotification] = []

    def _on_alert(message: str) -> None:
        popup = DistractionNotification(message)
        popup.acknowledged.connect(lambda: popups.remove(popup))
        popup.close_requested.connect(close_active_distraction)
        popup.minimize_requested.connect(minimize_active_window)
        popup.show()
        popups.append(popup)

    guard.alert_triggered.connect(_on_alert)
    guard.set_manual_override(enabled=True)
    if args.pomodoro:
        guard.set_mode(FocusMode.POMODORO)
    guard.start()

    logger.info("Focus Guard démarré (mode %s).", guard.mode.value)
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
