"""Convertit le bilan du jour réel vers le format attendu par le QML.

Seule source de vérité : `DailySummaryView` (déjà alimenté par les vraies
données via `HomeWindow(summary_provider=...)`, voir `main.py`). Ce module
se contente de le mettre en forme pour `AccueilContent.qml` — jamais de
donnée inventée ni dupliquée depuis une autre source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shared.launcher.time_format import SURVEILLANCE_START_HOUR, bar_tooltip, format_hour_label
from shared.ui_theme.theme import Theme

if TYPE_CHECKING:
    # Import différé (uniquement pour les annotations de type) : `home_window.py`
    # importe `build_home_payload` de ce module, un import direct ici créerait
    # une dépendance circulaire à l'exécution.
    from shared.launcher.home_window import DailySummaryView


def build_home_payload(summary: DailySummaryView, theme: Theme) -> dict[str, object]:
    """Construit le dictionnaire `home` lu par `AccueilContent.qml`.

    Args:
        summary: Bilan du jour courant (réel ou gabarit).
        theme: Thème actif, pour résoudre les couleurs par rang/nature.

    Returns:
        Un dictionnaire JSON-compatible, prêt pour
        `QQuickWidget.setInitialProperties({"home": ...})`.
    """
    productive_colors = (theme.teal, theme.teal_light, theme.teal_pale)
    distraction_colors = (theme.amber, theme.amber_light, theme.amber_lighter)
    return {
        "summary": {
            "focusPercent": summary.focus_percent,
            "focusedTime": summary.focused_time_label,
            "distractedTime": summary.distracted_time_label,
            "pomodoroCycle": summary.pomodoro_cycle,
            "pomodoroTotal": summary.pomodoro_total,
            "minutesToBreak": summary.minutes_to_break,
        },
        "hours": [
            {
                "label": format_hour_label(SURVEILLANCE_START_HOUR + index),
                "value": value,
                "tone": tone,
                "tip": bar_tooltip(
                    format_hour_label(SURVEILLANCE_START_HOUR + index), tone, duration
                ),
            }
            for index, (value, tone, duration) in enumerate(summary.hourly_bars)
        ],
        "productiveApps": _app_rows(summary.productive_apps, productive_colors),
        "distractions": _app_rows(summary.distractions, distraction_colors),
        "distractionCount": summary.distraction_count,
    }


def _app_rows(
    apps: tuple[tuple[str, str, float], ...], colors: tuple[str, str, str]
) -> list[dict[str, object]]:
    """Associe chaque application à la couleur de son rang (voir le module).

    Args:
        apps: Lignes `(nom, durée formatée, part 0..1)`.
        colors: Couleurs à appliquer par position (1ère, 2e, 3e ligne).

    Returns:
        Les lignes au format attendu par `AppsCard.qml` (`name`/`time`/`share`/`color`).
    """
    return [
        {"name": name, "time": time_label, "share": share, "color": color}
        for (name, time_label, share), color in zip(apps, colors, strict=False)
    ]
