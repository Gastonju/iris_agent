"""Convertit le bilan du jour réel vers le format attendu par le QML.

Seule source de vérité : `DailySummaryView` (déjà alimenté par les vraies
données via `HomeWindow(summary_provider=...)`, voir `main.py`). Ce module
se contente de le mettre en forme pour `AccueilContent.qml` — jamais de
donnée inventée ni dupliquée depuis une autre source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shared.i18n import tr
from shared.launcher.module_catalog import Plan, PlanSection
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


def build_catalog_payload(
    catalog: tuple[PlanSection, ...], current_plan: Plan, focused_time_label: str
) -> dict[str, object]:
    """Construit le dictionnaire `catalog` lu par `CatalogueSection.qml`.

    Args:
        catalog: Sections de plan (Free/Pro/Premium), voir `module_catalog.build_catalog()`.
        current_plan: Plan actuellement souscrit, pour le compteur "inclus dans ton plan".
        focused_time_label: Temps concentré du jour déjà formaté (ex. "3 h 48"),
            affiché sur la tuile du module actif — même source que
            `build_home_payload`, jamais recalculé ici (DRY).

    Returns:
        Un dictionnaire JSON-compatible, prêt pour la clé `catalog` du payload
        `home` passé à `AccueilContent.qml`.
    """
    total_modules = sum(len(section.modules) for section in catalog)
    included = next((len(s.modules) for s in catalog if s.plan is current_plan), 0)
    return {
        "totalLabel": tr("{total} modules · {included} inclus dans ton plan").format(
            total=total_modules, included=included
        ),
        "focusedTimeLabel": focused_time_label,
        "focusedSuffix": tr("concentré aujourd'hui"),
        "sections": [
            {
                "plan": section.plan.value.lower(),
                "subtitle": tr(section.subtitle),
                "countLabel": (
                    f"{len(section.modules)} "
                    f"{tr('module') if len(section.modules) == 1 else tr('modules')}"
                ),
                "modules": [
                    {
                        "name": module.name,
                        "tagline": tr(module.tagline),
                        "icon": module.icon,
                        "state": module.state.value,
                    }
                    for module in section.modules
                ],
            }
            for section in catalog
        ],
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
