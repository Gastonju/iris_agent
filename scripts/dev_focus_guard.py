"""Lance Focus Guard seul, pour vérification manuelle en développement.

Usage :
    python scripts/dev_focus_guard.py
    python scripts/dev_focus_guard.py --pomodoro
    python scripts/dev_focus_guard.py --pomodoro --fast   # Pomodoro 20s/10s/15s, alertes à 10s
    python scripts/dev_focus_guard.py --deep-work
    python scripts/dev_focus_guard.py --fast --fast-seconds 5
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.focus_guard.detector import DistractionAlert, build_alert_message  # noqa: E402
from modules.focus_guard.dev_fast_mode import apply_fast_test_overrides  # noqa: E402
from modules.focus_guard.focus_guard import build_focus_guard  # noqa: E402
from modules.focus_guard.mode import FocusMode  # noqa: E402
from modules.focus_guard.pomodoro import PomodoroPhase, build_phase_change_message  # noqa: E402
from modules.focus_guard.widgets import (  # noqa: E402
    DistractionNotification,
    PomodoroPhaseNotification,
)
from modules.focus_guard.window_actions import (  # noqa: E402
    close_active_distraction,
    minimize_active_window,
)

logger = logging.getLogger(__name__)


def main() -> None:
    """Démarre Focus Guard dans une boucle Qt autonome (mode libre par défaut)."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--pomodoro", action="store_true", help="Démarre directement en mode Pomodoro."
    )
    mode_group.add_argument(
        "--deep-work", action="store_true", help="Démarre directement en mode Deep Work."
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
        apply_fast_test_overrides(args.fast_seconds)

    app = QApplication(sys.argv)
    guard = build_focus_guard()

    # Référence gardée en vie tant que la popup est affichée (sinon PySide6 la
    # détruit dès la fin de ce callback, avant que l'utilisateur ne la voie).
    popups: list[DistractionNotification] = []

    def _on_alert(alert: DistractionAlert) -> None:
        title, phrase = build_alert_message(alert.app_label, alert.site_scope, alert.level)
        popup = DistractionNotification(
            f"{title}\n{phrase}",
            activity_label=alert.app_label,
            site_scope=alert.site_scope,
        )
        popup.acknowledged.connect(lambda: popups.remove(popup))
        popup.close_requested.connect(close_active_distraction)
        popup.minimize_requested.connect(minimize_active_window)
        popup.snooze_requested.connect(guard.snooze_alerts_for)
        popup.show()
        popups.append(popup)

    guard.alert_triggered.connect(_on_alert)

    pomodoro_popups: list[PomodoroPhaseNotification] = []

    def _on_phase_changed(phase: PomodoroPhase) -> None:
        message = build_phase_change_message(phase, guard.pomodoro_remaining_s())
        popup = PomodoroPhaseNotification(message)
        popup.acknowledged.connect(lambda: pomodoro_popups.remove(popup))
        popup.show()
        pomodoro_popups.append(popup)

    guard.pomodoro_phase_changed.connect(_on_phase_changed)
    guard.set_surveillance_override(True)
    if args.pomodoro:
        guard.set_mode(FocusMode.POMODORO)
    elif args.deep_work:
        guard.set_mode(FocusMode.DEEP_WORK)
    guard.start()

    logger.info("Focus Guard démarré (mode %s).", guard.mode.value)
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
