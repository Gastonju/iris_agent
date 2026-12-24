"""Convertit le bilan du jour réel vers le format attendu par le QML.

Seule source de vérité : `DailySummaryView` (déjà alimenté par les vraies
données via `HomeWindow(summary_provider=...)`, voir `main.py`). Ce module
se contente de le mettre en forme pour `AccueilContent.qml` — jamais de
donnée inventée ni dupliquée depuis une autre source.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from shared.i18n import tr
from shared.launcher.module_catalog import Plan, PlanSection
from shared.launcher.time_format import bar_tooltip, format_hour_label
from shared.ui_theme.theme import Theme

if TYPE_CHECKING:
    # Import différé (uniquement pour les annotations de type) : `home_window.py`
    # importe `build_home_payload` de ce module, un import direct ici créerait
    # une dépendance circulaire à l'exécution.
    from shared.launcher.home_window import DailySummaryView

# Valeurs qui doivent rester synchronisées avec les membres de
# `modules.focus_guard.entities.event_log.EventKind` (`.value` de chacun) —
# `shared/launcher` ne dépend jamais de `modules/focus_guard` directement
# (Dependency Inversion) : `main.py` convertit dans le sens `EventKind -> str`.
EVENT_KIND_ALERT_SENT = "alert_sent"
EVENT_KIND_AI_CONFIRMED_DISTRACTING = "ai_confirmed_distracting"
EVENT_KIND_AI_CONFIRMED_PRODUCTIVE = "ai_confirmed_productive"
# Mêmes valeurs que `modules.focus_guard.pomodoro.PomodoroPhase`, même raison.
POMODORO_PHASE_IDLE = "idle"
POMODORO_PHASE_WORK = "work"
POMODORO_PHASE_FINISHED = "finished"


@dataclass(frozen=True)
class TileStatus:
    """Ce qu'affiche la tuile d'un module actif, textes déjà traduits."""

    # Interrupteur allumé.
    on: bool
    # Le module fonctionne vraiment (point vert).
    live: bool
    label: str
    metric: str = ""
    metric_label: str = ""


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
    pomodoro_title, pomodoro_hint = _pomodoro_texts(summary)
    # Le soir, les barres passent minuit : 22h, 23h, 0h, 1h...
    hour_labels = [
        format_hour_label((summary.first_hour + index) % 24)
        for index in range(len(summary.hourly_bars))
    ]
    return {
        "summary": {
            "focusPercent": summary.focus_percent,
            "focusedTime": summary.focused_time_label,
            "distractedTime": summary.distracted_time_label,
            "pomodoroTitle": pomodoro_title,
            "pomodoroHint": pomodoro_hint,
        },
        "hours": [
            {
                "label": label,
                "value": value,
                "tone": tone,
                "tip": bar_tooltip(label, tone, duration),
            }
            for label, (value, tone, duration) in zip(hour_labels, summary.hourly_bars, strict=True)
        ],
        "productiveApps": _app_rows(summary.productive_apps, productive_colors),
        "distractions": _app_rows(summary.distractions, distraction_colors),
        "distractionCount": summary.distraction_count,
    }


_NO_STATUS = TileStatus(on=False, live=False, label="")


def _tile_payload(status: TileStatus) -> dict[str, object]:
    return {
        "on": status.on,
        "live": status.live,
        "statusLabel": status.label,
        "metric": status.metric,
        "metricLabel": status.metric_label,
    }


def _pomodoro_texts(summary: DailySummaryView) -> tuple[str, str]:
    """Titre et sous-titre du bloc Pomodoro, selon la phase en cours."""
    if summary.pomodoro_phase == POMODORO_PHASE_IDLE:
        return tr("Pomodoro inactif"), tr("Choisis le mode Pomodoro pour lancer un cycle")
    if summary.pomodoro_phase == POMODORO_PHASE_FINISHED:
        return tr("Pomodoro terminé"), tr("Réponds en haut de l'écran : nouveau cycle ou arrêt ?")
    title = tr("Pomodoro · session {session} sur {total}").format(
        session=summary.pomodoro_session, total=summary.pomodoro_sessions_per_cycle
    )
    hint = (
        tr("Pause dans {minutes} min")
        if summary.pomodoro_phase == POMODORO_PHASE_WORK
        else tr("Reprise dans {minutes} min")
    ).format(minutes=summary.minutes_to_break)
    if summary.pomodoro_cycles > 1:
        cycle = tr("cycle {cycle} sur {total}").format(
            cycle=summary.pomodoro_cycle, total=summary.pomodoro_cycles
        )
        hint = f"{hint} · {cycle}"
    return title, hint


def build_catalog_payload(
    catalog: tuple[PlanSection, ...],
    current_plan: Plan,
    tiles: Mapping[str, TileStatus],
) -> dict[str, object]:
    """Construit le dictionnaire `catalog` lu par `CatalogueSection.qml`.

    Args:
        catalog: Sections de plan (Free/Pro/Premium), voir `module_catalog.build_catalog()`.
        current_plan: Plan actuellement souscrit, pour le compteur "inclus dans ton plan".
        tiles: État affiché par la tuile de chaque module actif, par clé de module.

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
                        "key": module.key,
                        "name": module.name,
                        "tagline": tr(module.tagline),
                        "icon": module.icon,
                        "state": module.state.value,
                        **_tile_payload(tiles.get(module.key, _NO_STATUS)),
                    }
                    for module in section.modules
                ],
            }
            for section in catalog
        ],
    }


