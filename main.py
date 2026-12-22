"""Point d'entrée d'iris_agent.

Affiche la présentation au tout premier lancement (`OnboardingWizard`), puis
instancie Focus Guard (seul module codé à ce jour, voir `projet.md`) et
affiche la fenêtre d'accueil. Racine de composition (Dependency Inversion) :
seul ce fichier relie `shared/launcher` (ignorant de `modules/*`) au module
métier concret, via des providers et callbacks injectés dans `HomeWindow`.

Statut : plan actif codé en dur à `Plan.FREE` en attendant un vrai backend
d'entitlements Stripe/JWT (voir `shared/billing`, TODO dans `module_catalog.py`).
"""

from __future__ import annotations

import argparse
import logging
import math
import sys
from collections.abc import Callable
from datetime import date
from functools import partial

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from modules.focus_guard.constants import WORK_HOURS_END_H, WORK_HOURS_START_H
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionAlert,
    activity_label,
    build_break_reminder_message,
    build_end_of_day_summary_message,
    categorize,
    format_duration,
    site_scope_label,
)
from modules.focus_guard.dev_fast_mode import apply_fast_test_overrides
from modules.focus_guard.entities.activity_summary import (
    AppTime,
    DailySummary,
    DailyTotal,
    MonthlySummary,
    WeeklySummary,
)
from modules.focus_guard.entities.event_log import EventLogEntry
from modules.focus_guard.focus_guard import FocusGuard, build_focus_guard
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase, build_phase_change_message
from modules.focus_guard.widgets import (
    BreakReminderNotification,
    DistractionNotification,
    EndOfDaySummaryNotification,
    PomodoroPhaseNotification,
)
from modules.focus_guard.window_actions import close_active_distraction, minimize_active_window
from modules.focus_guard.window_watcher import get_active_window
from shared.app_autostart import (
    ensure_autostart_default_on_first_run,
    is_autostart_enabled,
    set_autostart_enabled,
)
from shared.app_settings import SettingsStore
from shared.i18n.translator import translator
from shared.launcher.home_window import (
    SURVEILLANCE_OVERRIDE_AUTO,
    SURVEILLANCE_OVERRIDE_FORCED_ACTIVE,
    SURVEILLANCE_OVERRIDE_FORCED_INACTIVE,
    DailySummaryView,
    HomeWindow,
    RangeSummaryView,
)
from shared.launcher.onboarding_wizard import OnboardingWizard, has_seen_onboarding
from shared.launcher.tray_icon import AppTrayIcon
from shared.ui_theme.theme import theme_manager

logger = logging.getLogger(__name__)

# `home_window._build_apps_card`/`_build_distractions_card` zippent la liste
# d'apps contre une palette de 3 couleurs (jusqu'à 3 emplacements, jamais
# complétés vides en dessous de 3 apps suivies — une ligne sans nom
# ressemblait à une distraction réelle sans application identifiée, retour
# de Gaston 2026-12-13).
_APP_SLOTS = 3
_SECONDS_PER_HOUR = 3600
# Hauteurs 0..1 : une tranche vide reste un simple trait ; une tranche suivie
# est visible tout de suite, puis grandit à chaque minute.
_EMPTY_BAR_HEIGHT = 0.04
_MIN_BAR_HEIGHT = 0.08
# Aucun objectif Pomodoro quotidien n'est configurable aujourd'hui (YAGNI) :
# "8" est une cible de présentation raisonnable, pas une valeur mesurée.
_DAILY_POMODORO_GOAL = 8
# Référence "barre pleine" du graphique "Jour par jour" (écran "Bilan",
# Semaine/Mois) : aucun objectif quotidien n'est configurable aujourd'hui
# (YAGNI, même raison que `_DAILY_POMODORO_GOAL`) — 8h est une journée de
# travail pleine raisonnable, pas une valeur mesurée.
_FULL_DAY_SCALE_S = 8 * _SECONDS_PER_HOUR
# Nom du canal IPC local (`QLocalServer`/`QLocalSocket`) utilisé pour détecter
# qu'une instance d'Iris tourne déjà (voir `_bring_existing_instance_to_front`/
# `_listen_for_other_instances`) — sans ça, relancer l'app (ex. raccourci,
# lancement au démarrage de Windows en plus d'un lancement manuel) ferait
# tourner 2 Focus Guard en parallèle : double détection, doubles popups,
# écritures concurrentes dans `focus_guard_activity.db`.
_SINGLE_INSTANCE_CHANNEL = "iris-agent-single-instance"
_IPC_TIMEOUT_MS = 200


