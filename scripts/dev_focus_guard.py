"""Lance Focus Guard seul, pour vérification manuelle en développement.

Usage :
    python scripts/dev_focus_guard.py
    python scripts/dev_focus_guard.py --pomodoro
    python scripts/dev_focus_guard.py --pomodoro --fast   # Pomodoro 20s/10s/20s, alertes à 4s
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

from modules.focus_guard.dev_fast_mode import apply_fast_test_overrides  # noqa: E402
from modules.focus_guard.focus_guard import build_focus_guard  # noqa: E402
from modules.focus_guard.mode import FocusMode  # noqa: E402
from modules.focus_guard.popups import PopupPresenter  # noqa: E402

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

    PopupPresenter(guard)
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
