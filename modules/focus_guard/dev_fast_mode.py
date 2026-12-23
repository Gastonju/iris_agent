"""Raccourcit les délais de Focus Guard pour les tests manuels — jamais pour la prod.

Patch en mémoire du process courant uniquement (jamais écrit sur disque) :
utilisé par `main.py --fast` et `scripts/dev_focus_guard.py --fast`, pour ne
pas dupliquer cette logique entre les deux (DRY).
"""

from __future__ import annotations

import logging

from modules.focus_guard import constants, pomodoro

logger = logging.getLogger(__name__)


def apply_fast_test_overrides(seconds: int) -> None:
    """Raccourcit Pomodoro/seuils d'alerte pour tester un cycle complet en quelques minutes.

    Args:
        seconds: Durée de base ("20" -> Pomodoro 20s/10s/20s, seuil d'alerte
            Libre et cooldown à `seconds`, seuil Pomodoro à un cinquième de la
            session comme en usage normal (4 s), reprise productive à
            `seconds / 2`, rappel de pause à `seconds` de travail continu —
            mais rappel désactivé pendant le Pomodoro, voir
            `FocusGuard._maybe_trigger_break_reminder`, donc tester en mode
            Libre ou Deep Work). Le seuil Deep Work
            (`DISTRACTION_THRESHOLD_DEEP_WORK_S`) n'est déjà que de
            quelques secondes — rien à raccourcir.
    """
    constants.DISTRACTION_THRESHOLD_POMODORO_S = seconds
    constants.DISTRACTION_THRESHOLD_FREE_S = seconds
    constants.ALERT_COOLDOWN_S = seconds
    constants.DISTRACTION_RECOVERY_S = max(1, seconds // 2)
    constants.BREAK_REMINDER_INTERVAL_S = seconds
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.WORK] = seconds
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.SHORT_BREAK] = max(1, seconds // 2)
    pomodoro._PHASE_DURATIONS_S[pomodoro.PomodoroPhase.LONG_BREAK] = seconds
    logger.info(
        "Mode test rapide activé : Pomodoro %ss travail, seuil Libre/cooldown d'alerte %ss.",
        seconds,
        seconds,
    )