def _format_duration_label(seconds: int) -> str:
    """Formate une durée ("3 h 48", "41 min", "33 s"), "0 min" si rien n'est suivi."""
    return format_duration(seconds) if seconds else "0 min"


def _bar_value(seconds: int, scale_s: int) -> float:
    """Hauteur d'une barre suivie, `scale_s` secondes remplissant la barre."""
    return _MIN_BAR_HEIGHT + (1 - _MIN_BAR_HEIGHT) * min(1.0, seconds / scale_s)


def _app_slots(apps: tuple[AppTime, ...]) -> tuple[tuple[str, str, float], ...]:
    """Adapte jusqu'aux `_APP_SLOTS` apps les plus prenantes pour l'affichage.

    Ne complète plus avec des emplacements vides en dessous de 3 apps
    suivies (ex. une seule distraction aujourd'hui) : une ligne vide dans
    "Distractions interceptées" ressemblait à une distraction réelle sans
    nom, pas à l'absence d'une 2e/3e distraction. Longueur variable (0 à
    `_APP_SLOTS`) — `_build_app_breakdown_card` zippe sans `strict=True`.
    """
    top = apps[:_APP_SLOTS]
    reference_seconds = top[0].seconds if top else 0
    return tuple(
        (
            app.label,
            _format_duration_label(app.seconds),
            app.seconds / reference_seconds if reference_seconds else 0.0,
        )
        for app in top
    )


def _displayed_hours(daily_summary: DailySummary, office_hours: tuple[int, int]) -> range:
    """Heures affichées : les horaires de bureau, élargis à toute heure ayant de l'activité."""
    start_h, end_h = office_hours
    active = [
        bucket.hour
        for bucket in daily_summary.hourly_buckets
        if bucket.productive_seconds or bucket.distracting_seconds
    ]
    return range(min([start_h, *active]), max([end_h - 1, *active]) + 1)


def _hourly_bars(daily_summary: DailySummary, hours: range) -> tuple[tuple[float, str, str], ...]:
    """Convertit les buckets horaires réels en barres de présentation (une par heure de `hours`).

    Le 3e élément (durée formatée, ex. "41 min") alimente l'info-bulle
    affichée au survol d'une barre (`HourlyBars.tooltips`, voir
    `home_window._build_hourly_card`) — sans lui, impossible de savoir à
    quoi correspond la hauteur d'une barre sans deviner (retour de Gaston,
    2026-12-15 : "on comprend pas à quoi ça sert").
    """
    buckets_by_hour = {bucket.hour: bucket for bucket in daily_summary.hourly_buckets}
    bars: list[tuple[float, str, str]] = []
    for hour in hours:
        bucket = buckets_by_hour.get(hour)
        if bucket is None or (bucket.productive_seconds == 0 and bucket.distracting_seconds == 0):
            bars.append((_EMPTY_BAR_HEIGHT, "empty", _format_duration_label(0)))
            continue
        if bucket.distracting_seconds > bucket.productive_seconds:
            bars.append(
                (
                    _bar_value(bucket.distracting_seconds, _SECONDS_PER_HOUR),
                    "distracted",
                    _format_duration_label(bucket.distracting_seconds),
                )
            )
            continue
        ratio = bucket.productive_seconds / _SECONDS_PER_HOUR
        kind = "high" if ratio >= 0.66 else "mid" if ratio >= 0.33 else "low"
        value = _bar_value(bucket.productive_seconds, _SECONDS_PER_HOUR)
        bars.append((value, kind, _format_duration_label(bucket.productive_seconds)))
    return tuple(bars)


def _event_rows(events: tuple[EventLogEntry, ...]) -> tuple[tuple[str, str, str], ...]:
    """Convertit le journal réel en lignes de présentation (heure, nature, application)."""
    return tuple(
        (event.moment.strftime("%H:%M"), event.kind.value, event.label) for event in events
    )


