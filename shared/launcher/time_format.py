"""Mise en forme des heures et info-bulles horaires.

Partagé par `home_window.py` (widgets Qt de l'écran "Bilan") et
`qml_data_adapter.py` (Accueil en QML) — extrait ici pour que les deux
puissent l'utiliser sans dépendance circulaire entre eux.
"""

from __future__ import annotations

from shared.i18n import tr, translator

SURVEILLANCE_START_HOUR = 9
SURVEILLANCE_END_HOUR = 20


def format_hour_label(hour: int) -> str:
    """Formate une heure selon la langue courante (`"9h"` / `"9am"`)."""
    if translator.language == "en":
        period = "am" if hour < 12 else "pm"
        hour12 = hour % 12 or 12
        return f"{hour12}{period}"
    return f"{hour}h"


def bar_tooltip(label: str, kind: str, duration: str) -> str:
    """Texte d'info-bulle d'une barre horaire/journalière (ex. "Dimanche : 31 min concentré").

    Args:
        label: Repère affiché avant les deux-points (jour complet ou heure).
        kind: Même vocabulaire que `DailySummaryView.hourly_bars`/`RangeSummaryView.day_bars`.
        duration: Durée déjà formatée (ex. "41 min", "2 h 58").

    Returns:
        Le texte complet de l'info-bulle.
    """
    if kind == "empty":
        return f"{label} : {tr('Aucune activité')}"
    suffix = tr("distrait") if kind == "distracted" else tr("concentré")
    return f"{label} : {duration} {suffix}"