def build_event_journal_payload(summary: DailySummaryView, theme: Theme) -> dict[str, object]:
    """Construit le dictionnaire lu par `EventJournal.qml` (carte "Journal du jour").

    Args:
        summary: Bilan du jour courant (réel ou gabarit) — seule
            "Aujourd'hui" affiche cette carte, voir `HomeWindow._build_overview_screen`.
        theme: Thème actif, pour résoudre la couleur de puce par nature d'événement.

    Returns:
        Un dictionnaire JSON-compatible, prêt pour
        `QQuickWidget.setInitialProperties`.
    """
    return {
        "titleText": tr("Journal du jour"),
        "emptyLabel": tr("Aucun événement aujourd'hui."),
        "events": [
            _event_row(theme, moment, kind, label) for moment, kind, label in summary.events
        ],
    }


def _event_row(theme: Theme, moment: str, kind: str, label: str) -> dict[str, object]:
    """Associe une ligne du journal à son texte et à la couleur de sa puce.

    Args:
        theme: Thème actif.
        moment: Heure affichée (ex. "14:32").
        kind: Une des constantes `EVENT_KIND_*`.
        label: Intitulé de fenêtre réel (titre d'onglet/vidéo) — longueur non
            bornée, tronquée à l'affichage par `EventJournal.qml` (`elide`),
            jamais ici.

    Returns:
        Les champs attendus par le délégué de `EventJournal.qml`.
    """
    kind_label, dot_color = _event_kind_presentation(theme, kind)
    return {"time": moment, "kindLabel": kind_label, "dotColor": dot_color, "appLabel": label}


def _event_kind_presentation(theme: Theme, kind: str) -> tuple[str, str]:
    """Texte affiché + couleur de puce pour une nature d'événement du journal.

    Args:
        theme: Thème actif.
        kind: Une des constantes `EVENT_KIND_*`.

    Returns:
        Le couple `(texte, couleur de puce)`.
    """
    if kind == EVENT_KIND_ALERT_SENT:
        return tr("Alerte envoyée"), theme.amber
    if kind == EVENT_KIND_AI_CONFIRMED_DISTRACTING:
        return tr("Distraction confirmée (IA)"), theme.amber_dark
    if kind == EVENT_KIND_AI_CONFIRMED_PRODUCTIVE:
        return tr("Jugée légitime (IA)"), theme.teal
    return kind, theme.slate_400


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