def _build_summary_view(guard: FocusGuard) -> DailySummaryView:
    """Convertit le vrai bilan + l'état Pomodoro en vue de présentation pour `HomeWindow`."""
    daily = guard.daily_summary()
    hours = _displayed_hours(daily, guard.office_hours)
    return DailySummaryView(
        focus_percent=daily.concentration_pct,
        focused_time_label=_format_duration_label(daily.productive_seconds),
        distracted_time_label=_format_duration_label(daily.distracting_seconds),
        focused_seconds=daily.productive_seconds,
        distracted_seconds=daily.distracting_seconds,
        pomodoro_cycle=guard.pomodoro_cycle,
        pomodoro_total=max(guard.pomodoro_cycle, _DAILY_POMODORO_GOAL),
        minutes_to_break=math.ceil(guard.pomodoro_remaining_s() / 60),
        pomodoro_phase=guard.pomodoro_phase.value,
        hourly_bars=_hourly_bars(daily, hours),
        first_hour=hours.start,
        productive_apps=_app_slots(daily.top_productive_apps),
        distractions=_app_slots(daily.top_distracting_apps),
        distraction_count=daily.alert_count,
        events=_event_rows(daily.events),
    )


def _day_bars(daily_totals: tuple[DailyTotal, ...]) -> tuple[tuple[date, float, str, str], ...]:
    """Convertit des totaux quotidiens réels en barres de présentation (écran "Bilan").

    Même logique de coloration que `_hourly_bars` (low/mid/high/distracted/
    empty), à l'échelle d'un jour entier plutôt que d'une heure — voir
    `_FULL_DAY_SCALE_S`. Le 4e élément (durée formatée) alimente l'info-bulle
    au survol d'une barre, même raison que `_hourly_bars`.
    """
    bars: list[tuple[date, float, str, str]] = []
    for day_total in daily_totals:
        if day_total.productive_seconds == 0 and day_total.distracting_seconds == 0:
            bars.append((day_total.day, _EMPTY_BAR_HEIGHT, "empty", _format_duration_label(0)))
            continue
        if day_total.distracting_seconds > day_total.productive_seconds:
            bars.append(
                (
                    day_total.day,
                    _bar_value(day_total.distracting_seconds, _FULL_DAY_SCALE_S),
                    "distracted",
                    _format_duration_label(day_total.distracting_seconds),
                )
            )
            continue
        ratio = day_total.productive_seconds / _FULL_DAY_SCALE_S
        kind = "high" if ratio >= 0.66 else "mid" if ratio >= 0.33 else "low"
        bars.append(
            (
                day_total.day,
                _bar_value(day_total.productive_seconds, _FULL_DAY_SCALE_S),
                kind,
                _format_duration_label(day_total.productive_seconds),
            )
        )
    return tuple(bars)


def _build_range_summary_view(summary: WeeklySummary | MonthlySummary) -> RangeSummaryView:
    """Convertit un bilan réel (semaine ou mois) en vue de présentation pour `HomeWindow`."""
    return RangeSummaryView(
        focus_percent=summary.concentration_pct,
        focused_time_label=_format_duration_label(summary.productive_seconds),
        distracted_time_label=_format_duration_label(summary.distracting_seconds),
        distraction_count=summary.alert_count,
        day_bars=_day_bars(summary.daily_totals),
        productive_apps=_app_slots(summary.top_productive_apps),
        distractions=_app_slots(summary.top_distracting_apps),
    )


_Toast = PomodoroPhaseNotification | BreakReminderNotification | EndOfDaySummaryNotification


def _show_toast(toasts: list[_Toast], popup: _Toast) -> None:
    """Affiche `popup` en bas à droite à la place de celle en cours (jamais d'empilement).

    `toasts` garde la référence Python vivante : sans elle, PySide6 détruirait
    la popup avant que l'utilisateur ne la voie.
    """
    for existing_toast in list(toasts):
        existing_toast.dismiss()
    popup.acknowledged.connect(lambda: toasts.remove(popup))
    popup.show()
    toasts.append(popup)


def _if_still_on_distraction(alert: DistractionAlert, action: Callable[[], bool]) -> None:
    """Exécute `action` (fermer/minimiser) seulement si la distraction est encore au premier plan.

    Les actions visent la fenêtre active au moment du clic : revenu à son
    éditeur avant de cliquer, l'utilisateur se le faisait minimiser ou fermer.
    """
    window = get_active_window()
    if window is not None and (
        activity_label(window) == alert.app_label
        or (alert.site_scope is not None and site_scope_label(window) == alert.site_scope)
        or categorize(window) is ActivityCategory.DISTRACTING
    ):
        action()
        return
    logger.info("Distraction déjà quittée : aucune action sur la fenêtre active.")


