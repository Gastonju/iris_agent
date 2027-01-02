"""Point d'entrée d'iris_agent.

Affiche la présentation au tout premier lancement (`OnboardingWizard`), puis
démarre les modules et affiche la fenêtre d'accueil. Racine de
composition (Dependency Inversion) : seul ce fichier relie `shared/launcher`
(ignorant de `modules/*`) aux modules métier, injectés dans `HomeWindow`.

Statut : plan actif codé en dur à `Plan.FREE` en attendant un vrai backend
d'entitlements Stripe/JWT (voir `shared/billing`, TODO dans `module_catalog.py`).
"""

from __future__ import annotations

import argparse
import logging
import math
import sqlite3
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from modules.article_reader.article_reader import ArticleReader
from modules.autonomous_actions.adapters.ai_interpreter import AiInterpreter
from modules.autonomous_actions.adapters.ai_talker import AiTalker
from modules.autonomous_actions.adapters.desktop import QtDesktop
from modules.autonomous_actions.adapters.phone_link import create_phone_link
from modules.autonomous_actions.adapters.sealed_notebook import SealedNotebook
from modules.autonomous_actions.adapters.vcard import read_vcards
from modules.autonomous_actions.adapters.windows_call import create_windows_call
from modules.autonomous_actions.ai_call import AiCall
from modules.autonomous_actions.autonomous_actions import AutonomousActions
from modules.autonomous_actions.contact_accounts import ContactAccounts, create_contact_accounts
from modules.autonomous_actions.hands_free import HandsFree
from modules.autonomous_actions.voice_request import VoiceRequest
from modules.autonomous_actions.wake_word import WakeWord
from modules.email_coach.email_coach import EmailCoach
from modules.finance_tracker.adapters.shop_guide import load_shop_guide
from modules.finance_tracker.finance_tracker import FinanceTracker
from modules.focus_guard.constants import WORK_HOURS_END_H, WORK_HOURS_START_H
from modules.focus_guard.detector import format_duration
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
from modules.focus_guard.popups import PopupPresenter
from modules.focus_guard.window_watcher import get_active_window
from modules.planner.agenda_sync import create_agenda_sync
from modules.planner.diary import PlannerDiary
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from modules.portfolio.portfolio import Portfolio
from modules.tutor.course_draft import CourseDraft
from modules.tutor.notebook import Notebook
from modules.tutor.tutor import Tutor
from modules.writing_coach.writing_coach import WritingCoach
from shared.accounts.provider import GOOGLE_KEY
from shared.app_autostart import (
    ensure_autostart_default_on_first_run,
    is_autostart_enabled,
    set_autostart_enabled,
)
from shared.app_paths import app_data_dir
from shared.app_settings import SettingsStore
from shared.appearance import restore_appearance
from shared.i18n import translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.home_window import (
    SURVEILLANCE_OVERRIDE_AUTO,
    SURVEILLANCE_OVERRIDE_FORCED_ACTIVE,
    SURVEILLANCE_OVERRIDE_FORCED_INACTIVE,
    DailySummaryView,
    HomeWindow,
    RangeSummaryView,
)
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    supported_modules,
)
from shared.launcher.onboarding_wizard import OnboardingWizard, first_step_to_show
from shared.launcher.tray_icon import AppTrayIcon
from shared.module_status import ModuleStatus
from shared.page_corner.page_corner import PageCorner
from shared.security.shared_key import store_shared_key
from shared.text_selection.assistant import SelectionAssistant
from shared.voice.ear import Ear

logger = logging.getLogger(__name__)