def _connect_alert_popups(
    guard: FocusGuard, toasts: list[_Toast], popups: list[DistractionNotification]
) -> None:
    """Affiche une popup flottante à chaque alerte de distraction.

    Les popups affichées sont gardées en vie dans `popups` : sans référence
    conservée, PySide6 les détruirait dès la fin de `_on_alert`, avant que
    l'utilisateur ne les voie. La liste est partagée avec le rappel de pause,
    qui ne doit pas s'afficher par-dessus une alerte.
    """

    def _on_alert(alert: DistractionAlert) -> None:
        # Une seule capsule à la fois, pas d'empilement (retour de Gaston,
        # 2026-12-17) : une alerte plus récente ferme celle déjà affichée.
        for existing_popup in list(popups):
            existing_popup.dismiss()
        # "Fais une pause" et "remets-toi au travail" se contredisent.
        for toast in list(toasts):
            if isinstance(toast, BreakReminderNotification):
                toast.dismiss()
        popup = DistractionNotification(alert, auto_dismiss_ms=guard.popup_auto_close_ms)
        popup.acknowledged.connect(lambda: popups.remove(popup))
        popup.close_requested.connect(
            partial(_if_still_on_distraction, alert, close_active_distraction)
        )
        popup.minimize_requested.connect(
            partial(_if_still_on_distraction, alert, minimize_active_window)
        )
        popup.snooze_requested.connect(guard.snooze_alerts_for)
        popup.show()
        popups.append(popup)

    guard.alert_triggered.connect(_on_alert)


def _connect_pomodoro_popups(guard: FocusGuard, toasts: list[_Toast]) -> None:
    """Affiche une popup flottante à chaque changement de phase Pomodoro."""

    def _on_phase_changed(phase: PomodoroPhase) -> None:
        message = build_phase_change_message(phase, guard.pomodoro_remaining_s())
        _show_toast(
            toasts,
            PomodoroPhaseNotification(message, auto_dismiss_ms=guard.popup_auto_close_ms),
        )

    guard.pomodoro_phase_changed.connect(_on_phase_changed)


def _connect_end_of_day_summary_popup(guard: FocusGuard, toasts: list[_Toast]) -> None:
    """Affiche une popup récapitulative une fois par jour, à la fin des horaires de bureau."""

    def _on_summary(summary: DailySummary) -> None:
        message = build_end_of_day_summary_message(summary)
        _show_toast(
            toasts,
            EndOfDaySummaryNotification(message, auto_dismiss_ms=guard.popup_auto_close_ms),
        )

    guard.end_of_day_summary_triggered.connect(_on_summary)


def _connect_break_reminder_popup(
    guard: FocusGuard, toasts: list[_Toast], alerts: list[DistractionNotification]
) -> None:
    """Affiche une popup à chaque rappel de pause, sauf si une popup ou une alerte est affichée."""

    def _on_reminder(streak_seconds: int) -> None:
        if toasts or alerts:
            return
        message = build_break_reminder_message(streak_seconds)
        _show_toast(
            toasts,
            BreakReminderNotification(message, auto_dismiss_ms=guard.popup_auto_close_ms),
        )

    guard.break_reminder_triggered.connect(_on_reminder)


_SURVEILLANCE_OVERRIDE_LABEL_BY_VALUE: dict[bool | None, str] = {
    None: SURVEILLANCE_OVERRIDE_AUTO,
    True: SURVEILLANCE_OVERRIDE_FORCED_ACTIVE,
    False: SURVEILLANCE_OVERRIDE_FORCED_INACTIVE,
}
_SURVEILLANCE_OVERRIDE_VALUE_BY_LABEL = {
    label: value for value, label in _SURVEILLANCE_OVERRIDE_LABEL_BY_VALUE.items()
}


def _surveillance_override_label(override: bool | None) -> str:
    """Convertit `FocusGuard.surveillance_override` (`bool | None`) vers les 3 chaînes de
    `shared.launcher.home_window` (`SURVEILLANCE_OVERRIDE_AUTO`/`_FORCED_ACTIVE`/
    `_FORCED_INACTIVE`) — `shared/launcher` ignore le type domaine
    `bool | None`, voir `HomeWindow.__init__`.
    """
    return _SURVEILLANCE_OVERRIDE_LABEL_BY_VALUE[override]


def _surveillance_override_from_label(label: str) -> bool | None:
    """Conversion inverse de `_surveillance_override_label` (voir sa docstring)."""
    return _SURVEILLANCE_OVERRIDE_VALUE_BY_LABEL[label]


def _settings_setters(guard: FocusGuard) -> dict[str, Callable[..., None]]:
    """Réglages de Focus Guard conservés d'un lancement à l'autre : nom -> façon de l'appliquer."""

    def _set_durations(work_min: int, short_break_min: int, long_break_min: int) -> None:
        guard.set_pomodoro_durations(
            work_min=work_min, short_break_min=short_break_min, long_break_min=long_break_min
        )

    return {
        "office_hours": guard.set_office_hours,
        "surveillance_override": guard.set_surveillance_override,
        "pomodoro_durations": _set_durations,
        "popup_auto_close_s": guard.set_popup_auto_close_s,
        "end_of_day_summary": guard.set_end_of_day_summary_enabled,
        "break_reminder": guard.set_break_reminder_enabled,
    }


def _apply_and_save(
    settings: SettingsStore, name: str, apply: Callable[..., None], *values: object
) -> None:
    """Applique un réglage changé à l'écran, puis l'enregistre s'il a été accepté.

    Un rejet (`ValueError`) ne doit jamais remonter comme une exception non
    gérée jusqu'à la boucle Qt.
    """
    try:
        apply(*values)
    except ValueError:
        logger.warning("Réglage invalide ignoré : %s %s.", name, values)
        return
    settings.set(name, list(values))


def _restore_settings(
    settings: SettingsStore,
    setters: dict[str, Callable[..., None]],
    *,
    skip: tuple[str, ...] = (),
) -> None:
    """Réapplique les réglages enregistrés (fichier non fiable : valeurs vérifiées)."""
    for name, apply in setters.items():
        values = settings.get(name)
        if name in skip or not isinstance(values, list):
            continue
        try:
            if not all(value is None or isinstance(value, int) for value in values):
                raise TypeError(name)
            apply(*values)
        except (TypeError, ValueError):
            logger.warning("Réglage enregistré invalide ignoré : %s.", name)


def _restore_appearance(settings: SettingsStore) -> None:
    """Réapplique le thème et la langue choisis, et enregistre leurs prochains changements."""
    theme_name = settings.get("theme")
    if isinstance(theme_name, str):
        theme_manager.set_theme(theme_name)
    language = settings.get("language")
    if isinstance(language, str):
        translator.set_language(language)
    theme_manager.theme_changed.connect(lambda theme: settings.set("theme", theme.name))
    translator.language_changed.connect(lambda code: settings.set("language", code))


def _bring_existing_instance_to_front() -> bool:
    """Signale à une instance d'Iris déjà lancée de ramener sa fenêtre au premier plan.

    Returns:
        `True` si une instance répondait déjà (ce process ne doit rien
        démarrer de plus et s'arrêter), `False` sinon (ce process est la
        première instance, à lui de démarrer normalement et d'écouter les
        suivantes, voir `_listen_for_other_instances`).
    """
    socket = QLocalSocket()
    socket.connectToServer(_SINGLE_INSTANCE_CHANNEL)
    if socket.waitForConnected(_IPC_TIMEOUT_MS):
        socket.write(b"show")
        socket.waitForBytesWritten(_IPC_TIMEOUT_MS)
        socket.disconnectFromServer()
        return True
    return False


def _listen_for_other_instances(on_relaunch: Callable[[], None]) -> QLocalServer:
    """Écoute les lancements ultérieurs d'Iris pour ramener la fenêtre existante au premier plan.

    `removeServer` d'abord : un arrêt précédent non propre (crash, process
    tué depuis le gestionnaire des tâches) peut laisser le canal nommé
    orphelin sur Windows, ce qui ferait échouer `listen()` silencieusement
    sans ça.

    Args:
        on_relaunch: Appelé à chaque nouvelle tentative de lancement détectée.

    Returns:
        Le serveur, à garder en vie (variable référencée) pour toute la
        durée de l'app — sinon il serait détruit et cesserait d'écouter.
    """
    QLocalServer.removeServer(_SINGLE_INSTANCE_CHANNEL)
    server = QLocalServer()
    server.listen(_SINGLE_INSTANCE_CHANNEL)

    def _on_new_connection() -> None:
        connection = server.nextPendingConnection()
        if connection is None:
            return
        connection.waitForReadyRead(_IPC_TIMEOUT_MS)
        on_relaunch()
        connection.disconnectFromServer()

    server.newConnection.connect(_on_new_connection)
    return server