# `home_window._build_apps_card`/`_build_distractions_card` zippent la liste
# d'apps contre une palette de 3 couleurs (jusqu'à 3 emplacements, jamais
# complétés vides en dessous de 3 apps suivies — une ligne sans nom
# ressemblait à une distraction réelle sans application identifiée, retour
# de Gaston 2026-12-13).
_APP_SLOTS = 3
_SECONDS_PER_HOUR = 3600
# Barres affichées de chaque côté de l'heure en cours : à 14 h, de 9 h à 19 h.
_HOURS_AROUND_NOW = 5
# Hauteurs 0..1 : une tranche vide reste un simple trait ; une tranche suivie
# est visible tout de suite, puis grandit à chaque minute.
_EMPTY_BAR_HEIGHT = 0.04
_MIN_BAR_HEIGHT = 0.08
# Référence "barre pleine" du graphique "Jour par jour" (écran "Bilan",
# Semaine/Mois) : aucun objectif quotidien n'est configurable aujourd'hui
# (YAGNI) — 8h est une journée de travail pleine raisonnable, pas une valeur
# mesurée.
_FULL_DAY_SCALE_S = 8 * _SECONDS_PER_HOUR
# Nom du canal IPC local (`QLocalServer`/`QLocalSocket`) utilisé pour détecter
# qu'une instance d'Iris tourne déjà (voir `_bring_existing_instance_to_front`/
# `_listen_for_other_instances`) — sans ça, relancer l'app (ex. raccourci,
# lancement au démarrage de Windows en plus d'un lancement manuel) ferait
# tourner 2 Focus Guard en parallèle : double détection, doubles popups,
# écritures concurrentes dans `focus_guard_activity.db`.
_SINGLE_INSTANCE_CHANNEL = "iris-agent-single-instance"
_IPC_TIMEOUT_MS = 200
# Noms des réglages de Focus Guard qui ne passent pas par `_settings_setters`.
_FOCUS_GUARD_ENABLED = "focus_guard_enabled"
_FOCUS_MODE = "focus_mode"
# Contacts et historique d'Autonomous Actions, chiffrés.
_ACTIONS_FILE = "actions.txt"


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


def _hours_around(now: datetime) -> tuple[datetime, ...]:
    """Heures affichées sur l'Accueil, l'heure en cours au milieu, à cheval sur minuit au besoin."""
    return tuple(
        now + timedelta(hours=offset) for offset in range(-_HOURS_AROUND_NOW, _HOURS_AROUND_NOW + 1)
    )