def _parse_args() -> argparse.Namespace:
    """Lit les arguments de la ligne de commande (tests manuels rapides uniquement)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fast",
        action="store_true",
        help=(
            "Raccourcit Pomodoro et seuils d'alerte Libre/Pomodoro pour tester sans attendre "
            "(voir --fast-seconds). Jamais actif par défaut : ne raccourcit rien en usage normal."
        ),
    )
    parser.add_argument(
        "--fast-seconds",
        type=int,
        default=20,
        help="Durée de base en mode --fast (défaut : 20s).",
    )
    return parser.parse_args()


def _start_app(
    app: QApplication, args: argparse.Namespace
) -> tuple[HomeWindow, AppTrayIcon, QLocalServer]:
    """Démarre Focus Guard et affiche la fenêtre d'accueil (après la présentation, voir `main`).

    Returns:
        `(fenêtre, icône système, serveur d'instance unique)`, à garder en
        vie par l'appelant jusqu'à `app.exec()` (voir `main`).
    """
    ensure_autostart_default_on_first_run()
    guard = build_focus_guard()
    settings = SettingsStore()
    _restore_appearance(settings)
    setters = _settings_setters(guard)
    # `--fast` impose ses propres durées et force la surveillance.
    fast_overrides = ("pomodoro_durations", "surveillance_override") if args.fast else ()
    _restore_settings(settings, setters, skip=fast_overrides)

    def _saving(name: str) -> Callable[..., None]:
        return partial(_apply_and_save, settings, name, setters[name])

    save_override = _saving("surveillance_override")
    if args.fast:
        # Sans ça, tester en dehors de 9h-20h ne déclencherait jamais rien en
        # mode Libre/Deep Work (seul le Pomodoro ignore cette plage, voir
        # `FocusGuard._should_run`) — `--fast` est déjà un mode de test
        # explicite, jamais actif par défaut.
        guard.set_surveillance_override(True)
    toasts: list[_Toast] = []
    alerts: list[DistractionNotification] = []
    _connect_alert_popups(guard, toasts, alerts)
    _connect_pomodoro_popups(guard, toasts)
    _connect_end_of_day_summary_popup(guard, toasts)
    _connect_break_reminder_popup(guard, toasts, alerts)
    # Sans ça, quitter en Deep Work laisse les notifications système coupées.
    app.aboutToQuit.connect(guard.stop)
    guard.start()
    logger.info("Focus Guard démarré (mode %s).", guard.mode.value)

    # Gardées en vie ici tant qu'ouvertes (fermée -> retirée) : `_replay_onboarding`
    # est le seul endroit qui construit une 2e présentation, HomeWindow n'a
    # jamais connaissance d'`OnboardingWizard` (Dependency Inversion, simple
    # callback comme les autres providers ci-dessous).
    replay_wizards: list[OnboardingWizard] = []

    def _replay_onboarding() -> None:
        wizard = OnboardingWizard(office_hours=guard.office_hours)
        replay_wizards.append(wizard)
        wizard.completed.connect(lambda: replay_wizards.remove(wizard))
        wizard.show()

    window = HomeWindow(
        summary_provider=lambda: _build_summary_view(guard),
        weekly_summary_provider=lambda: _build_range_summary_view(guard.weekly_summary()),
        monthly_summary_provider=lambda: _build_range_summary_view(guard.monthly_summary()),
        ai_consent_provider=lambda: guard.ai_consent_granted,
        on_ai_consent_toggled=lambda granted: guard.set_ai_consent(granted=granted),
        focus_guard_running_provider=lambda: guard.is_running,
        surveillance_active_provider=lambda: guard.is_watching,
        on_focus_guard_running_toggled=lambda running: guard.start() if running else guard.stop(),
        focus_mode_provider=lambda: guard.mode.value,
        on_focus_mode_changed=lambda mode: guard.set_mode(FocusMode(mode)),
        office_hours_provider=lambda: guard.office_hours,
        on_office_hours_changed=_saving("office_hours"),
        surveillance_override_provider=lambda: _surveillance_override_label(
            guard.surveillance_override
        ),
        on_surveillance_override_changed=lambda label: save_override(
            _surveillance_override_from_label(label)
        ),
        pomodoro_durations_provider=lambda: guard.pomodoro_durations_min,
        on_pomodoro_durations_changed=_saving("pomodoro_durations"),
        popup_auto_close_provider=lambda: guard.popup_auto_close_ms // 1000,
        on_popup_auto_close_changed=_saving("popup_auto_close_s"),
        end_of_day_summary_enabled_provider=lambda: guard.end_of_day_summary_enabled,
        on_end_of_day_summary_toggled=_saving("end_of_day_summary"),
        break_reminder_enabled_provider=lambda: guard.break_reminder_enabled,
        on_break_reminder_toggled=_saving("break_reminder"),
        autostart_enabled_provider=is_autostart_enabled,
        on_autostart_toggled=set_autostart_enabled,
        on_clear_cache=guard.clear_verdict_cache,
        on_replay_onboarding=_replay_onboarding,
        minimize_to_tray_on_close=settings.get("minimize_to_tray") is not False,
        on_minimize_to_tray_toggled=partial(settings.set, "minimize_to_tray"),
    )
    # `showMaximized()` seul (sans `show()` avant) ne mémorise jamais la
    # géométrie "normale" de la fenêtre (voir `scripts/dev_home_window.py`).
    window.show()
    window.showMaximized()

    def _restore_window() -> None:
        window.show()
        window.showNormal() if window.isMinimized() else None
        window.raise_()
        window.activateWindow()

    # Gardées en vie tout le long de `app.exec()` : une icône ou un serveur
    # local qui sort de portée est détruit par le garbage collector Python
    # (Qt ne prend pas possession de ces deux-là).
    _single_instance_server = _listen_for_other_instances(_restore_window)
    tray_icon = AppTrayIcon(
        window.windowIcon(),
        on_open=_restore_window,
        on_quit=app.quit,
        autostart_enabled_provider=is_autostart_enabled,
        on_autostart_toggled=set_autostart_enabled,
    )
    tray_icon.show()

    return window, tray_icon, _single_instance_server


def main() -> None:
    """Démarre iris_agent : présentation au tout 1er lancement, puis Focus Guard + accueil."""
    args = _parse_args()
    if args.fast:
        apply_fast_test_overrides(args.fast_seconds)

    app = QApplication(sys.argv)
    # Voir `scripts/dev_home_window.py` : le style natif Windows ignore
    # parfois le QSS (border-radius/border) dont dépend toute cette UI.
    app.setStyle("Fusion")
    # Fermer la fenêtre principale (masquée, pas détruite, voir
    # `HomeWindow.closeEvent`) ne doit jamais arrêter la boucle Qt tant que
    # l'icône système n'a pas déclenché "Quitter" (retour de Gaston,
    # 2026-12-15 : "je veux que l'app continue en arrière-plan").
    app.setQuitOnLastWindowClosed(False)

    # Avant tout effet de bord (Focus Guard, DB, Groq) : si une instance
    # tourne déjà, on la ramène au premier plan et on s'arrête là, voir
    # `_SINGLE_INSTANCE_CHANNEL`.
    if _bring_existing_instance_to_front():
        logger.info("Iris tourne déjà en arrière-plan — fenêtre existante ramenée au premier plan.")
        return

    # Références gardées dans cette liste (pas des variables locales
    # classiques) : qu'Iris démarre tout de suite ou après la présentation,
    # tout doit rester vivant jusqu'à `app.exec()` ci-dessous — un objet Qt
    # sans référence Python restante est détruit par le ramasse-miettes
    # (même raison que `_single_instance_server`/`tray_icon` dans `_start_app`).
    kept_alive: list[object] = []

    def _launch_real_app() -> None:
        kept_alive.extend(_start_app(app, args))

    if has_seen_onboarding():
        _launch_real_app()
    else:
        # Avant `build_focus_guard()` : pas encore de `FocusGuard` dont lire
        # `office_hours` au tout premier lancement (voir `_replay_onboarding`,
        # qui lit la valeur réelle une fois Focus Guard démarré).
        wizard = OnboardingWizard(office_hours=(WORK_HOURS_START_H, WORK_HOURS_END_H))
        kept_alive.append(wizard)
        wizard.completed.connect(_launch_real_app)
        wizard.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