def _hourly_bars(
    summary_of: Callable[[date], DailySummary], hours: tuple[datetime, ...]
) -> tuple[tuple[float, str, str], ...]:
    """Convertit les buckets horaires réels en barres de présentation (une par heure de `hours`).

    Le 3e élément (durée formatée, ex. "41 min") alimente l'info-bulle
    affichée au survol d'une barre (`HourlyBars.tooltips`, voir
    `home_window._build_hourly_card`) — sans lui, impossible de savoir à
    quoi correspond la hauteur d'une barre sans deviner (retour de Gaston,
    2026-12-15 : "on comprend pas à quoi ça sert").
    """
    buckets = {
        (day, bucket.hour): bucket
        for day in {moment.date() for moment in hours}
        for bucket in summary_of(day).hourly_buckets
    }
    bars: list[tuple[float, str, str]] = []
    for moment in hours:
        bucket = buckets.get((moment.date(), moment.hour))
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
    now = datetime.now()
    daily = guard.daily_summary(now.date())
    hours = _hours_around(now)
    yesterday = guard.daily_summary(now.date() - timedelta(days=1))
    sessions_per_cycle, cycles = guard.pomodoro_cycles_setting
    return DailySummaryView(
        focus_percent=daily.concentration_pct,
        focused_time_label=_format_duration_label(daily.productive_seconds),
        yesterday_focused_label=_format_duration_label(yesterday.productive_seconds),
        distracted_time_label=_format_duration_label(daily.distracting_seconds),
        focused_seconds=daily.productive_seconds,
        distracted_seconds=daily.distracting_seconds,
        pomodoro_session=guard.pomodoro_session,
        # Le réglage a pu baisser pendant le cycle en cours : jamais "3 sur 2".
        pomodoro_sessions_per_cycle=max(guard.pomodoro_session, sessions_per_cycle),
        pomodoro_cycle=guard.pomodoro_cycle,
        pomodoro_cycles=max(guard.pomodoro_cycle, cycles),
        minutes_to_break=math.ceil(guard.pomodoro_remaining_s() / 60),
        pomodoro_phase=guard.pomodoro_phase.value,
        hourly_bars=_hourly_bars(guard.daily_summary, hours),
        first_hour=hours[0].hour,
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

    def _set_cycles(sessions_per_cycle: int, cycles: int) -> None:
        guard.set_pomodoro_cycles(sessions_per_cycle=sessions_per_cycle, cycles=cycles)

    return {
        "office_hours": guard.set_office_hours,
        "surveillance_override": guard.set_surveillance_override,
        "pomodoro_durations": _set_durations,
        "pomodoro_cycles": _set_cycles,
        "popup_auto_close_s": guard.set_popup_auto_close_s,
        "end_of_day_summary": guard.set_end_of_day_summary_enabled,
        "break_reminder": guard.set_break_reminder_enabled,
    }


def _saved_focus_mode(settings: SettingsStore) -> FocusMode:
    """Mode de Focus Guard choisi au dernier lancement (fichier non fiable : valeur vérifiée)."""
    try:
        return FocusMode(str(settings.get(_FOCUS_MODE)))
    except ValueError:
        return FocusMode.MONITORING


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


def build_writing_coach(settings: SettingsStore, email_coach: EmailCoach) -> WritingCoach | None:
    """Prépare Writing Coach et le relie à Email Coach, `None` là où il n'existe pas encore."""
    if WRITING_COACH_KEY not in supported_modules():
        return None
    writing_coach = WritingCoach(
        settings,
        ConsentManager(SqliteConsentRepository()),
        create_mail_check=email_coach.create_check,
    )
    email_coach.follow(writing_coach)
    return writing_coach


def build_article_reader(settings: SettingsStore, corner: PageCorner) -> ArticleReader | None:
    """Prépare l'Aide à la lecture, `None` là où elle n'existe pas encore."""
    if ARTICLE_READER_KEY not in supported_modules():
        return None
    return ArticleReader(
        settings,
        SelectionAssistant(get_active_window),
        ConsentManager(SqliteConsentRepository()),
        corner,
    )


def build_tutor(settings: SettingsStore, corner: PageCorner, ear: Ear) -> Tutor | None:
    """Prépare Tutor, `None` là où il n'existe pas encore."""
    if TUTOR_KEY not in supported_modules():
        return None
    notebook = Notebook()
    return Tutor(
        settings,
        ConsentManager(SqliteConsentRepository()),
        corner,
        notebook=notebook,
        draft=CourseDraft(notebook.directory, ear),
    )


def build_actions(
    settings: SettingsStore,
    diary: PlannerDiary,
    ear: Ear,
    notebook: SealedNotebook,
    accounts: ContactAccounts,
) -> tuple[AutonomousActions, HandsFree]:
    """Prépare Autonomous Actions, et le relie à tout ce dont il se sert."""
    voice, phone = VoiceRequest(settings, ear=ear), create_phone_link()
    consents = ConsentManager(SqliteConsentRepository())
    actions = AutonomousActions(
        consents,
        notebook,
        QtDesktop(None if phone is None else phone.call),
        diary,
        lambda language: AiInterpreter(language, lambda: actions.ai_consent_granted),
        settings=settings,
        voice=voice,
        accounts=accounts,
    )
    voice.setParent(actions)
    accounts.setParent(actions)
    accounts.changed.connect(actions.changed)
    voice.heard.connect(actions.ask)
    actions.replied.connect(voice.say)
    wake = WakeWord(ear, actions)
    hands_free = HandsFree(actions, wake, consents, phone=phone, parent=actions)
    devices = create_windows_call(settings)
    if phone is not None:
        phone.setParent(actions)
    if phone is not None and devices is not None:
        actions.attach_talker(
            AiCall(
                devices,
                phone,
                ear,
                lambda errand, language: (
                    AiTalker(
                        errand, language, translator.language, lambda: actions.ai_consent_granted
                    ).think
                ),
                parent=actions,
            )
        )
    actions.attach_hands_free(hands_free)
    return actions, hands_free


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
    """Démarre les modules et affiche la fenêtre d'accueil (après la présentation, voir `main`).

    Returns:
        `(fenêtre, icône système, serveur d'instance unique)`, à garder en
        vie par l'appelant jusqu'à `app.exec()` (voir `main`).
    """
    ensure_autostart_default_on_first_run()
    guard = build_focus_guard()
    settings = SettingsStore()
    restore_appearance(settings)
    setters = _settings_setters(guard)
    # `--fast` impose ses propres durées et force la surveillance.
    fast_overrides = ("pomodoro_durations", "surveillance_override") if args.fast else ()
    _restore_settings(settings, setters, skip=fast_overrides)

    def _saving(name: str) -> Callable[..., None]:
        return partial(_apply_and_save, settings, name, setters[name])

    save_override = _saving("surveillance_override")
    if args.fast:
        # Sans ça, tester en dehors de 9h-20h ne déclencherait jamais rien en
        # mode Libre (le seul limité à cette plage, voir
        # `FocusGuard._alerts_allowed`) — `--fast` est déjà un mode de test
        # explicite, jamais actif par défaut.
        guard.set_surveillance_override(True)
    PopupPresenter(guard)
    # Sans ça, quitter en Deep Work laisse les notifications système coupées.
    app.aboutToQuit.connect(guard.stop)
    guard.set_mode(_saved_focus_mode(settings))
    if settings.get(_FOCUS_GUARD_ENABLED) is not False:
        guard.start()
    # Le mode change aussi depuis une popup : enregistré d'où qu'il vienne.
    guard.mode_changed.connect(lambda mode: settings.set(_FOCUS_MODE, mode.value))
    logger.info(
        "Focus Guard %s (mode %s).", "démarré" if guard.is_running else "éteint", guard.mode.value
    )

    def _switch_focus_guard(running: bool) -> None:
        settings.set(_FOCUS_GUARD_ENABLED, running)
        guard.start() if running else guard.stop()

    email_coach = EmailCoach(settings)
    writing_coach = build_writing_coach(settings, email_coach)
    if writing_coach is not None:
        app.aboutToQuit.connect(writing_coach.stop)
        writing_coach.start()
    # Une seule pastille sur la page affichée, partagée par ces deux modules.
    corner = PageCorner(app)
    article_reader = build_article_reader(settings, corner)
    if article_reader is not None:
        app.aboutToQuit.connect(article_reader.stop)
        article_reader.start()
    # Une seule pour les deux modules qui écoutent : elle prend un gigaoctet de mémoire.
    ear = Ear()
    tutor = build_tutor(settings, corner, ear)
    if tutor is not None:
        app.aboutToQuit.connect(tutor.stop)
        tutor.start()

    planner_db = PlannerDb()
    tasks = TaskList(planner_db)
    calendar = PlannerCalendar(planner_db, tasks)
    agenda_sync = create_agenda_sync(planner_db, calendar, tasks)
    notebook = SealedNotebook(app_data_dir() / _ACTIONS_FILE)
    contact_accounts = create_contact_accounts(
        notebook,
        read_vcards,
        settings,
        lambda: any(
            one.is_connected and one.key.startswith(GOOGLE_KEY) for one in agenda_sync.accounts()
        ),
    )
    diary = PlannerDiary(agenda_sync, tasks)
    actions, hands_free = build_actions(settings, diary, ear, notebook, contact_accounts)
    app.aboutToQuit.connect(contact_accounts.stop)
    app.aboutToQuit.connect(actions.stop)
    app.aboutToQuit.connect(hands_free.stop)
    hands_free.start()

    # Gardées en vie ici tant qu'ouvertes (fermée -> retirée) : `_replay_onboarding`
    # est le seul endroit qui construit une 2e présentation, HomeWindow n'a
    # jamais connaissance d'`OnboardingWizard` (Dependency Inversion, simple
    # callback comme les autres providers ci-dessous).
    replay_wizards: list[OnboardingWizard] = []

    # Modules dont une demande à l'IA part en plusieurs fois : eux seuls savent arrêter la suite.
    # Focus Guard n'en a pas besoin (un seul envoi, accord lu juste avant), et Email Coach
    # partage l'accord de Writing Coach.
    ai_modules = {
        ConsentFeature.CLOUD_WRITING: writing_coach,
        ConsentFeature.CLOUD_READING: article_reader,
        ConsentFeature.CLOUD_TUTORING: tutor,
        ConsentFeature.CLOUD_ACTIONS: actions,
    }

    def _set_ai_consent(feature: ConsentFeature, granted: bool) -> None:
        module = ai_modules.get(feature)
        if module is not None:
            module.set_ai_consent(granted)

    def _clear_history() -> bool:
        """Efface l'historique de Focus Guard. Rend faux si sa base est occupée."""
        try:
            guard.clear_history()
        except sqlite3.Error:
            logger.warning("Historique de Focus Guard pas effacé.", exc_info=True)
            return False
        return True

    def _replay_onboarding() -> None:
        wizard = OnboardingWizard(office_hours=guard.office_hours)
        replay_wizards.append(wizard)
        wizard.ai_consent_answered.connect(_set_ai_consent)
        wizard.completed.connect(lambda: replay_wizards.remove(wizard))
        wizard.show()

    portfolio = Portfolio(settings)
    app.aboutToQuit.connect(portfolio.stop)
    portfolio.start()
    finance = FinanceTracker(settings, load_guide=load_shop_guide)
    app.aboutToQuit.connect(finance.stop)
    finance.start()
    window = HomeWindow(
        summary_provider=lambda: _build_summary_view(guard),
        weekly_summary_provider=lambda: _build_range_summary_view(guard.weekly_summary()),
        monthly_summary_provider=lambda: _build_range_summary_view(guard.monthly_summary()),
        ai_consent_provider=lambda: guard.ai_consent_granted,
        on_ai_consent_toggled=lambda granted: guard.set_ai_consent(granted=granted),
        focus_guard_running_provider=lambda: guard.is_running,
        surveillance_active_provider=lambda: guard.is_watching,
        alert_threshold_provider=lambda: format_duration(guard.alert_threshold_s),
        on_focus_guard_running_toggled=_switch_focus_guard,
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
        pomodoro_cycles_provider=lambda: guard.pomodoro_cycles_setting,
        on_pomodoro_cycles_changed=_saving("pomodoro_cycles"),
        popup_auto_close_provider=lambda: guard.popup_auto_close_ms // 1000,
        on_popup_auto_close_changed=_saving("popup_auto_close_s"),
        end_of_day_summary_enabled_provider=lambda: guard.end_of_day_summary_enabled,
        on_end_of_day_summary_toggled=_saving("end_of_day_summary"),
        break_reminder_enabled_provider=lambda: guard.break_reminder_enabled,
        on_break_reminder_toggled=_saving("break_reminder"),
        autostart_enabled_provider=is_autostart_enabled,
        on_autostart_toggled=set_autostart_enabled,
        on_clear_cache=guard.clear_verdict_cache,
        work_list_provider=lambda: guard.work_list,
        on_work_item_removed=guard.unmark_as_work,
        on_history_cleared=_clear_history,
        on_replay_onboarding=_replay_onboarding,
        minimize_to_tray_on_close=settings.get("minimize_to_tray") is not False,
        on_minimize_to_tray_toggled=partial(settings.set, "minimize_to_tray"),
        writing_coach=writing_coach,
        article_reader=article_reader,
        tutor=tutor,
        email_coach=email_coach if writing_coach is not None else None,
        portfolio=portfolio,
        actions=actions,
        finance=finance,
        todo=tasks,
        calendar=calendar,
        agenda_accounts=agenda_sync,
    )
    # Changements venus d'ailleurs que de la fenêtre (minuteur, bouton d'une
    # popup) : affichés tout de suite, pas 15 s plus tard.
    guard.pomodoro_phase_changed.connect(lambda _phase: window.schedule_refresh())
    guard.mode_changed.connect(lambda _mode: window.schedule_refresh())
    guard.work_list_changed.connect(window.schedule_refresh)
    if writing_coach is not None:
        writing_coach.changed.connect(window.schedule_refresh)
    if article_reader is not None:
        article_reader.changed.connect(window.schedule_refresh)
    if tutor is not None:
        tutor.changed.connect(window.schedule_refresh)
    portfolio.changed.connect(window.schedule_refresh)
    actions.changed.connect(window.schedule_refresh)
    finance.changed.connect(window.schedule_refresh)
    # `showMaximized()` seul (sans `show()` avant) ne mémorise jamais la
    # géométrie "normale" de la fenêtre (voir `scripts/dev_home_window.py`).
    window.show()
    window.showMaximized()
    agenda_sync.start()
    contact_accounts.start(lambda: actions.status is ModuleStatus.RUNNING)

    def _restore_window() -> None:
        window.show()
        window.showNormal() if window.isMinimized() else None
        window.raise_()
        window.activateWindow()

    def _show_settings(module_key: str) -> None:
        window.open_module_settings(module_key)
        _restore_window()

    if article_reader is not None:
        article_reader.settings_requested.connect(partial(_show_settings, ARTICLE_READER_KEY))
    if tutor is not None:
        tutor.settings_requested.connect(partial(_show_settings, TUTOR_KEY))

    # Gardées en vie tout le long de `app.exec()` : une icône ou un serveur
    # local qui sort de portée est détruit par le garbage collector Python
    # (Qt ne prend pas possession de ces deux-là).
    _single_instance_server = _listen_for_other_instances(_restore_window)
    tray_icon = AppTrayIcon(
        window.windowIcon(),
        on_open=_restore_window,
        # Pas `app.quit` : la fenêtre se cache au lieu de se fermer. Si une autre est ouverte (le
        # Tutor, un panneau), Qt renonce alors à quitter, sans rien dire.
        on_quit=lambda: app.exit(0),
        autostart_enabled_provider=is_autostart_enabled,
        on_autostart_toggled=set_autostart_enabled,
        on_show_picture=None if article_reader is None else article_reader.show_picture,
    )
    tray_icon.show()

    return window, tray_icon, _single_instance_server


def main() -> None:
    """Démarre iris_agent : présentation au tout 1er lancement, puis modules et accueil."""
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

    if getattr(sys, "frozen", False):
        store_shared_key(Path(sys.executable).parent)

    # Références gardées dans cette liste (pas des variables locales
    # classiques) : qu'Iris démarre tout de suite ou après la présentation,
    # tout doit rester vivant jusqu'à `app.exec()` ci-dessous — un objet Qt
    # sans référence Python restante est détruit par le ramasse-miettes
    # (même raison que `_single_instance_server`/`tray_icon` dans `_start_app`).
    kept_alive: list[object] = []

    def _launch_real_app() -> None:
        kept_alive.extend(_start_app(app, args))

    first_step = first_step_to_show()
    if first_step is None:
        _launch_real_app()
    else:
        # Avant `build_focus_guard()` : pas encore de `FocusGuard` dont lire
        # `office_hours` au tout premier lancement (voir `_replay_onboarding`,
        # qui lit la valeur réelle une fois Focus Guard démarré).
        wizard = OnboardingWizard(
            office_hours=(WORK_HOURS_START_H, WORK_HOURS_END_H), initial_step=first_step
        )
        kept_alive.append(wizard)
        wizard.completed.connect(_launch_real_app)
        wizard.show()

    sys.exit(app.exec())


def _start_logging() -> None:
    logging.basicConfig(level=logging.INFO)
    # `httpx` note l'adresse de chaque demande : elle contient le code d'accès du relais de l'IA,
    # ou l'adresse e-mail de l'utilisateur quand il s'agit de son agenda.
    logging.getLogger("httpx").setLevel(logging.WARNING)


if __name__ == "__main__":
    _start_logging()
    main()
