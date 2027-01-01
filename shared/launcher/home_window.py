"""Écran d'accueil d'Iris — bilan Focus Guard + catalogue de modules en grille.

Fenêtre principale affichée après le lancement d'Iris : bilan Focus Guard en
grand (anneau, courbe horaire, applications/distractions) suivi du catalogue
des modules, groupés par plan et présentés en tuiles qui se réorganisent
selon la largeur de la fenêtre.

Le thème (clair/sombre/océan/contraste élevé) et la langue (FR/EN) basculent
à chaud : la fenêtre se reconstruit entièrement (`_rebuild`) à chaque
changement plutôt que de propager la mise à jour widget par widget — plus
simple et largement suffisant pour un écran unique (voir `AGENT.md`, YAGNI).

Les chiffres du bilan du jour (temps concentré, distractions, courbe
horaire...) sont réels dès que `main.py` (racine de composition) injecte les
providers Focus Guard — `HomeWindow` reste ignorant du module concret
(Dependency Inversion) et retombe sur un gabarit de présentation fixe
uniquement si aucun provider n'est fourni (ex. `scripts/dev_home_window.py`,
les tests).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import partial

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFontMetrics, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QScroller,
    QScrollerProperties,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from shared.app_paths import app_data_dir
from shared.i18n import LANGUAGE_DISPLAY_NAMES, SUPPORTED_LANGUAGES, tr, translator
from shared.launcher.actions_controls import ActionsControls, HandsFreeControls
from shared.launcher.actions_screen import (
    ACTIONS_AI_DESCRIPTION,
    ACTIONS_AI_TITLE,
    ActionsScreen,
    UnsentRequest,
)
from shared.launcher.actions_settings_page import HANDS_FREE_MICROPHONE, HANDS_FREE_TITLE
from shared.launcher.article_reader_screen import (
    READING_AI_DESCRIPTION,
    READING_AI_TITLE,
    ArticleReaderControls,
    build_article_reader_screen,
)
from shared.launcher.calendar_page import AccountControls, CalendarControls, CalendarPage
from shared.launcher.confirm_dialog import confirm
from shared.launcher.email_coach_screen import build_email_coach_screen
from shared.launcher.finance_controls import BankControls, FinanceControls
from shared.launcher.finance_draft import StatementDraft
from shared.launcher.finance_screen import FinanceScreen, build_due_card, finance_tile
from shared.launcher.finance_words import (
    BANK_AGREEMENT,
    BANK_NOT_CLOSED,
    BANK_PROBLEM_TEXTS,
    BANK_TITLE,
    BANK_WITHDRAWAL,
)
from shared.launcher.ideas_page import build_new_ideas_card, ideas_tile
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    AUTONOMOUS_ACTIONS_KEY,
    EMAIL_COACH_KEY,
    FINANCE_TRACKER_KEY,
    FOCUS_GUARD_KEY,
    PORTFOLIO_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    ModuleInfo,
    Plan,
    PlanSection,
    build_catalog,
)
from shared.launcher.module_screen import (
    AiModuleControls,
    ModuleControls,
    build_module_row,
    module_tile,
)
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.qml_accueil_widget import AccueilQmlWidget
from shared.launcher.qml_data_adapter import (
    POMODORO_PHASE_WORK,
    TileStatus,
    build_catalog_payload,
    build_event_journal_payload,
    build_home_payload,
)
from shared.launcher.qml_event_journal_widget import EventJournalQmlWidget
from shared.launcher.qml_sidebar_widget import SidebarQmlWidget
from shared.launcher.qml_title_bar_widget import TitleBarQmlWidget
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.time_format import (
    SURVEILLANCE_END_HOUR,
    SURVEILLANCE_START_HOUR,
    bar_tooltip,
    format_hour_label,
)
from shared.launcher.todo_page import TodoControls, TodoItem, TodoPage, build_soon_card
from shared.launcher.tutor_screen import (
    TUTOR_AI_DESCRIPTION,
    TUTOR_AI_TITLE,
    TutorControls,
    build_tutor_screen,
    tutor_tile,
)
from shared.launcher.widgets import (
    Card,
    FramelessWindowBody,
    HourlyBars,
    LabeledProgress,
    TimelineBar,
    ToggleSwitch,
    build_module_breadcrumb,
    build_module_header,
    build_page_header,
    build_settings_row,
    build_settings_section,
    make_button,
    make_icon_badge,
    make_label,
    make_paragraph,
    make_pill,
    make_status_pill,
    scrollbar_style,
    style_frame,
)
from shared.launcher.writing_coach_screen import (
    WRITING_AI_DESCRIPTION,
    WRITING_AI_TITLE,
    WritingCoachControls,
    build_writing_coach_screen,
)
from shared.module_status import ModuleStatus
from shared.ui_theme import icons
from shared.ui_theme.theme import THEMES, Theme, theme_manager

WINDOW_MIN_WIDTH = 980
WINDOW_MIN_HEIGHT = 680
CURRENT_PLAN = Plan.FREE
# Fréquence de rafraîchissement du bilan réel (sans effet si `summary_provider`
# n'est pas fourni, voir `HomeWindow.__init__`) — assez réactif pour un bilan
# qui évolue en continu, sans reconstruire l'écran trop souvent (`_rebuild()`
# recrée tout l'arbre de widgets, pas une mise à jour incrémentale, choix
# KISS/YAGNI déjà acté pour ce fichier).
SUMMARY_REFRESH_INTERVAL_MS = 15_000
SCREEN_HOME = "home"
SCREEN_SETTINGS = "settings"
SCREEN_MODULES = "modules"
SCREEN_OVERVIEW = "overview"
MODULE_FILTER_ALL = "all"
MODULE_FILTER_ACTIVE = "active"
MODULE_FILTER_SOON = "soon"
MODULE_FILTER_LOCKED = "locked"
ALERT_THRESHOLD_LABEL_DEFAULT = "1 h 00"
# Titre de page le plus large affiché dans "Toujours du travail" (coupé au-delà).
_WORK_ITEM_MAX_WIDTH_PX = 480
# Valeurs qui doivent rester synchronisées avec les membres de
# `modules.focus_guard.mode.FocusMode` (`.value` de chacun) — ce fichier ne
# l'importe jamais directement (Dependency Inversion, `shared/launcher`
# ignore `modules/focus_guard`), `main.py` fait la conversion dans les deux
# sens (voir `focus_mode_provider`/`on_focus_mode_changed` sur `HomeWindow`).
FOCUS_MODE_MONITORING = "monitoring"
FOCUS_MODE_POMODORO = "pomodoro"
FOCUS_MODE_DEEP_WORK = "deep_work"
# Idem pour `FocusGuard.surveillance_override` (`bool | None`, sans énumération
# côté métier) — converti vers/depuis ces 3 chaînes par `main.py` (voir
# `surveillance_override_provider`/`on_surveillance_override_changed`).
SURVEILLANCE_OVERRIDE_AUTO = "auto"
SURVEILLANCE_OVERRIDE_FORCED_ACTIVE = "forced_active"
SURVEILLANCE_OVERRIDE_FORCED_INACTIVE = "forced_inactive"
OVERVIEW_PERIOD_TODAY = "today"
OVERVIEW_PERIOD_WEEK = "week"
OVERVIEW_PERIOD_MONTH = "month"
OVERVIEW_DAY_START_HOUR = 9
OVERVIEW_DAY_END_HOUR = 20
SCREEN_CONSENTS = "consents"
SCREEN_TODO = "todo"
SCREEN_CALENDAR = "calendar"
SCREEN_FOCUS_GUARD_DETAIL = "focus_guard_detail"
SCREEN_WRITING_COACH_DETAIL = "writing_coach_detail"
SCREEN_ARTICLE_READER_DETAIL = "article_reader_detail"
SCREEN_TUTOR_DETAIL = "tutor_detail"
SCREEN_EMAIL_COACH_DETAIL = "email_coach_detail"
SCREEN_PORTFOLIO_DETAIL = "portfolio_detail"
SCREEN_ACTIONS_DETAIL = "actions_detail"
SCREEN_FINANCE_DETAIL = "finance_detail"
# Page de réglages de chaque module décrit par `ModuleControls`.
_MODULE_SCREENS = {
    WRITING_COACH_KEY: SCREEN_WRITING_COACH_DETAIL,
    EMAIL_COACH_KEY: SCREEN_EMAIL_COACH_DETAIL,
    ARTICLE_READER_KEY: SCREEN_ARTICLE_READER_DETAIL,
    TUTOR_KEY: SCREEN_TUTOR_DETAIL,
    PORTFOLIO_KEY: SCREEN_PORTFOLIO_DETAIL,
    AUTONOMOUS_ACTIONS_KEY: SCREEN_ACTIONS_DETAIL,
    FINANCE_TRACKER_KEY: SCREEN_FINANCE_DETAIL,
}
# Leur page montre autre chose que des réglages, et se met à jour seule.
_OWN_PAGES = (PORTFOLIO_KEY, AUTONOMOUS_ACTIONS_KEY, FINANCE_TRACKER_KEY)
# Accord demandé par chacun : titre et description (textes sources en français). Email Coach
# n'en a pas à lui : il partage celui de Writing Coach.
_AI_CONSENTS = {
    WRITING_COACH_KEY: (WRITING_AI_TITLE, WRITING_AI_DESCRIPTION),
    ARTICLE_READER_KEY: (READING_AI_TITLE, READING_AI_DESCRIPTION),
    TUTOR_KEY: (TUTOR_AI_TITLE, TUTOR_AI_DESCRIPTION),
    AUTONOMOUS_ACTIONS_KEY: (ACTIONS_AI_TITLE, ACTIONS_AI_DESCRIPTION),
}
MARKET_DATA_TITLE = "Cours et chiffres de la bourse"
MARKET_DATA_DESCRIPTION = (
    "Toutes les quatre heures, Iris demande à GitHub ses fichiers communs, les mêmes pour tout le "
    "monde. GitHub voit l'adresse Internet de ton PC. Ton portefeuille et tes recherches ne "
    "partent jamais. Ouvrir la fiche d'une société américaine demande les comptes de tout son "
    "métier : GitHub peut voir ce métier, jamais la société. L'éteindre met le module en pause."
)
DANGER_TEXT = "#DC2626"
POMODORO_WORK_MIN_DEFAULT = 25
POMODORO_SHORT_BREAK_MIN_DEFAULT = 5
POMODORO_LONG_BREAK_MIN_DEFAULT = 15
POMODORO_WORK_DURATION_MIN_MINUTES = 5
POMODORO_WORK_DURATION_MAX_MINUTES = 60
POMODORO_SESSIONS_PER_CYCLE_DEFAULT = 4
POMODORO_CYCLES_DEFAULT = 1
# Même borne que `modules.focus_guard.constants.POMODORO_MAX_COUNT` (voir
# `FOCUS_MODE_*` ci-dessus pour la raison de ne pas l'importer).
POMODORO_MAX_COUNT = 12
POPUP_AUTO_CLOSE_SEC_DEFAULT = 20

_FRENCH_WEEKDAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
_FRENCH_MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
_ENGLISH_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_ENGLISH_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# Hauteur relative (0..1) de chaque barre horaire + "nature" (clé de couleur
# résolue via le thème actif dans `_build_hourly_card`, jamais une couleur
# figée) + durée formatée (ex. "41 min", alimente l'info-bulle au survol).
_HourlyBar = tuple[float, str, str]

_PLACEHOLDER_HOURLY_BARS: tuple[_HourlyBar, ...] = (
    (54 / 96, "low", "34 min"),
    (72 / 96, "mid", "45 min"),
    (84 / 96, "high", "52 min"),
    (30 / 96, "distracted", "19 min"),
    (62 / 96, "mid", "39 min"),
    (80 / 96, "high", "50 min"),
    (68 / 96, "mid", "42 min"),
    (12 / 96, "empty", "0 min"),
    (12 / 96, "empty", "0 min"),
    (12 / 96, "empty", "0 min"),
    (12 / 96, "empty", "0 min"),
)


@dataclass(frozen=True)
class DailySummaryView:
    """Bilan du jour affiché sur l'écran d'accueil.

    Contrat de présentation (Dependency Inversion) : `shared/launcher` ne
    dépend jamais de `modules/focus_guard` directement. `main.py`
    (composition root) construit ce type à partir du vrai `DailySummary`
    (`modules/focus_guard/entities/activity_summary.py`) et de l'état
    Pomodoro courant, puis l'injecte via `HomeWindow(summary_provider=...)`.
    """

    focus_percent: int
    focused_time_label: str
    # Total de la veille, à côté de celui du jour (écran "Bilan").
    yesterday_focused_label: str
    distracted_time_label: str
    focused_seconds: int
    distracted_seconds: int
    pomodoro_session: int
    pomodoro_sessions_per_cycle: int
    minutes_to_break: int
    hourly_bars: tuple[_HourlyBar, ...]
    productive_apps: tuple[tuple[str, str, float], ...]
    distractions: tuple[tuple[str, str, float], ...]
    distraction_count: int
    # `(heure "14:32", nature de l'événement, libellé d'application)`. La
    # nature est l'une des constantes `EVENT_KIND_*` ci-dessous — jamais
    # `modules.focus_guard.entities.event_log.EventKind` importé ici
    # (Dependency Inversion, comme `FOCUS_MODE_*`/`modules.focus_guard.mode`).
    events: tuple[tuple[str, str, str], ...] = field(default_factory=tuple)
    # Heure de la 1re barre de `hourly_bars`, et phase Pomodoro (voir
    # `qml_data_adapter.POMODORO_PHASE_*`).
    first_hour: int = SURVEILLANCE_START_HOUR
    pomodoro_phase: str = POMODORO_PHASE_WORK
    pomodoro_cycle: int = 1
    pomodoro_cycles: int = 1


_PLACEHOLDER_SUMMARY = DailySummaryView(
    focus_percent=85,
    focused_time_label="3 h 48",
    yesterday_focused_label="3 h 26",
    distracted_time_label="41 min",
    focused_seconds=3 * 3600 + 48 * 60,
    distracted_seconds=41 * 60,
    pomodoro_session=3,
    pomodoro_sessions_per_cycle=4,
    minutes_to_break=12,
    hourly_bars=_PLACEHOLDER_HOURLY_BARS,
    productive_apps=(
        ("VS Code", "2 h 10", 1.0),
        ("Chrome · docs", "48 min", 0.46),
        ("Terminal", "26 min", 0.24),
    ),
    distractions=(
        ("Instagram", "18 min", 1.0),
        ("YouTube", "12 min", 0.58),
        ("Reddit", "7 min", 0.34),
    ),
    distraction_count=6,
    events=(
        ("16:42", "alert_sent", "Instagram"),
        ("14:05", "ai_confirmed_productive", "Documentation Python"),
        ("11:20", "ai_confirmed_distracting", "YouTube"),
    ),
)


@dataclass(frozen=True)
class RangeSummaryView:
    """Bilan sur une période de plusieurs jours (Semaine/Mois) affiché sur l'écran "Bilan".

    Sous-ensemble volontairement réduit de `DailySummaryView` : le Pomodoro
    (cycle en cours) et la chronologie horaire n'ont pas de sens agrégés sur
    plusieurs jours — ces deux cartes restent câblées sur `DailySummaryView`
    quelle que soit la période affichée (voir `HomeWindow._build_overview_screen`).
    """

    focus_percent: int
    focused_time_label: str
    distracted_time_label: str
    distraction_count: int
    # `(jour, valeur relative 0..1, "kind", durée formatée)`, un par jour de
    # la fenêtre, dans l'ordre chronologique — même vocabulaire de "kind" que
    # `DailySummaryView.hourly_bars` (voir `_build_overview_days_chart`).
    day_bars: tuple[tuple[date, float, str, str], ...]
    productive_apps: tuple[tuple[str, str, float], ...]
    distractions: tuple[tuple[str, str, float], ...]


_PLACEHOLDER_DAY_BARS: tuple[tuple[date, float, str, str], ...] = tuple(
    (date(2026, 12, 8) + timedelta(days=offset), value, kind, duration)
    for offset, (value, kind, duration) in enumerate(
        (
            (0.62, "mid", "2 h 58"),
            (0.78, "high", "3 h 44"),
            (0.45, "low", "2 h 09"),
            (0.81, "high", "3 h 53"),
            (0.35, "distracted", "1 h 40"),
            (0.1, "empty", "0 min"),
            (0.58, "mid", "2 h 47"),
        )
    )
)

_PLACEHOLDER_RANGE_SUMMARY = RangeSummaryView(
    focus_percent=72,
    focused_time_label="18 h 40",
    distracted_time_label="4 h 05",
    distraction_count=23,
    day_bars=_PLACEHOLDER_DAY_BARS,
    productive_apps=_PLACEHOLDER_SUMMARY.productive_apps,
    distractions=_PLACEHOLDER_SUMMARY.distractions,
)

# Consentements demandés par des modules pas encore codés (écran
# "Consentements") : clé d'icône, nom du consentement, description, nom du
# module demandeur, plan de ce module. Valeurs de présentation.
_PLACEHOLDER_REQUESTED_CONSENTS: tuple[tuple[str, str, str, str, Plan], ...] = (
    (
        "microphone",
        "Micro pendant tes appels",
        "Transcrire tes appels en direct.",
        "Call Assistant",
        Plan.PRO,
    ),
    ("meeting", "Calendrier", "Préparer les réunions à venir.", "Meeting Prep", Plan.PRO),
)

# Pages qui se mettent à jour seules, et ne montrent rien des bilans : les reconstruire ferait
# perdre la tâche en cours d'écriture, ou le mois choisi.
_SELF_UPDATING_SCREENS = (
    SCREEN_TODO,
    SCREEN_CALENDAR,
    *(_MODULE_SCREENS[key] for key in _OWN_PAGES),
)


def _plan_badge_colors(theme: Theme, plan: Plan) -> tuple[str, str]:
    """Couleurs (texte, fond) du badge de plan, selon le thème actif.

    Args:
        theme: Thème actif.
        plan: Plan dont on veut le badge.

    Returns:
        Le couple `(couleur_texte, couleur_fond)`.
    """
    if plan is Plan.FREE:
        return theme.plan_free_text, theme.plan_free_bg
    if plan is Plan.PRO:
        return theme.plan_pro_text, theme.plan_pro_bg
    return theme.plan_premium_text, theme.plan_premium_bg


def _format_datetime(moment: datetime) -> str:
    """Formate une date/heure selon la langue courante.

    Args:
        moment: Date/heure à formater.

    Returns:
        La chaîne formatée, ex. "Mercredi 14 octobre · 12:18" ou
        "Wednesday, October 14 · 12:18".
    """
    if translator.language == "en":
        weekday = _ENGLISH_WEEKDAYS[moment.weekday()]
        month = _ENGLISH_MONTHS[moment.month - 1]
        return f"{weekday}, {month} {moment.day} · {moment.strftime('%H:%M')}"
    weekday = _FRENCH_WEEKDAYS[moment.weekday()]
    month = _FRENCH_MONTHS[moment.month - 1]
    return f"{weekday} {moment.day} {month} · {moment.strftime('%H:%M')}"


def _format_weekday_short(day: date) -> str:
    """Initiale du jour de la semaine, selon la langue (axe du graphique "Jour par jour")."""
    names = _ENGLISH_WEEKDAYS if translator.language == "en" else _FRENCH_WEEKDAYS
    return names[day.weekday()][0]


def _format_weekday_full(day: date) -> str:
    """Nom complet du jour de la semaine, selon la langue (info-bulle du graphique)."""
    names = _ENGLISH_WEEKDAYS if translator.language == "en" else _FRENCH_WEEKDAYS
    return names[day.weekday()]


def _scrollarea_stylesheet(theme: Theme) -> str:
    """Construit le style de la zone défilante : ascenseur fin et arrondi.

    Remplace le chrome natif de Windows (coins carrés, boutons fléchés) par
    un ascenseur minimal façon overlay, cohérent avec le reste du design
    (aucun widget à bord pointu).
    """
    return (
        f"QScrollArea {{ background-color: {theme.bg_app}; border: none; }}{scrollbar_style(theme)}"
    )


class HomeWindow(QMainWindow):
    """Fenêtre d'accueil d'Iris."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        summary_provider: Callable[[], DailySummaryView] | None = None,
        weekly_summary_provider: Callable[[], RangeSummaryView] | None = None,
        monthly_summary_provider: Callable[[], RangeSummaryView] | None = None,
        ai_consent_provider: Callable[[], bool] | None = None,
        on_ai_consent_toggled: Callable[[bool], None] | None = None,
        focus_guard_running_provider: Callable[[], bool] | None = None,
        surveillance_active_provider: Callable[[], bool] | None = None,
        alert_threshold_provider: Callable[[], str] | None = None,
        on_focus_guard_running_toggled: Callable[[bool], None] | None = None,
        focus_mode_provider: Callable[[], str] | None = None,
        on_focus_mode_changed: Callable[[str], None] | None = None,
        office_hours_provider: Callable[[], tuple[int, int]] | None = None,
        on_office_hours_changed: Callable[[int, int], None] | None = None,
        surveillance_override_provider: Callable[[], str] | None = None,
        on_surveillance_override_changed: Callable[[str], None] | None = None,
        pomodoro_durations_provider: Callable[[], tuple[int, int, int]] | None = None,
        on_pomodoro_durations_changed: Callable[[int, int, int], None] | None = None,
        pomodoro_cycles_provider: Callable[[], tuple[int, int]] | None = None,
        on_pomodoro_cycles_changed: Callable[[int, int], None] | None = None,
        popup_auto_close_provider: Callable[[], int] | None = None,
        on_popup_auto_close_changed: Callable[[int], None] | None = None,
        end_of_day_summary_enabled_provider: Callable[[], bool] | None = None,
        on_end_of_day_summary_toggled: Callable[[bool], None] | None = None,
        break_reminder_enabled_provider: Callable[[], bool] | None = None,
        on_break_reminder_toggled: Callable[[bool], None] | None = None,
        autostart_enabled_provider: Callable[[], bool] | None = None,
        on_autostart_toggled: Callable[[bool], None] | None = None,
        on_clear_cache: Callable[[], None] | None = None,
        work_list_provider: Callable[[], tuple[str, ...]] | None = None,
        on_work_item_removed: Callable[[str], None] | None = None,
        on_history_cleared: Callable[[], bool] | None = None,
        on_replay_onboarding: Callable[[], None] | None = None,
        minimize_to_tray_on_close: bool = True,
        on_minimize_to_tray_toggled: Callable[[bool], None] | None = None,
        writing_coach: WritingCoachControls | None = None,
        article_reader: ArticleReaderControls | None = None,
        tutor: TutorControls | None = None,
        email_coach: AiModuleControls | None = None,
        portfolio: PortfolioControls | None = None,
        actions: ActionsControls | None = None,
        finance: FinanceControls | None = None,
        todo: TodoControls | None = None,
        calendar: CalendarControls | None = None,
        agenda_accounts: AccountControls | None = None,
    ) -> None:
        """Construit la fenêtre et son contenu.

        `shared/launcher` ne dépend jamais de `modules/focus_guard`
        directement (Dependency Inversion) : les providers/callbacks sont la
        seule façon dont de vraies données ou actions entrent dans cette
        fenêtre — `main.py` (composition root) les fournit. Sans eux (ex.
        `scripts/dev_home_window.py`), l'écran reste un gabarit de présentation.

        Args:
            parent: Widget parent, le cas échéant.
            summary_provider: Source du bilan du jour réel. `None` garde les
                valeurs de présentation.
            weekly_summary_provider: Source du bilan réel des 7 derniers
                jours (onglet "Semaine" de l'écran "Bilan"). `None` garde les
                valeurs de présentation.
            monthly_summary_provider: Source du bilan réel des 30 derniers
                jours (onglet "Mois" de l'écran "Bilan"). `None` garde les
                valeurs de présentation.
            ai_consent_provider: Source de l'état réel du consentement de
                classification IA (niveau 2). `None` affiche la ligne comme
                accordée, sans bascule possible.
            on_ai_consent_toggled: Appelé avec le nouvel état quand
                l'utilisateur bascule ce consentement depuis l'écran
                "Consentements" ou le bandeau d'incitation de l'Accueil.
            focus_guard_running_provider: Source de l'état réel de la boucle
                de surveillance Focus Guard (en pause ou non). `None` affiche
                toujours "actif", sans bascule possible.
            surveillance_active_provider: Lit si les distractions déclenchent
                une alerte en ce moment (voir `_surveillance_label`).
            alert_threshold_provider: Source du seuil d'alerte réel du mode
                courant, déjà formaté ("5 min").
            on_focus_guard_running_toggled: Appelé avec le nouvel état quand
                l'utilisateur met Focus Guard en pause ou le relance.
            focus_mode_provider: Source du mode réel (`FOCUS_MODE_MONITORING`/
                `_POMODORO`/`_DEEP_WORK`). `None` affiche toujours "Libre",
                sans bascule possible.
            on_focus_mode_changed: Appelé avec le nouveau mode quand
                l'utilisateur le change (bascule Deep Work de la sidebar, ou
                sélecteur de mode de l'écran détail Focus Guard).
            office_hours_provider: Source de la plage horaire réelle
                `(heure_début, heure_fin)`. `None` garde les valeurs de
                présentation (`SURVEILLANCE_START_HOUR`/`_END_HOUR`).
            on_office_hours_changed: Appelé avec `(heure_début, heure_fin)`
                quand l'utilisateur change l'un des deux champs de l'écran
                détail Focus Guard.
            surveillance_override_provider: Source du forçage manuel réel
                (`SURVEILLANCE_OVERRIDE_AUTO`/`_FORCED_ACTIVE`/
                `_FORCED_INACTIVE`). `None` garde `_AUTO`, sans bascule
                possible.
            on_surveillance_override_changed: Appelé avec la nouvelle valeur
                quand l'utilisateur bascule l'une des 2 cases "Forcer..." de
                l'écran détail Focus Guard.
            pomodoro_durations_provider: Source des durées réelles (minutes)
                `(travail, pause courte, pause longue)`. `None` garde les
                valeurs de présentation.
            on_pomodoro_durations_changed: Appelé avec les 3 durées (minutes)
                quand l'utilisateur en change une.
            pomodoro_cycles_provider: Source du réglage réel `(sessions par
                cycle, nombre de cycles)`. `None` garde les valeurs de
                présentation.
            on_pomodoro_cycles_changed: Appelé avec ces 2 valeurs quand
                l'utilisateur en change une.
            popup_auto_close_provider: Source du délai réel (secondes) de
                fermeture automatique des popups. `None` garde la valeur de
                présentation.
            on_popup_auto_close_changed: Appelé avec le nouveau délai
                (secondes) quand l'utilisateur le change.
            end_of_day_summary_enabled_provider: Source de l'état réel du
                popup récapitulatif de fin de journée. `None` affiche la
                ligne comme activée, sans bascule réelle.
            on_end_of_day_summary_toggled: Appelé avec le nouvel état quand
                l'utilisateur bascule ce réglage (écran "Bilan" ou page de
                réglages de Focus Guard — même ligne réutilisée aux 2 endroits).
            break_reminder_enabled_provider: Source de l'état réel du rappel
                de pause. `None` affiche la ligne comme activée, sans
                bascule réelle.
            on_break_reminder_toggled: Appelé avec le nouvel état quand
                l'utilisateur bascule ce réglage (page de réglages de
                Focus Guard).
            autostart_enabled_provider: Source de l'état réel du lancement
                d'Iris au démarrage de Windows (`shared.app_autostart`).
                `None` affiche la ligne comme activée, sans bascule réelle.
            on_autostart_toggled: Appelé avec le nouvel état quand
                l'utilisateur bascule ce réglage depuis l'écran "Réglages".
            on_clear_cache: Appelé après confirmation explicite de
                l'utilisateur (réglage "Vider le cache", écran "Réglages").
                Vide le cache de verdicts IA de tous les modules qui en ont
                un (Focus Guard aujourd'hui, voir `main.py`). `None` masque
                le réglage.
            work_list_provider: Source des pages et applis marquées « C'est du
                travail ». `None` = liste vide.
            on_work_item_removed: Appelé avec l'élément que l'utilisateur
                retire de cette liste (écran détail Focus Guard).
            on_history_cleared: Efface tout l'historique de Focus Guard, après
                confirmation. Rend faux si c'est impossible. `None` masque le
                bouton.
            on_replay_onboarding: Appelé quand l'utilisateur demande à revoir
                la présentation de premier lancement (réglage "Revoir la
                présentation", écran "Réglages"). `None` masque le réglage.
            minimize_to_tray_on_close: Valeur initiale de "Réduire dans la
                barre des tâches à la fermeture" (voir `closeEvent`).
                `True` par défaut (comportement réel, piloté ensuite par le
                réglage). À mettre à `False` pour un usage sans icône
                système (ex. `scripts/dev_home_window.py`), sans quoi fermer
                la fenêtre la masque indéfiniment au lieu de quitter.
            on_minimize_to_tray_toggled: Appelé avec le nouvel état quand
                l'utilisateur bascule ce réglage.
            writing_coach: Module Writing Coach, `None` là où il n'existe pas
                encore (affiché « Bientôt disponible »).
            article_reader: Module Article Reader, idem.
            tutor: Module Tutor, idem.
            email_coach: Module Email Coach, idem.
            portfolio: Module Portfolio, idem. Sans lui, pas de pages « Idées » et « Actions et
                ETF ».
            actions: Module Autonomous Actions, idem.
            finance: Module Finance Tracker, idem.
            todo: Tâches, devoirs et examens. `None` : pas de page « À faire ».
            calendar: Agendas importés. `None`, ou pas de `todo` : pas de page « Calendrier ».
            agenda_accounts: Comptes Google et Outlook, `None` s'il n'y en a pas.
        """
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setMinimumSize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        self.resize(1180, 800)
        self._summary_provider = summary_provider
        self._weekly_summary_provider = weekly_summary_provider
        self._monthly_summary_provider = monthly_summary_provider
        self._ai_consent_provider = ai_consent_provider
        self._on_ai_consent_toggled_callback = on_ai_consent_toggled
        self._focus_guard_running_provider = focus_guard_running_provider
        self._surveillance_active_provider = surveillance_active_provider
        self._alert_threshold_provider = alert_threshold_provider
        self._on_focus_guard_running_toggled_callback = on_focus_guard_running_toggled
        self._focus_mode_provider = focus_mode_provider
        self._on_focus_mode_changed_callback = on_focus_mode_changed
        self._office_hours_provider = office_hours_provider
        self._on_office_hours_changed_callback = on_office_hours_changed
        self._surveillance_override_provider = surveillance_override_provider
        self._on_surveillance_override_changed_callback = on_surveillance_override_changed
        self._pomodoro_durations_provider = pomodoro_durations_provider
        self._on_pomodoro_durations_changed_callback = on_pomodoro_durations_changed
        self._pomodoro_cycles_provider = pomodoro_cycles_provider
        self._on_pomodoro_cycles_changed_callback = on_pomodoro_cycles_changed
        self._popup_auto_close_provider = popup_auto_close_provider
        self._on_popup_auto_close_changed_callback = on_popup_auto_close_changed
        self._end_of_day_summary_enabled_provider = end_of_day_summary_enabled_provider
        self._on_end_of_day_summary_toggled_callback = on_end_of_day_summary_toggled
        self._break_reminder_enabled_provider = break_reminder_enabled_provider
        self._on_break_reminder_toggled_callback = on_break_reminder_toggled
        self._autostart_enabled_provider = autostart_enabled_provider
        self._on_autostart_toggled_callback = on_autostart_toggled
        self._on_clear_cache_callback = on_clear_cache
        self._work_list_provider = work_list_provider
        self._on_work_item_removed_callback = on_work_item_removed
        self._on_history_cleared = on_history_cleared
        self._is_history_stuck = False
        self._on_replay_onboarding_callback = on_replay_onboarding
        # Décide si `closeEvent` masque la fenêtre (Iris continue en
        # arrière-plan, voir `shared.launcher.tray_icon.AppTrayIcon`) ou ferme
        # réellement l'app.
        self._minimize_to_tray_on_close = minimize_to_tray_on_close
        self._on_minimize_to_tray_toggled_callback = on_minimize_to_tray_toggled
        self._summary = self._fetch_summary()
        self._weekly_summary = self._fetch_weekly_summary()
        self._monthly_summary = self._fetch_monthly_summary()
        self._ai_consent_granted = (
            self._ai_consent_provider() if self._ai_consent_provider is not None else True
        )
        self._focus_guard_running = (
            self._focus_guard_running_provider()
            if self._focus_guard_running_provider is not None
            else True
        )
        self._focus_mode = (
            self._focus_mode_provider()
            if self._focus_mode_provider is not None
            else FOCUS_MODE_MONITORING
        )
        self._office_hours = (
            self._office_hours_provider()
            if self._office_hours_provider is not None
            else (SURVEILLANCE_START_HOUR, SURVEILLANCE_END_HOUR)
        )
        self._surveillance_override = (
            self._surveillance_override_provider()
            if self._surveillance_override_provider is not None
            else SURVEILLANCE_OVERRIDE_AUTO
        )
        self._pomodoro_durations = (
            self._pomodoro_durations_provider()
            if self._pomodoro_durations_provider is not None
            else (
                POMODORO_WORK_MIN_DEFAULT,
                POMODORO_SHORT_BREAK_MIN_DEFAULT,
                POMODORO_LONG_BREAK_MIN_DEFAULT,
            )
        )
        self._pomodoro_cycles = (
            self._pomodoro_cycles_provider()
            if self._pomodoro_cycles_provider is not None
            else (POMODORO_SESSIONS_PER_CYCLE_DEFAULT, POMODORO_CYCLES_DEFAULT)
        )
        self._popup_auto_close_s = (
            self._popup_auto_close_provider()
            if self._popup_auto_close_provider is not None
            else POPUP_AUTO_CLOSE_SEC_DEFAULT
        )
        self._end_of_day_summary_enabled = (
            self._end_of_day_summary_enabled_provider()
            if self._end_of_day_summary_enabled_provider is not None
            else True
        )
        self._break_reminder_enabled = (
            self._break_reminder_enabled_provider()
            if self._break_reminder_enabled_provider is not None
            else True
        )
        self._autostart_enabled = (
            self._autostart_enabled_provider()
            if self._autostart_enabled_provider is not None
            else True
        )
        self._writing_coach, self._email_coach = writing_coach, email_coach
        self._todo = todo
        self._calendar = calendar
        self._agenda_accounts = agenda_accounts
        # Jour choisi dans le calendrier pour la prochaine tâche.
        self._todo_start: date | TodoItem | None = None
        self._article_reader, self._tutor = article_reader, tutor
        self._portfolio, self._actions, self._finance = portfolio, actions, finance
        # Avant tout écran : changer de page ou de thème n'efface pas ce qu'elle a répondu.
        self._statement_draft = None if finance is None else StatementDraft(finance)
        self._ai_modules: dict[str, AiModuleControls] = {}
        if writing_coach is not None:
            self._ai_modules[WRITING_COACH_KEY] = writing_coach
        if article_reader is not None:
            self._ai_modules[ARTICLE_READER_KEY] = article_reader
        if tutor is not None:
            self._ai_modules[TUTOR_KEY] = tutor
        if email_coach is not None:
            self._ai_modules[EMAIL_COACH_KEY] = email_coach
        if actions is not None:
            self._ai_modules[AUTONOMOUS_ACTIONS_KEY] = actions
        self._modules: dict[str, ModuleControls] = {**self._ai_modules}
        if portfolio is not None:
            self._modules[PORTFOLIO_KEY] = portfolio
        if finance is not None:
            self._modules[FINANCE_TRACKER_KEY] = finance
        self._catalog = build_catalog(self._modules)
        self._theme: Theme = theme_manager.current
        self._active_screen = SCREEN_HOME
        self._module_filter = MODULE_FILTER_ALL
        self._overview_period = OVERVIEW_PERIOD_TODAY
        # `True` dès que l'anneau/les barres QML de l'Accueil ont joué leur
        # animation d'entrée une première fois — sans ça, `_rebuild()` (voir
        # sa docstring) la relancerait à chaque rafraîchissement silencieux
        # des données, toutes les 15 s (voir `_build_hero_qml`).
        self._qml_intro_played = False
        # Posée par `_build_ui()` à chaque (re)construction — permet à
        # `_rebuild()` de conserver la position de défilement (voir son
        # docstring) : sans ça, `_build_ui()` recrée un `QScrollArea` tout
        # neuf (position 0) à chaque bascule de réglage, y compris le
        # rafraîchissement silencieux toutes les 15 s (`_refresh_timer`) —
        # l'utilisateur se retrouvait ramené en haut de page en lisant plus
        # bas, ou un sursaut visible en bout de page pendant un défilement
        # actif (retour de Gaston, 2026-12-16).
        self._scroll_area: QScrollArea | None = None
        # Demande tapée dans Autonomous Actions, pas encore envoyée : elle attend le retour.
        self._actions_screen: ActionsScreen | None = None
        self._actions_unsent = UnsentRequest()
        # État du filtre anti-sursaut de `eventFilter` (voir sa docstring) :
        # signe du dernier delta de molette appliqué, et signe d'un delta
        # inversé déjà ignoré une fois (en attente de confirmation).
        self._last_wheel_sign: int | None = None
        self._pending_reversal_sign: int | None = None
        theme_manager.theme_changed.connect(self._on_theme_changed)
        translator.language_changed.connect(self._on_language_changed)
        self._build_ui()
        self._scheduled_refresh = QTimer(self)
        self._scheduled_refresh.setSingleShot(True)
        self._scheduled_refresh.timeout.connect(self._refresh_live_data)
        if self._summary_provider is not None:
            self._refresh_timer = QTimer(self)
            self._refresh_timer.setInterval(SUMMARY_REFRESH_INTERVAL_MS)
            self._refresh_timer.timeout.connect(self._refresh_live_data)
            self._refresh_timer.start()

    def _fetch_summary(self) -> DailySummaryView:
        """Lit le bilan courant (réel si `summary_provider` est fourni, sinon le gabarit)."""
        if self._summary_provider is not None:
            return self._summary_provider()
        return _PLACEHOLDER_SUMMARY

    def _fetch_weekly_summary(self) -> RangeSummaryView:
        """Lit le bilan des 7 derniers jours (réel si fourni, sinon le gabarit)."""
        if self._weekly_summary_provider is not None:
            return self._weekly_summary_provider()
        return _PLACEHOLDER_RANGE_SUMMARY

    def _fetch_monthly_summary(self) -> RangeSummaryView:
        """Lit le bilan des 30 derniers jours (réel si fourni, sinon le gabarit)."""
        if self._monthly_summary_provider is not None:
            return self._monthly_summary_provider()
        return _PLACEHOLDER_RANGE_SUMMARY

    def _overview_summary(self) -> DailySummaryView | RangeSummaryView:
        """Bilan affiché sur l'écran "Bilan", selon l'onglet de période actif.

        Réservé aux lectures communes aux deux types (`focus_percent`,
        `focused_time_label`, `distracted_time_label`, `distraction_count`,
        `productive_apps`, `distractions`) — le Pomodoro et la chronologie
        horaire restent lus directement sur `self._summary` (voir
        `RangeSummaryView`).
        """
        if self._overview_period == OVERVIEW_PERIOD_WEEK:
            return self._weekly_summary
        if self._overview_period == OVERVIEW_PERIOD_MONTH:
            return self._monthly_summary
        return self._summary

    def schedule_refresh(self) -> None:
        """Rafraîchit l'écran au prochain tour de boucle, quand l'état a changé hors de la fenêtre.

        Différé : plusieurs demandes dans la foulée ne coûtent qu'une
        reconstruction, jamais en plein traitement d'un clic (voir `_rebuild`).
        """
        self._scheduled_refresh.start(0)

    def _refresh_live_data(self) -> None:
        """Rafraîchit le bilan et l'état de consentement affichés, puis reconstruit l'écran.

        Ne tourne que si une source réelle a été injectée (voir `__init__`)
        — inutile de reconstruire périodiquement un simple gabarit statique.
        """
        # Reconstruire pendant une saisie ferait perdre le champ en cours.
        if isinstance(QApplication.focusWidget(), QAbstractSpinBox):
            return
        if self._active_screen not in _SELF_UPDATING_SCREENS:
            self._read_live_data()
            self._rebuild()
            return
        for todo in self.findChildren(TodoPage):
            todo.follow_day()
        for calendar in self.findChildren(CalendarPage):
            calendar.follow_day()

    def _read_live_data(self) -> None:
        """Relit ce que montrent l'Accueil et le Bilan : lent si l'historique est long."""
        self._summary = self._fetch_summary()
        self._weekly_summary = self._fetch_weekly_summary()
        self._monthly_summary = self._fetch_monthly_summary()
        if self._ai_consent_provider is not None:
            self._ai_consent_granted = self._ai_consent_provider()
        if self._focus_guard_running_provider is not None:
            self._focus_guard_running = self._focus_guard_running_provider()
        if self._focus_mode_provider is not None:
            self._focus_mode = self._focus_mode_provider()
        if self._office_hours_provider is not None:
            self._office_hours = self._office_hours_provider()
        if self._pomodoro_durations_provider is not None:
            self._pomodoro_durations = self._pomodoro_durations_provider()
        if self._pomodoro_cycles_provider is not None:
            self._pomodoro_cycles = self._pomodoro_cycles_provider()
        if self._popup_auto_close_provider is not None:
            self._popup_auto_close_s = self._popup_auto_close_provider()

    def _on_ai_consent_toggled(self, granted: bool) -> None:
        """Relaie la bascule du consentement IA vers `main.py`, puis rafraîchit l'écran."""
        self._ai_consent_granted = granted
        if self._on_ai_consent_toggled_callback is not None:
            self._on_ai_consent_toggled_callback(granted)
        self._rebuild()

    def _on_focus_guard_running_toggled(self, running: bool) -> None:
        """Relaie la pause/reprise de Focus Guard vers `main.py`, puis rafraîchit l'écran."""
        self._focus_guard_running = running
        if self._on_focus_guard_running_toggled_callback is not None:
            self._on_focus_guard_running_toggled_callback(running)
        self._rebuild()

    def _on_tile_toggled(self, key: str, running: bool) -> None:
        """Interrupteur d'une tuile de l'Accueil, différé (voir `_navigate_from_qml`)."""
        if key in self._modules:
            QTimer.singleShot(0, lambda: self._on_module_toggled(self._modules[key], running))
        else:
            QTimer.singleShot(0, lambda: self._on_focus_guard_running_toggled(running))

    def _on_tile_opened(self, key: str) -> None:
        """Bouton « Ouvrir » d'une tuile de l'Accueil."""
        open_window = self._window_opener(key)
        if open_window is not None:
            QTimer.singleShot(0, open_window)
            return
        self._navigate_from_qml(_MODULE_SCREENS.get(key, SCREEN_OVERVIEW))

    def open_module_settings(self, key: str) -> None:
        """Montre la page de réglages d'un module, à la demande de celui-ci."""
        self._navigate(_MODULE_SCREENS[key])

    def _window_opener(self, key: str) -> Callable[[], None] | None:
        """Ouvre la fenêtre propre au module, `None` s'il n'en a pas."""
        if key != TUTOR_KEY or self._tutor is None:
            return None
        return self._tutor.open_window

    def _on_module_toggled(self, module: ModuleControls, enabled: bool) -> None:
        module.set_enabled(enabled)
        self._rebuild()

    def _on_module_ai_consent_toggled(self, module: AiModuleControls, granted: bool) -> None:
        module.set_ai_consent(granted)
        self._rebuild()

    def _on_hands_free_toggled(self, listening: HandsFreeControls, on: bool) -> None:
        listening.set_on(on)
        self._rebuild()

    def _on_bank_consent_toggled(self, connection: BankControls, granted: bool) -> None:
        connection.set_allowed(granted)
        self._rebuild()

    def _is_surveillance_active(self) -> bool:
        if self._surveillance_active_provider is None:
            return True
        return self._surveillance_active_provider()

    def _surveillance_label(self) -> str:
        """Ce que fait Focus Guard en ce moment : alerter, seulement compter, ou rien."""
        if self._is_surveillance_active():
            # Ces modes sont surveillés à toute heure : afficher la plage serait faux.
            any_hour_modes = {
                FOCUS_MODE_POMODORO: tr("Pomodoro"),
                FOCUS_MODE_DEEP_WORK: tr("Deep Work"),
            }
            period = any_hour_modes.get(self._focus_mode, self._office_hours_label())
            return tr("Surveillance active · {hours}").format(hours=period)
        forced_off = self._surveillance_override == SURVEILLANCE_OVERRIDE_FORCED_INACTIVE
        if forced_off or not self._focus_guard_running:
            return tr("Surveillance en pause")
        return tr("Temps compté · alertes dès {hour}").format(
            hour=format_hour_label(self._office_hours[0])
        )

    def _office_hours_label(self, separator: str = "–") -> str:
        start_h, end_h = self._office_hours
        return f"{format_hour_label(start_h)}{separator}{format_hour_label(end_h)}"

    def _on_focus_mode_changed(self, mode: str) -> None:
        """Relaie le changement de mode Focus Guard vers `main.py`, puis rafraîchit l'écran."""
        self._focus_mode = mode
        if self._on_focus_mode_changed_callback is not None:
            self._on_focus_mode_changed_callback(mode)
        self._rebuild()

    def _on_office_hours_changed(self, start_h: int, end_h: int) -> None:
        """Relaie le changement d'horaires de bureau vers `main.py`, puis rafraîchit l'écran.

        Ignore silencieusement une combinaison invalide (`start_h >= end_h`,
        ex. pendant l'édition du 2e champ) plutôt que de la relayer : évite un
        aller-retour avec `main.py`/`FocusGuard.set_office_hours` pour un état
        transitoire qui ne sera de toute façon jamais appliqué (entrée venant
        de l'utilisateur, jamais fiable, voir `CLAUDE.md`).
        """
        if start_h >= end_h:
            return
        self._office_hours = (start_h, end_h)
        if self._on_office_hours_changed_callback is not None:
            self._on_office_hours_changed_callback(start_h, end_h)
        self._rebuild()

    def _on_surveillance_override_changed(self, override: str) -> None:
        """Relaie le changement de forçage de surveillance vers `main.py`, puis rafraîchit."""
        self._surveillance_override = override
        if self._on_surveillance_override_changed_callback is not None:
            self._on_surveillance_override_changed_callback(override)
        self._rebuild()

    def _on_pomodoro_durations_changed(
        self, work_min: int, short_break_min: int, long_break_min: int
    ) -> None:
        """Relaie le changement de durées Pomodoro vers `main.py`, puis rafraîchit l'écran."""
        self._pomodoro_durations = (work_min, short_break_min, long_break_min)
        if self._on_pomodoro_durations_changed_callback is not None:
            self._on_pomodoro_durations_changed_callback(work_min, short_break_min, long_break_min)
        self._rebuild()

    def _on_pomodoro_cycles_changed(self, sessions_per_cycle: int, cycles: int) -> None:
        """Relaie le changement de cycles Pomodoro vers `main.py`, puis rafraîchit l'écran."""
        self._pomodoro_cycles = (sessions_per_cycle, cycles)
        if self._on_pomodoro_cycles_changed_callback is not None:
            self._on_pomodoro_cycles_changed_callback(sessions_per_cycle, cycles)
        self._rebuild()

    def _on_popup_auto_close_changed(self, seconds: int) -> None:
        """Relaie le changement de délai de fermeture de popup vers `main.py`, puis rafraîchit."""
        self._popup_auto_close_s = seconds
        if self._on_popup_auto_close_changed_callback is not None:
            self._on_popup_auto_close_changed_callback(seconds)
        self._rebuild()

    def _on_end_of_day_summary_toggled(self, enabled: bool) -> None:
        """Relaie la bascule du résumé de fin de journée vers `main.py`, puis rafraîchit l'écran."""
        self._end_of_day_summary_enabled = enabled
        if self._on_end_of_day_summary_toggled_callback is not None:
            self._on_end_of_day_summary_toggled_callback(enabled)
        self._rebuild()

    def _on_break_reminder_toggled(self, enabled: bool) -> None:
        """Relaie la bascule du rappel de pause vers `main.py`, puis rafraîchit l'écran."""
        self._break_reminder_enabled = enabled
        if self._on_break_reminder_toggled_callback is not None:
            self._on_break_reminder_toggled_callback(enabled)
        self._rebuild()

    def _on_autostart_toggled(self, enabled: bool) -> None:
        """Relaie la bascule du lancement au démarrage vers `main.py`, puis rafraîchit l'écran."""
        self._autostart_enabled = enabled
        if self._on_autostart_toggled_callback is not None:
            self._on_autostart_toggled_callback(enabled)
        self._rebuild()

    def _on_minimize_to_tray_toggled(self, enabled: bool) -> None:
        """Mémorise si fermer la fenêtre doit la masquer (Iris continue en arrière-plan)."""
        self._minimize_to_tray_on_close = enabled
        if self._on_minimize_to_tray_toggled_callback is not None:
            self._on_minimize_to_tray_toggled_callback(enabled)
        self._rebuild()

    def _on_clear_cache_clicked(self) -> None:
        """Vide le cache de verdicts IA, après confirmation explicite.

        Jamais d'exécution silencieuse (CLAUDE.md). Retour de Gaston,
        2026-12-15 : réglage "Vider le cache" dans "Réglages", pour tous
        les modules qui en ont un (Focus Guard aujourd'hui, voir
        `on_clear_cache`/`main.py`).
        """
        if self._on_clear_cache_callback is None:
            return
        question = tr(
            "Iris redemandera à l'IA pour chaque application ou fenêtre déjà connue. Continuer ?"
        )
        if confirm(self, tr("Vider le cache"), question, tr("Vider")):
            self._on_clear_cache_callback()

    def _on_theme_changed(self, theme: Theme) -> None:
        """Réagit à un changement de thème : mémorise puis reconstruit."""
        self._theme = theme
        self._rebuild()

    def _on_language_changed(self, language: str) -> None:
        """Réagit à un changement de langue en reconstruisant l'écran."""
        self._rebuild()

    def _navigate(self, screen: str) -> None:
        """Change l'écran actif (déclenché par un clic dans la `Sidebar`)."""
        if screen == self._active_screen:
            return
        if self._active_screen in _SELF_UPDATING_SCREENS:
            # Rien n'a été relu tant que cette page était ouverte.
            self._read_live_data()
        self._active_screen = screen
        if self._scroll_area is not None:
            # Un écran s'ouvre par son début, et non à la hauteur de celui que l'on quitte.
            self._scroll_area.verticalScrollBar().setValue(0)
        self._rebuild()

    def _navigate_from_qml(self, screen: str) -> None:
        """Enrobe `_navigate` pour un callback branché directement sur un signal QML.

        Reporte l'appel à la prochaine itération de la boucle d'évènements
        (`QTimer.singleShot(0, ...)`) : voir la docstring de `_rebuild` — un
        clic QML réel (sidebar, tuile de module) qui appelle `_navigate`
        *synchroniquement* fait planter l'app, car `_rebuild()` détruirait
        alors le `QQuickWidget` en train de distribuer ce même clic. À
        utiliser pour tout nouveau callback de ce type (`on_nav_requested`,
        `on_open_module`...), jamais pour un bouton Qt Widgets classique
        (`QPushButton.clicked`), qui n'a pas ce risque.
        """
        QTimer.singleShot(0, lambda: self._navigate(screen))

    def _set_module_filter(self, filter_key: str) -> None:
        """Change le filtre actif de l'écran "Modules"."""
        if filter_key == self._module_filter:
            return
        self._module_filter = filter_key
        self._rebuild()

    def _set_overview_period(self, period: str) -> None:
        """Change la période affichée sur l'écran "Bilan"."""
        if period == self._overview_period:
            return
        self._overview_period = period
        self._rebuild()

    def changeEvent(self, event: QEvent) -> None:
        """Resynchronise l'icône agrandir/restaurer sur tout changement d'état.

        `window.showMaximized()` appelé juste après `show()` (voir
        `scripts/dev_home_window.py`) ne redéclenche pas le `showEvent` de
        `TitleBarQmlWidget` — celui-ci a déjà eu lieu pendant `show()`, avant
        que la fenêtre soit réellement agrandie. Sans ce relais, l'icône reste
        figée sur "agrandir" au tout premier lancement en plein écran.
        """
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._title_bar.sync_maximize_icon()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Masque la fenêtre au lieu de la fermer, si "Réduire dans la barre des tâches" est actif.

        Voir "Réduire dans la barre des tâches à la fermeture" dans les
        Réglages (`_build_general_settings_section`).

        Focus Guard continue de tourner en arrière-plan (`main.py` ne quitte
        pas l'app à la fermeture de la dernière fenêtre, voir
        `QApplication.setQuitOnLastWindowClosed(False)`) — seule l'action
        "Quitter" de l'icône système (`shared.launcher.tray_icon.AppTrayIcon`)
        ferme réellement Iris. Retour de Gaston, 2026-12-15 : "je veux que
        l'app continue en arrière-plan" quand on ferme la fenêtre.
        """
        if self._minimize_to_tray_on_close:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Absorbe le sursaut d'un delta de molette isolé et inversé en bordure.

        Diagnostiqué avec Gaston le 2026-12-17 (voir `.claude/registry.md`) :
        son geste de défilement au trackpad arrive en simples `QWheelEvent`
        classiques (pas un geste `QScroller` — `phase()` vaut toujours
        `NoScrollPhase`, `pixelDelta()` toujours nul). Juste après avoir
        atteint le haut/bas du contenu en poursuivant le geste, le pilote du
        trackpad envoie un unique `angleDelta` de signe opposé (ex. un
        `-473` suivi d'un `+1027` isolé alors que la barre était déjà à sa
        valeur max), qui fait sauter la vue loin de cette bordure — un
        artefact matériel, pas une animation Qt.

        Tant que la barre est déjà en butée, le premier delta de signe
        opposé est ignoré ; un vrai changement de sens se confirme par un
        2e delta cohérent, qui passe normalement (retard d'un seul "cran",
        imperceptible).
        """
        if (
            isinstance(event, QWheelEvent)
            and self._scroll_area is not None
            and watched is self._scroll_area.viewport()
        ):
            delta_y = event.angleDelta().y()
            if delta_y != 0:
                sign = 1 if delta_y > 0 else -1
                if sign == self._last_wheel_sign:
                    self._pending_reversal_sign = None
                else:
                    if self._pending_reversal_sign == sign:
                        self._pending_reversal_sign = None
                    else:
                        bar = self._scroll_area.verticalScrollBar()
                        away_from_boundary = (sign > 0 and bar.value() >= bar.maximum()) or (
                            sign < 0 and bar.value() <= bar.minimum()
                        )
                        if away_from_boundary:
                            self._pending_reversal_sign = sign
                            self._last_wheel_sign = sign
                            return True
                self._last_wheel_sign = sign
        return super().eventFilter(watched, event)

    def _rebuild(self) -> None:
        """Reconstruit tout le contenu de la fenêtre (thème/langue/écran à chaud).

        Conserve la position de défilement verticale d'avant la
        reconstruction (voir le commentaire sur `self._scroll_area` dans
        `__init__`) : `_build_ui()` recrée un nouveau `QScrollArea`, qui
        démarrerait sinon toujours en haut de page. La restauration est
        différée (`QTimer.singleShot(0, ...)`) : juste après `_build_ui()`,
        la nouvelle barre de défilement n'a pas encore sa vraie hauteur
        maximale (mise en page Qt pas encore passée) — y écrire la position
        tout de suite la ferait retomber à 0, clampée à un maximum encore
        nul.

        Appeler cette méthode *synchroniquement* depuis l'intérieur de la
        pile d'appel native d'un `QQuickWidget` en train de distribuer
        l'évènement qui a demandé cette reconstruction (ex. un clic QML)
        plante de façon reproductible (`Segmentation fault`) : `_build_ui()`
        détruit et recrée ce `QQuickWidget`, qui se retrouve alors détaché de
        son arbre de widgets avant même que QtQuick ait fini de traiter cet
        évènement sur ce même objet. Voir `_navigate_from_qml`, à utiliser
        pour tout callback branché directement sur un signal QML (retour de
        Gaston, 2026-12-22) — jamais rencontré en émettant le signal QML
        directement en test, seulement avec un vrai clic (`QTest.mouseClick`
        ou la souris réelle), car rien ne rejoue alors la distribution
        d'évènement native dans laquelle ce rappel est imbriqué.
        """
        old_central = self.takeCentralWidget()
        if old_central is not None:
            # Qt affiche un widget ajouté à une fenêtre au tour de boucle suivant.
            # Retiré avant (deux reconstructions d'affilée), il s'ouvrait comme une
            # fenêtre à part, sauf s'il est masqué explicitement.
            old_central.hide()
        old_scrollbar = (
            self._scroll_area.verticalScrollBar() if self._scroll_area is not None else None
        )
        previous_scroll_value = old_scrollbar.value() if old_scrollbar is not None else None
        if self._actions_screen is not None:
            self._actions_unsent, self._actions_screen = self._actions_screen.unsent, None
        self._build_ui()
        new_scrollbar = (
            self._scroll_area.verticalScrollBar() if self._scroll_area is not None else None
        )
        if previous_scroll_value is not None and new_scrollbar is not None:
            captured_scrollbar = new_scrollbar
            # Liée à la barre : une autre reconstruction d'ici là l'annule.
            QTimer.singleShot(
                0,
                captured_scrollbar,
                lambda: captured_scrollbar.setValue(previous_scroll_value),
            )
        if old_central is not None:
            old_central.deleteLater()

    def _build_ui(self) -> None:
        """Assemble la barre de titre, la sidebar et l'écran actif."""
        theme = self._theme
        self.setWindowTitle(tr("Iris — agent personnel"))
        self.setWindowIcon(icons.build_app_icon())

        central = FramelessWindowBody(bg=theme.bg_app, border=theme.bg_app)
        root_layout = central.content_layout
        self._title_bar = TitleBarQmlWidget("Iris", tr("agent personnel"), parent=self)
        root_layout.addWidget(self._title_bar)

        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        body_row.addWidget(self._build_sidebar())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Jamais de défilement horizontal : la fenêtre a déjà un plancher de
        # largeur (`WINDOW_MIN_WIDTH`) et les libellés de longueur non bornée
        # (ex. titres de fenêtre) sont tronqués à la source (`elide:
        # Text.ElideRight` côté QML, ex. `EventJournal.qml`) — l'ascenseur
        # horizontal natif ne répond pas au tactile et restait coincé à
        # l'écran en dessous de ce plancher (retour de Gaston, 2026-12-15).
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(_scrollarea_stylesheet(theme))
        scroll.setWidget(self._build_screen_content(theme))
        # Un `QScrollArea` ne répond pas au glisser tactile par défaut (seule
        # la molette ou la barre elle-même font défiler) : `QScroller`
        # traduit un geste de glissement tactile en défilement, sans toucher
        # au comportement de la souris/molette (retour de Gaston,
        # 2026-12-16 : "le tactile ne marche pas").
        scroller = QScroller.scroller(scroll.viewport())
        QScroller.grabGesture(scroll.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        # Par défaut, `QScroller` autorise un léger rebond élastique au-delà
        # du haut/bas du contenu (pensé pour le tactile mobile) — surprenant
        # sur une appli de bureau, qui n'a jamais ce rebond au clic sur la
        # barre de défilement elle-même. Garde-fou pour un vrai geste tactile
        # (écran tactile) : le trackpad de Gaston, lui, n'en déclenche pas —
        # voir le vrai correctif dans `eventFilter`.
        scroller_properties = scroller.scrollerProperties()
        scroller_properties.setScrollMetric(
            QScrollerProperties.ScrollMetric.VerticalOvershootPolicy,
            QScrollerProperties.OvershootPolicy.OvershootAlwaysOff,
        )
        scroller.setScrollerProperties(scroller_properties)
        # Absorbe le sursaut d'un delta de molette isolé et inversé en
        # bordure (retour de Gaston, 2026-12-17, diagnostiqué en direct —
        # voir `eventFilter`).
        scroll.viewport().installEventFilter(self)
        self._scroll_area = scroll

        body_row.addWidget(scroll, 1)
        root_layout.addLayout(body_row, 1)
        self.setCentralWidget(central)
        # Sinon Qt ne l'affiche qu'au tour de boucle suivant, et le fond nu de la
        # fenêtre apparaît entre les deux (flash).
        central.show()

    def _build_screen_content(self, theme: Theme) -> QWidget:
        """Construit le contenu de l'écran actif (`self._active_screen`)."""
        if self._active_screen == SCREEN_SETTINGS:
            return self._build_settings_screen(theme)
        if self._active_screen == SCREEN_MODULES:
            return self._build_modules_screen(theme)
        if self._active_screen == SCREEN_OVERVIEW:
            return self._build_overview_screen(theme)
        if self._active_screen == SCREEN_CONSENTS:
            return self._build_consents_screen(theme)
        if self._active_screen == SCREEN_FOCUS_GUARD_DETAIL:
            return self._build_focus_guard_detail_screen(theme)
        if self._active_screen == SCREEN_TODO and self._todo is not None:
            start, self._todo_start = self._todo_start, None
            return TodoPage(theme, self._todo, start=start)
        if self._active_screen == SCREEN_CALENDAR and self._todo and self._calendar:
            return CalendarPage(
                theme,
                self._calendar,
                self._todo,
                on_form=self._open_todo_form,
                accounts=self._agenda_accounts,
            )
        if self._active_screen == SCREEN_WRITING_COACH_DETAIL and self._writing_coach is not None:
            return build_writing_coach_screen(
                theme,
                self._writing_coach,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                on_changed=self._rebuild,
            )
        if self._active_screen == SCREEN_ARTICLE_READER_DETAIL and self._article_reader is not None:
            return build_article_reader_screen(
                theme,
                self._article_reader,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                on_changed=self._rebuild,
            )
        if self._active_screen == SCREEN_TUTOR_DETAIL and self._tutor is not None:
            return build_tutor_screen(
                theme,
                self._tutor,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                on_changed=self._rebuild,
            )
        if self._active_screen == SCREEN_EMAIL_COACH_DETAIL and self._email_coach is not None:
            return build_email_coach_screen(
                theme,
                self._email_coach,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                on_changed=self._rebuild,
            )
        if self._active_screen == SCREEN_PORTFOLIO_DETAIL and self._portfolio is not None:
            return PortfolioScreen(
                theme, self._portfolio, on_back=lambda: self._navigate(SCREEN_MODULES)
            )
        if self._active_screen == SCREEN_ACTIONS_DETAIL and self._actions is not None:
            self._actions_screen = ActionsScreen(
                theme,
                self._actions,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                unsent=self._actions_unsent,
            )
            return self._actions_screen
        if self._active_screen == SCREEN_FINANCE_DETAIL and self._finance is not None:
            return FinanceScreen(
                theme,
                self._finance,
                on_back=lambda: self._navigate(SCREEN_MODULES),
                draft=self._statement_draft,
            )
        return self._build_home_screen(theme)

    def _open_todo_form(self, start: date | TodoItem) -> None:
        self._todo_start = start
        self._navigate(SCREEN_TODO)

    def _build_home_screen(self, theme: Theme) -> QWidget:
        """Construit l'écran "Accueil" (salutation + bilan + catalogue)."""
        content = QWidget()
        style_frame(content, "ui-home-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_app_bar(theme))

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(26, 22, 26, 28)
        body_layout.setSpacing(16)
        if self._todo is not None:
            soon = build_soon_card(
                theme, self._todo, lambda: self._navigate(SCREEN_TODO), date.today()
            )
            if soon is not None:
                body_layout.addWidget(soon)
        if self._finance is not None:
            due = build_due_card(
                theme, self._finance, lambda: self._navigate(SCREEN_FINANCE_DETAIL)
            )
            if due is not None:
                body_layout.addWidget(due)
        if self._portfolio is not None:
            new_ideas = build_new_ideas_card(
                theme, self._portfolio, lambda: self._navigate(SCREEN_PORTFOLIO_DETAIL)
            )
            if new_ideas is not None:
                body_layout.addWidget(new_ideas)
        body_layout.addWidget(self._build_hero_qml(theme))
        layout.addWidget(body)
        return content

    def _build_sidebar(self) -> SidebarQmlWidget:
        """Construit la barre latérale de navigation (direction "Cockpit")."""
        planner_entries = []
        if self._todo is not None:
            planner_entries.append(("todo", tr("À faire"), SCREEN_TODO))
            if self._calendar is not None:
                planner_entries.append(("meeting", tr("Calendrier"), SCREEN_CALENDAR))
        nav_entries: list[tuple[str, str, str]] = [
            ("home", tr("Accueil"), SCREEN_HOME),
            *planner_entries,
            ("chart", tr("Bilan"), SCREEN_OVERVIEW),
            ("grid", tr("Modules"), SCREEN_MODULES),
            ("shield", tr("Consentements"), SCREEN_CONSENTS),
            ("gear", tr("Réglages"), SCREEN_SETTINGS),
        ]
        nav_items = [
            {
                "iconKey": icon_key,
                "label": label,
                "screenKey": screen_key,
                "active": screen_key == self._active_screen,
            }
            for icon_key, label, screen_key in nav_entries
        ]
        payload: dict[str, object] = {
            "navItems": nav_items,
            "surveillanceLabel": self._surveillance_label(),
            "surveillanceActive": self._is_surveillance_active(),
            "planBadgeLabel": tr("Plan actuel"),
            "planName": tr("Free"),
            "planDescription": self._upgrade_teaser(),
        }
        return SidebarQmlWidget(payload, on_nav_requested=self._navigate_from_qml, parent=self)

    def _upgrade_teaser(self) -> str:
        """Ce qu'apporteront les prochaines offres, calculé depuis le catalogue réel.

        Évite un texte figé qui pourrait diverger du nombre réel de modules
        verrouillés (ex. après ajout d'un nouveau module au catalogue).
        """
        locked_modules = [
            module
            for section in self._catalog
            for module in section.modules
            if section.plan is not CURRENT_PLAN and not module.is_active
        ]
        if len(locked_modules) < 2:
            return ""
        first, second, *rest = locked_modules
        if len(rest) < 2:
            names = ", ".join(module.name for module in locked_modules)
            return tr("Plus tard, avec Pro et Premium : {modules}.").format(modules=names)
        return tr("Plus tard, avec Pro et Premium : {a}, {b} et {n} autres modules.").format(
            a=first.name, b=second.name, n=len(rest)
        )

    # ------------------------------------------------------------------ #
    # Barre supérieure
    # ------------------------------------------------------------------ #

    def _build_app_bar(self, theme: Theme) -> QWidget:
        """Construit la barre supérieure (salutation, statut, actions)."""
        bar = QFrame()
        style_frame(
            bar,
            "ui-appbar",
            f"background-color: {theme.bg_card}; border-bottom: 1px solid {theme.border_card};",
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(26, 14, 26, 14)
        layout.setSpacing(10)

        greeting_block = QVBoxLayout()
        greeting_block.setSpacing(1)
        greeting_block.addWidget(
            make_label(tr("Bonjour"), color=theme.slate_900, size=18, bold=True)
        )
        greeting_block.addWidget(
            make_label(_format_datetime(datetime.now()), color=theme.slate_400, size=11)
        )
        layout.addLayout(greeting_block)
        layout.addStretch(1)

        layout.addWidget(
            make_pill(
                self._office_hours_label(),
                fg=theme.slate_600,
                bg=theme.slate_50,
                border=theme.border_card,
                dot_color=theme.green if self._is_surveillance_active() else theme.slate_400,
            )
        )
        layout.addWidget(
            make_pill(
                tr("Plan Free"),
                fg=theme.plan_free_text,
                bg=theme.plan_free_bg,
                border=theme.green_surface_border,
                dot_color=theme.green,
            )
        )
        return bar

    # ------------------------------------------------------------------ #
    # Écran "Réglages"
    # ------------------------------------------------------------------ #

    def _build_settings_screen(self, theme: Theme) -> QWidget:
        """Construit l'écran "Réglages"."""
        content = QWidget()
        style_frame(content, "ui-settings-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(20)

        layout.addWidget(
            build_page_header(
                theme,
                tr("Réglages"),
                tr("Réglages de l'application. Les changements sont enregistrés automatiquement."),
            )
        )
        layout.addWidget(self._build_general_settings_section(theme))
        layout.addWidget(self._build_module_settings_section(theme))
        layout.addWidget(self._build_account_settings_section(theme))
        layout.addStretch(1)
        return content

    def _build_general_settings_section(self, theme: Theme) -> QWidget:
        """Construit la section "Général" (démarrage, thème, langue).

        "Lancer au démarrage de Windows" est câblé à un vrai réglage système
        (clé de registre `HKCU\\...\\Run`, voir `shared.app_autostart`) via
        `autostart_enabled_provider`/`on_autostart_toggled`. "Réduire dans la
        barre des tâches à la fermeture" agit sur `closeEvent`.
        """
        autostart_toggle = ToggleSwitch(
            checked=self._autostart_enabled,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        autostart_toggle.toggled.connect(self._on_autostart_toggled)
        minimize_toggle = ToggleSwitch(
            checked=self._minimize_to_tray_on_close,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        minimize_toggle.toggled.connect(self._on_minimize_to_tray_toggled)
        rows = [
            build_settings_row(
                theme,
                tr("Lancer Iris au démarrage de Windows"),
                tr("Les modules cochés démarrent automatiquement."),
                autostart_toggle,
            ),
            build_settings_row(
                theme,
                tr("Réduire dans la barre des tâches à la fermeture"),
                tr("Iris continue de tourner en arrière-plan."),
                minimize_toggle,
            ),
            build_settings_row(
                theme,
                tr("Thème"),
                tr("Apparence de toutes les fenêtres et popups."),
                self._build_theme_picker(theme),
            ),
            build_settings_row(
                theme,
                tr("Langue"),
                tr("Langue de l'interface."),
                self._build_language_picker(theme),
            ),
        ]
        if self._on_clear_cache_callback is not None:
            clear_cache_button = make_button(
                tr("Vider"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            clear_cache_button.clicked.connect(self._on_clear_cache_clicked)
            rows.append(
                build_settings_row(
                    theme,
                    tr("Vider le cache"),
                    tr(
                        "Pour tous les modules concernés. Iris redemandera à l'IA pour chaque "
                        "application ou fenêtre déjà connue."
                    ),
                    clear_cache_button,
                )
            )
        if self._on_replay_onboarding_callback is not None:
            replay_button = make_button(
                tr("Revoir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            replay_button.clicked.connect(self._on_replay_onboarding_callback)
            rows.append(
                build_settings_row(
                    theme,
                    tr("Revoir la présentation"),
                    tr("Les pages de découverte affichées au tout premier lancement."),
                    replay_button,
                )
            )
        return build_settings_section(theme, tr("Général"), rows)

    def _build_theme_picker(self, theme: Theme) -> QWidget:
        """Construit le sélecteur de thème (une pastille par thème disponible)."""
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        for candidate in THEMES.values():
            row.addWidget(self._build_theme_swatch(theme, candidate))
        return wrapper

    def _build_theme_swatch(self, theme: Theme, candidate: Theme) -> QWidget:
        """Construit une pastille de thème cliquable (aperçu + nom)."""
        selected = candidate.name == theme.name
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        preview = QPushButton()
        preview.setFixedSize(72, 52)
        preview.setCursor(Qt.CursorShape.PointingHandCursor)
        border_color = theme.teal if selected else theme.border_card
        border_width = 2 if selected else 1
        preview.setStyleSheet(
            f"QPushButton {{ background-color: {candidate.bg_app};"
            f" border: {border_width}px solid {border_color}; border-radius: 10px; }}"
        )
        inner = QVBoxLayout(preview)
        inner.setContentsMargins(10, 10, 10, 10)
        inner.setSpacing(4)
        accent_bar = QFrame()
        accent_bar.setFixedHeight(8)
        accent_bar.setStyleSheet(f"background-color: {candidate.teal}; border-radius: 3px;")
        neutral_bar = QFrame()
        neutral_bar.setFixedHeight(6)
        neutral_bar.setStyleSheet(f"background-color: {candidate.slate_300}; border-radius: 3px;")
        inner.addWidget(accent_bar)
        inner.addWidget(neutral_bar)
        inner.addStretch(1)
        preview.clicked.connect(
            lambda checked=False, name=candidate.name: theme_manager.set_theme(name)
        )

        label = make_label(
            tr(candidate.display_name),
            color=theme.teal if selected else theme.slate_600,
            size=11,
            bold=selected,
        )
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        outer.addWidget(preview, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(label)
        return wrapper

    def _build_language_picker(self, theme: Theme) -> QWidget:
        """Construit le sélecteur de langue (FR/EN)."""
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for code in SUPPORTED_LANGUAGES:
            selected = code == translator.language
            button = make_button(
                LANGUAGE_DISPLAY_NAMES[code],
                bg=theme.teal if selected else theme.bg_card,
                fg=theme.white if selected else theme.slate_700,
                border=None if selected else theme.slate_200,
            )
            button.clicked.connect(lambda checked=False, lang=code: translator.set_language(lang))
            row.addWidget(button)
        return wrapper

    def _build_module_settings_section(self, theme: Theme) -> QWidget:
        """Construit la section "Réglages des modules" (renvoie vers l'écran Modules)."""
        open_modules_button = make_button(
            tr("Ouvrir Modules →"), bg=theme.bg_card, fg=theme.teal, border=theme.slate_200
        )
        open_modules_button.clicked.connect(lambda: self._navigate(SCREEN_MODULES))
        row = build_settings_row(
            theme,
            tr("Chaque module a ses propres réglages"),
            tr("Horaires, alertes, Pomodoro... se règlent depuis la page du module."),
            open_modules_button,
        )
        return build_settings_section(theme, tr("Réglages des modules"), [row])

    def _build_account_settings_section(self, theme: Theme) -> QWidget:
        """Construit la section "Compte" (plan actuel).

        Pas de clé API affichée ici : Iris fournit l'accès à l'IA (Groq)
        elle-même, l'utilisateur n'a pas la main dessus et n'a donc rien à
        configurer ni à remplacer.
        """
        included = next((len(s.modules) for s in self._catalog if s.plan is CURRENT_PLAN), 0)
        plan_row = build_settings_row(
            theme,
            tr("Plan"),
            tr("{plan} · {count} modules inclus. Pro et Premium n'existent pas encore.").format(
                plan=tr("Free"), count=included
            ),
            QWidget(),
        )
        return build_settings_section(theme, tr("Compte"), [plan_row])

    # ------------------------------------------------------------------ #
    # Écran "Modules"
    # ------------------------------------------------------------------ #

    def _build_modules_screen(self, theme: Theme) -> QWidget:
        """Construit l'écran "Modules" (catalogue détaillé + comparatif des plans)."""
        content = QWidget()
        style_frame(content, "ui-modules-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(20)

        layout.addWidget(
            build_page_header(
                theme,
                tr("Modules"),
                self._modules_summary_label(),
                trailing=self._build_module_filter_tabs(theme),
            )
        )

        all_entries = [(module, section) for section in self._catalog for module in section.modules]
        visible_rows = QVBoxLayout()
        visible_rows.setSpacing(10)
        has_content = False
        for module, section in all_entries:
            if not self._module_matches_filter(module):
                continue
            has_content = True
            if module.key in self._modules:
                visible_rows.addWidget(
                    build_module_row(
                        theme,
                        module,
                        self._modules[module.key],
                        on_configure=partial(self._navigate, _MODULE_SCREENS[module.key]),
                        on_changed=self._rebuild,
                        on_open=self._window_opener(module.key),
                        is_settings_only=module.key not in _OWN_PAGES,
                    )
                )
            elif module.is_active:
                visible_rows.addWidget(self._build_module_hero_row(theme, module, section))
            else:
                visible_rows.addWidget(self._build_module_list_row(theme, module, section))
        if has_content:
            layout.addLayout(visible_rows)

        layout.addWidget(self._build_plan_comparison(theme))
        layout.addStretch(1)
        return content

    def _module_matches_filter(self, module: ModuleInfo) -> bool:
        """Indique si `module` doit être affiché selon `self._module_filter`."""
        if self._module_filter == MODULE_FILTER_ACTIVE:
            return module.is_active
        if self._module_filter == MODULE_FILTER_SOON:
            return module.is_soon
        if self._module_filter == MODULE_FILTER_LOCKED:
            return module.is_locked
        return True

    def _modules_summary_label(self) -> str:
        """Résumé du nombre de modules par état, calculé depuis le catalogue réel."""
        all_modules = [module for section in self._catalog for module in section.modules]
        active = sum(1 for m in all_modules if m.is_active)
        soon = sum(1 for m in all_modules if m.is_soon)
        locked = sum(1 for m in all_modules if m.is_locked)
        active_text = (tr("{n} actif") if active == 1 else tr("{n} actifs")).format(n=active)
        soon_text = (
            tr("{n} bientôt disponible") if soon == 1 else tr("{n} bientôt disponibles")
        ).format(n=soon)
        locked_text = tr("{n} plus tard").format(n=locked)
        return f"{active_text} · {soon_text} · {locked_text}"

    def _build_module_filter_tabs(self, theme: Theme) -> QWidget:
        """Construit les onglets de filtre (Tous/Actifs/Bientôt/Verrouillés)."""
        total = sum(len(section.modules) for section in self._catalog)
        tabs = [
            (MODULE_FILTER_ALL, tr("Tous · {n}").format(n=total)),
            (MODULE_FILTER_ACTIVE, tr("Actifs")),
            (MODULE_FILTER_SOON, tr("Bientôt")),
            (MODULE_FILTER_LOCKED, tr("Verrouillés")),
        ]
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for key, label in tabs:
            selected = key == self._module_filter
            button = make_button(
                label,
                bg=theme.teal if selected else theme.bg_card,
                fg=theme.white if selected else theme.slate_600,
                border=None if selected else theme.slate_200,
            )
            button.clicked.connect(lambda checked=False, k=key: self._set_module_filter(k))
            row.addWidget(button)
        return wrapper

    def _build_running_toggle(self, theme: Theme) -> ToggleSwitch:
        """Construit le toggle pause/reprise de Focus Guard, réutilisé à 2 endroits (DRY).

        Pas de confirmation avant bascule : mettre la surveillance en pause
        n'est ni irréversible ni coûteux (`CLAUDE.md`), contrairement aux
        actions qui en exigent une (paiement, suppression...).
        """
        toggle = ToggleSwitch(
            checked=self._focus_guard_running,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        toggle.toggled.connect(self._on_focus_guard_running_toggled)
        return toggle

    def _focus_guard_status(self) -> ModuleStatus:
        return ModuleStatus.RUNNING if self._focus_guard_running else ModuleStatus.PAUSED

    def _build_module_hero_row(
        self, theme: Theme, module: ModuleInfo, section: PlanSection
    ) -> QWidget:
        """Construit la rangée détaillée du module actif (Focus Guard).

        Mode, seuil d'alerte et classification IA reflètent l'état réel
        (`self._focus_mode`/`self._ai_consent_granted`) ; seuls les horaires
        restent une valeur de présentation (pas encore de configuration
        persistante réelle pour cette plage, voir `SURVEILLANCE_START_HOUR`).
        """
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(
            make_icon_badge(
                module.icon,
                accent=theme.teal,
                tint=theme.teal_tint_active,
                box_size=48,
                icon_size=24,
            )
        )

        text_block = QVBoxLayout()
        text_block.setSpacing(3)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(make_label(module.name, color=theme.slate_900, size=16, bold=True))
        name_row.addWidget(make_status_pill(theme, self._focus_guard_status()))
        name_row.addStretch(1)
        text_block.addLayout(name_row)
        text_block.addWidget(make_label(tr(module.tagline), color=theme.slate_500, size=12))
        top.addLayout(text_block, 1)

        overview_button = make_button(
            tr("Voir le bilan"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        overview_button.clicked.connect(lambda: self._navigate(SCREEN_OVERVIEW))
        top.addWidget(overview_button)
        configure_button = make_button(tr("Configurer"), bg=theme.teal, fg=theme.white)
        configure_button.clicked.connect(lambda: self._navigate(SCREEN_FOCUS_GUARD_DETAIL))
        top.addWidget(configure_button)
        top.addWidget(self._build_running_toggle(theme))
        layout.addLayout(top)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {theme.divider};")
        layout.addWidget(divider)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)
        mode_row.addWidget(
            make_label(tr("Mode").upper(), color=theme.slate_400, size=10, bold=True)
        )
        mode_row.addWidget(self._build_mode_toggles(theme))
        mode_row.addStretch(1)
        layout.addLayout(mode_row)

        hours_value = self._office_hours_label(" – ")
        stats_row = QHBoxLayout()
        stats_row.setSpacing(24)
        stats = (
            (tr("Horaires"), hours_value),
            (tr("Seuil d'alerte"), self._alert_threshold_label()),
            (
                tr("Classification IA"),
                tr("Activée") if self._ai_consent_granted else tr("Désactivée"),
            ),
        )
        for label, value in stats:
            stats_row.addLayout(self._build_mini_stat(theme, label, value))
        stats_row.addStretch(1)
        layout.addLayout(stats_row)
        return card

    def _build_mode_toggles(self, theme: Theme) -> QWidget:
        """Construit les 2 bascules de mode (Pomodoro, Deep Work), réutilisées à 2 endroits.

        Pas de 3e bouton "Libre" : Focus Guard surveille par défaut (bascule
        "Module activé", distincte) — Pomodoro/Deep Work s'activent depuis ce
        socle, et désactiver celle déjà active y revient (retour de Gaston,
        2026-12-13 : "Libre" n'est pas un mode qu'on choisit parmi d'autres).
        Réutilisée par `_build_module_hero_row` (écran Modules) et
        `_build_mode_switch_row` (écran détail) — même logique, DRY.
        `_rebuild()` (déclenché par `_on_focus_mode_changed`) redessine les 2
        bascules à partir de `self._focus_mode` : activer l'une désactive
        visuellement l'autre sans synchronisation manuelle.
        """
        options = (
            (FOCUS_MODE_POMODORO, tr("Pomodoro")),
            (FOCUS_MODE_DEEP_WORK, tr("Deep Work")),
        )
        control = QWidget()
        row = QHBoxLayout(control)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        for mode, label in options:
            active = mode == self._focus_mode
            toggle = ToggleSwitch(
                checked=active,
                on_color=theme.teal,
                off_color=theme.slate_200,
                knob_color=theme.white,
            )
            toggle.toggled.connect(
                lambda checked, m=mode: self._on_focus_mode_changed(
                    m if checked else FOCUS_MODE_MONITORING
                )
            )
            pair = QHBoxLayout()
            pair.setSpacing(6)
            pair.addWidget(make_label(label, color=theme.slate_700, size=12))
            pair.addWidget(toggle)
            row.addLayout(pair)
        return control

    def _alert_threshold_label(self) -> str:
        """Libellé du seuil d'alerte réel dans le mode courant."""
        if self._alert_threshold_provider is None:
            return ALERT_THRESHOLD_LABEL_DEFAULT
        return self._alert_threshold_provider()

    def _build_mini_stat(self, theme: Theme, label: str, value: str) -> QVBoxLayout:
        """Construit une mini-statistique (libellé + valeur) pour la rangée héro."""
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(make_label(label.upper(), color=theme.slate_400, size=10, bold=True))
        column.addWidget(make_label(value, color=theme.slate_900, size=13, bold=True))
        return column

    def _build_module_list_row(
        self, theme: Theme, module: ModuleInfo, section: PlanSection
    ) -> QWidget:
        """Construit une ligne compacte pour un module non actif."""
        row = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(14)
        layout.addWidget(
            make_icon_badge(
                module.icon,
                accent=theme.inactive_accent,
                tint=theme.inactive_tint,
                box_size=40,
                icon_size=20,
            )
        )

        text_block = QVBoxLayout()
        text_block.setSpacing(2)
        text_block.addWidget(make_label(module.name, color=theme.slate_900, size=13, bold=True))
        text_block.addWidget(make_label(tr(module.tagline), color=theme.slate_500, size=12))
        layout.addLayout(text_block, 1)

        badge_text, badge_bg = _plan_badge_colors(theme, section.plan)
        layout.addWidget(
            make_pill(section.plan.value.upper(), fg=badge_text, bg=badge_bg, size=11, bold=True)
        )

        layout.addWidget(
            make_pill(tr("Bientôt"), fg=theme.slate_500, bg=theme.slate_100, size=11, bold=True)
        )
        return row

    def _build_plan_comparison(self, theme: Theme) -> QWidget:
        """Construit le comparatif des 3 plans (Free/Pro/Premium)."""
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 10, 0, 0)
        outer.setSpacing(12)
        outer.addWidget(
            make_label(tr("Comparer les plans"), color=theme.slate_900, size=16, bold=True)
        )

        row = QHBoxLayout()
        row.setSpacing(14)
        for section in self._catalog:
            row.addWidget(self._build_plan_comparison_card(theme, section))
        outer.addLayout(row)
        return wrapper

    def _plan_cumulative_count(self, plan: Plan) -> int:
        """Nombre total de modules inclus dans `plan` et tous les plans inférieurs."""
        order = (Plan.FREE, Plan.PRO, Plan.PREMIUM)
        plan_rank = order.index(plan)
        return sum(
            len(section.modules)
            for section in self._catalog
            if order.index(section.plan) <= plan_rank
        )

    def _build_plan_comparison_card(self, theme: Theme, section: PlanSection) -> QWidget:
        """Construit une carte du comparatif de plans."""
        is_current = section.plan is CURRENT_PLAN
        is_premium = section.plan is Plan.PREMIUM
        bg = theme.slate_900 if is_premium else theme.bg_card
        border = (
            theme.slate_900 if is_premium else (theme.teal if is_current else theme.border_card)
        )
        text_color = theme.white if is_premium else theme.slate_900
        muted_color = theme.slate_400 if is_premium else theme.slate_500

        card = Card(bg=bg, border=border, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(make_label(section.plan.value, color=text_color, size=16, bold=True))
        header.addStretch(1)
        badge = tr("Plan actuel") if is_current else tr("Bientôt")
        header.addWidget(
            make_pill(badge, fg=theme.teal, bg=theme.teal_tint_active, size=10, bold=True)
        )
        layout.addLayout(header)

        count = self._plan_cumulative_count(section.plan)
        if section.plan is Plan.FREE:
            summary = tr("{n} modules").format(n=count)
        else:
            previous = Plan.FREE if section.plan is Plan.PRO else Plan.PRO
            summary = tr("{n} modules · tout {previous}, plus").format(
                n=count, previous=previous.value
            )
        layout.addWidget(make_label(summary, color=muted_color, size=12))

        for module in section.modules:
            layout.addWidget(make_label(module.name, color=text_color, size=12))

        layout.addStretch(1)
        return card

    # ------------------------------------------------------------------ #
    # Écran "Bilan"
    # ------------------------------------------------------------------ #

    def _build_overview_screen(self, theme: Theme) -> QWidget:
        """Construit l'écran "Bilan" (statistiques détaillées de Focus Guard).

        Les 3 périodes (jour/semaine/mois) lisent chacune de vraies données
        (`_overview_summary()`) : seuls le Pomodoro (cycle en cours) et le
        journal du jour restent propres à "Aujourd'hui" (voir
        `RangeSummaryView` pour la raison).
        """
        content = QWidget()
        style_frame(content, "ui-overview-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(20)

        subtitle = tr("Focus Guard · {datetime}").format(datetime=_format_datetime(datetime.now()))
        layout.addWidget(
            build_page_header(
                theme, tr("Bilan"), subtitle, trailing=self._build_overview_toolbar(theme)
            )
        )

        stats_row = QHBoxLayout()
        stats_row.setSpacing(14)
        stats_row.addWidget(self._build_overview_stat_time(theme))
        stats_row.addWidget(self._build_overview_stat_distracted(theme))
        stats_row.addWidget(self._build_overview_stat_focus(theme))
        stats_row.addWidget(self._build_overview_stat_pomodoro(theme))
        layout.addLayout(stats_row)

        is_today = self._overview_period == OVERVIEW_PERIOD_TODAY
        if is_today:
            layout.addWidget(self._build_overview_timeline(theme))
        else:
            range_summary = (
                self._weekly_summary
                if self._overview_period == OVERVIEW_PERIOD_WEEK
                else self._monthly_summary
            )
            layout.addWidget(self._build_overview_days_chart(theme, range_summary))

        middle_row = QHBoxLayout()
        middle_row.setSpacing(14)
        middle_row.addWidget(self._build_overview_productive_apps(theme), 1)
        middle_row.addWidget(self._build_overview_distraction_log(theme), 1)
        layout.addLayout(middle_row)

        if is_today:
            layout.addWidget(self._build_event_journal_widget(theme))

        layout.addWidget(self._build_overview_end_of_day_section(theme))
        layout.addStretch(1)
        return content

    def _build_overview_toolbar(self, theme: Theme) -> QWidget:
        """Construit les onglets de période ("Aujourd'hui"/"Semaine"/"Mois")."""
        periods = (
            (OVERVIEW_PERIOD_TODAY, tr("Aujourd'hui")),
            (OVERVIEW_PERIOD_WEEK, tr("Semaine")),
            (OVERVIEW_PERIOD_MONTH, tr("Mois")),
        )
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for key, label in periods:
            selected = key == self._overview_period
            button = make_button(
                label,
                bg=theme.teal if selected else theme.bg_card,
                fg=theme.white if selected else theme.slate_600,
                border=None if selected else theme.slate_200,
            )
            button.clicked.connect(lambda checked=False, k=key: self._set_overview_period(k))
            row.addWidget(button)
        return wrapper

    def _build_overview_stat_card(
        self, theme: Theme, label: str, value: str, *, value_color: str | None = None
    ) -> tuple[Card, QVBoxLayout]:
        """Construit une carte de statistique vide (titre + grande valeur), à compléter.

        Returns:
            Le couple `(carte, mise en page)` : le second élément permet
            aux appelants d'ajouter leur propre contenu (delta, barre,
            puces...) sans dépendre de `QWidget.layout()` (`QLayout | None`
            pour mypy, alors qu'on sait ici qu'elle existe toujours).
        """
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        layout.addWidget(make_label(label, color=theme.slate_500, size=12, bold=True))
        layout.addWidget(
            make_label(value, color=value_color or theme.slate_900, size=22, bold=True)
        )
        return card, layout

    def _build_overview_stat_time(self, theme: Theme) -> QWidget:
        """Construit la carte "Temps concentré" (+ total de la veille, "Aujourd'hui" seulement)."""
        data = self._overview_summary()
        card, layout = self._build_overview_stat_card(
            theme, tr("Temps concentré"), data.focused_time_label, value_color=theme.teal
        )
        if self._overview_period == OVERVIEW_PERIOD_TODAY:
            yesterday = tr("Hier : {duration}").format(
                duration=self._summary.yesterday_focused_label
            )
            layout.addWidget(make_label(yesterday, color=theme.slate_500, size=11))
        return card

    def _build_overview_stat_distracted(self, theme: Theme) -> QWidget:
        """Construit la carte "Temps distrait" (+ nombre de distractions)."""
        data = self._overview_summary()
        card, layout = self._build_overview_stat_card(
            theme, tr("Temps distrait"), data.distracted_time_label, value_color=theme.amber_dark
        )
        count_label = (
            tr("1 distraction")
            if data.distraction_count == 1
            else tr("{n} distractions").format(n=data.distraction_count)
        )
        layout.addWidget(make_label(count_label, color=theme.slate_500, size=11))
        return card

    def _build_overview_stat_focus(self, theme: Theme) -> QWidget:
        """Construit la carte "Concentration" (+ barre de progression)."""
        data = self._overview_summary()
        card, layout = self._build_overview_stat_card(
            theme, tr("Concentration"), f"{data.focus_percent} %"
        )
        layout.addWidget(
            LabeledProgress(
                "", "", data.focus_percent / 100, bar_color=theme.teal, track_color=theme.track_bg
            )
        )
        return card

    def _build_overview_stat_pomodoro(self, theme: Theme) -> QWidget:
        """Construit la carte "Pomodoro" (+ une puce par session du cycle)."""
        summary = self._summary
        card, layout = self._build_overview_stat_card(
            theme,
            tr("Pomodoro"),
            f"{summary.pomodoro_session}/{summary.pomodoro_sessions_per_cycle}",
        )
        dots_row = QHBoxLayout()
        dots_row.setSpacing(4)
        for index in range(summary.pomodoro_sessions_per_cycle):
            dot = QFrame()
            dot.setFixedSize(14, 6)
            color = theme.teal if index < summary.pomodoro_session else theme.track_bg
            dot.setStyleSheet(f"background-color: {color}; border-radius: 3px;")
            dots_row.addWidget(dot)
        dots_row.addStretch(1)
        layout.addLayout(dots_row)
        return card

    def _build_overview_timeline(self, theme: Theme) -> QWidget:
        """Construit la carte "Ta journée" (chronologie concentré/distrait/pause)."""
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.addWidget(make_label(tr("Ta journée"), color=theme.slate_600, size=13, bold=True))
        header.addStretch(1)
        header.addLayout(self._build_legend_item(theme, tr("concentré"), theme.teal))
        header.addLayout(self._build_legend_item(theme, tr("distrait"), theme.amber))
        header.addLayout(self._build_legend_item(theme, tr("pause"), theme.slate_200))
        layout.addLayout(header)

        # Fenêtre nominale 9h-20h, élargie si le temps suivi la dépasse déjà
        # (ex. Pomodoro lancé hors horaires, voir `FocusGuard._advance_pomodoro`)
        # — sinon les segments concentré+distrait dépasseraient la largeur de
        # la barre. Dans le cas nominal, "pause" comble simplement le reste
        # de la plage de bureau (ni suivi ni distraction, pas une vraie pause
        # mesurée).
        day_minutes = (OVERVIEW_DAY_END_HOUR - OVERVIEW_DAY_START_HOUR) * 60
        focused_minutes = self._summary.focused_seconds // 60
        distracted_minutes = self._summary.distracted_seconds // 60
        window_minutes = max(day_minutes, focused_minutes + distracted_minutes)
        pause_minutes = window_minutes - focused_minutes - distracted_minutes
        segments = [
            (focused_minutes / window_minutes, theme.teal),
            (distracted_minutes / window_minutes, theme.amber),
            (pause_minutes / window_minutes, theme.slate_200),
        ]
        layout.addWidget(TimelineBar(segments))

        axis = QHBoxLayout()
        hours = range(OVERVIEW_DAY_START_HOUR, OVERVIEW_DAY_END_HOUR + 1, 2)
        for index, hour in enumerate(hours):
            if index > 0:
                axis.addStretch(1)
            axis.addWidget(make_label(format_hour_label(hour), color=theme.slate_300, size=10))
        layout.addLayout(axis)
        return card

    def _build_overview_days_chart(self, theme: Theme, data: RangeSummaryView) -> QWidget:
        """Construit le graphique "Jour par jour" (écran "Bilan", périodes Semaine/Mois).

        Remplace "Ta journée" pour ces deux périodes : plusieurs jours n'ont
        pas d'heure unique à représenter, mais un total productif/distrayant
        par jour — même widget `HourlyBars` que l'ancien rendu Python de
        "Concentration par heure" sur l'Accueil (remplacé depuis par
        `qml/HourlyCard.qml`, voir `_build_hero_qml`), un jour = une barre
        au lieu d'une heure.
        """
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.addWidget(make_label(tr("Jour par jour"), color=theme.slate_600, size=13, bold=True))
        header.addStretch(1)
        header.addLayout(self._build_legend_item(theme, tr("concentré"), theme.teal))
        header.addLayout(self._build_legend_item(theme, tr("distrait"), theme.amber))
        layout.addLayout(header)

        bar_colors = {
            "low": theme.teal_lighter,
            "mid": theme.teal_light,
            "high": theme.teal,
            "distracted": theme.amber,
            "empty": theme.track_bg,
        }
        bars = [(value, bar_colors[kind]) for _day, value, kind, _duration in data.day_bars]
        tooltips = [
            bar_tooltip(_format_weekday_full(day), kind, duration)
            for day, _value, kind, duration in data.day_bars
        ]
        layout.addWidget(HourlyBars(bars, tooltips=tooltips))

        # Jamais plus de ~6 étiquettes, même sur 30 jours (mois) : au-delà,
        # illisible. Une semaine (7 barres) affiche l'initiale de chaque jour,
        # un mois (30 barres) le quantième tous les `step` jours.
        is_week = len(data.day_bars) <= 7
        step = max(1, len(data.day_bars) // 6)
        axis = QHBoxLayout()
        for index, (day, _value, _kind, _duration) in enumerate(data.day_bars):
            if index % step != 0 and index != len(data.day_bars) - 1:
                continue
            label_text = _format_weekday_short(day) if is_week else str(day.day)
            if index > 0:
                axis.addStretch(1)
            axis.addWidget(make_label(label_text, color=theme.slate_300, size=10))
        layout.addLayout(axis)
        return card

    def _build_event_journal_widget(self, theme: Theme) -> EventJournalQmlWidget:
        """Construit la carte QML "Journal du jour" (écran "Bilan", "Aujourd'hui" seulement).

        Un événement par alerte envoyée ou verdict IA rendu (`DailySummaryView.
        events`, du plus récent au plus ancien) — pas agrégé sur plusieurs
        jours (une liste d'événements de 30 jours serait illisible, les
        cartes "Applications productives"/"Distractions interceptées"
        couvrent déjà la vue agrégée pour "Semaine"/"Mois").
        """
        payload = build_event_journal_payload(self._summary, theme)
        return EventJournalQmlWidget(payload, parent=self)

    def _build_overview_productive_apps(self, theme: Theme) -> QWidget:
        """Construit la carte "Applications productives" (écran "Bilan").

        Mêmes données réelles que la carte du même nom sur l'Accueil
        (via `_build_app_breakdown_card`, DRY), période active comprise
        (`_overview_summary()`). Pas de répartition thématique
        ("Développement"/"Documentation"...) : aucun mapping application ->
        thème n'existe dans Focus Guard aujourd'hui — un classement par
        application réel est plus honnête qu'une fausse répartition par thème.
        """
        app_colors = (theme.teal, theme.teal_light, theme.teal_pale)
        return self._build_app_breakdown_card(
            theme,
            tr("Applications productives"),
            self._overview_summary().productive_apps,
            app_colors,
            shadow=False,
        )

    def _build_overview_distraction_log(self, theme: Theme) -> QWidget:
        """Construit la carte "Distractions interceptées" (écran "Bilan").

        Mêmes données réelles que la carte du même nom sur l'Accueil, période
        active comprise (`_overview_summary()`) — le détail événement par
        événement vit dans la carte "Journal du jour" (`Aujourd'hui` seulement,
        voir `_build_overview_event_journal`), pas ici.
        """
        data = self._overview_summary()
        distraction_colors = (theme.amber, theme.amber_light, theme.amber_lighter)
        return self._build_app_breakdown_card(
            theme,
            tr("Distractions interceptées"),
            data.distractions,
            distraction_colors,
            count_badge=data.distraction_count,
            shadow=False,
        )

    def _build_overview_end_of_day_section(self, theme: Theme) -> QWidget:
        """Construit la carte "Résumé de fin de journée" (écran "Bilan")."""
        return build_settings_section(theme, None, [self._build_end_of_day_summary_row(theme)])

    def _build_end_of_day_summary_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Résumé de fin de journée".

        Réutilisée telle quelle par l'écran "Bilan" et par la page de
        réglages de Focus Guard : les deux affichent le même réglage — câblé
        à `FocusGuard.end_of_day_summary_enabled`/`set_end_of_day_summary_enabled`
        via `end_of_day_summary_enabled_provider`/`on_end_of_day_summary_toggled`,
        même motif que la bascule "Lancer au démarrage de Windows".
        """
        toggle = ToggleSwitch(
            checked=self._end_of_day_summary_enabled,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        toggle.toggled.connect(self._on_end_of_day_summary_toggled)
        end_label = format_hour_label(self._office_hours[1])
        return build_settings_row(
            theme,
            tr("Résumé de fin de journée"),
            tr(
                "Un popup récapitulatif s'affiche à {hour}, à la fin des horaires de bureau."
            ).format(hour=end_label),
            toggle,
        )

    # ------------------------------------------------------------------ #
    # Écran "Consentements"
    # ------------------------------------------------------------------ #

    def _build_consents_screen(self, theme: Theme) -> QWidget:
        """Construit l'écran "Consentements"."""
        content = QWidget()
        style_frame(content, "ui-consents-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(20)

        layout.addWidget(
            build_page_header(
                theme,
                tr("Consentements"),
                tr("Tu décides de ce qu'Iris peut voir. Chaque accès est révocable à tout moment."),
            )
        )
        layout.addWidget(self._build_consent_info_banner(theme))
        layout.addWidget(self._build_granted_consents_section(theme))
        layout.addWidget(self._build_requested_consents_section(theme))
        layout.addWidget(self._build_consent_data_section(theme))
        layout.addStretch(1)
        return content

    def _build_consent_info_banner(self, theme: Theme) -> QWidget:
        """Construit le bandeau d'information "Tes données restent sur ton PC"."""
        banner = Card(bg=theme.green_surface, border=theme.green_surface_border, shadow=False)
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        layout.addWidget(
            make_icon_badge(
                "shield",
                accent=theme.green_dark,
                tint=theme.green_surface_border,
                box_size=36,
                icon_size=18,
            )
        )
        text_block = QVBoxLayout()
        text_block.setSpacing(3)
        text_block.addWidget(
            make_label(
                tr("Tes données restent sur ton PC"), color=theme.green_dark, size=13, bold=True
            )
        )
        description = make_label(
            tr(
                "Les captures d'écran vivent uniquement en mémoire et ne sont jamais écrites sur "
                "disque. Tes clés API sont gardées dans le trousseau Windows."
            ),
            color=theme.slate_600,
            size=12,
        )
        description.setWordWrap(True)
        text_block.addWidget(description)
        layout.addLayout(text_block, 1)
        return banner

    def _build_granted_consents_section(self, theme: Theme) -> QWidget:
        """Construit la section "Accordés" (classification IA, IA des autres modules, réseau).

        La détection locale niveau 1 (`modules/focus_guard/detector.categorize`,
        titre/process de la fenêtre active) n'apparaît pas ici : rien ne
        quitte le PC, ce n'est pas un choix de confidentialité à afficher
        parmi les consentements — seule la classification IA (niveau 2,
        titre de fenêtre envoyé à Groq) en est un vrai, révocable ici,
        reflète l'état réel de `shared/iris_memory` via
        `self._ai_consent_granted`. Gaston : "pas besoin d'afficher ça si
        c'est local, il y a aucune info qui quitte le PC."
        """
        rows = [
            self._build_granted_consent_row(
                theme,
                icon_key="screen",
                title=tr("Classification IA (cas ambigus)"),
                module_label="Focus Guard",
                description=tr(
                    "Quand une activité n'est pas reconnue par les règles locales, le titre de "
                    "la fenêtre et le nom de l'application sont envoyés à l'IA (Groq) pour "
                    "trancher si c'est une distraction. Jamais de capture d'écran. Le titre et "
                    "la réponse restent enregistrés sur ton PC, pour ne pas redemander."
                ),
                meta=tr("Actif") if self._ai_consent_granted else tr("Désactivé"),
                checked=self._ai_consent_granted,
                on_toggled=self._on_ai_consent_toggled,
            ),
        ]
        for info in (module for section in self._catalog for module in section.modules):
            if info.key not in self._ai_modules or info.key not in _AI_CONSENTS:
                continue
            controls = self._ai_modules[info.key]
            title, description = _AI_CONSENTS[info.key]
            granted = controls.ai_consent_granted
            rows.append(
                self._build_granted_consent_row(
                    theme,
                    icon_key=info.icon,
                    title=tr(title),
                    module_label=info.name,
                    description=tr(description),
                    meta=tr("Actif") if granted else tr("Désactivé"),
                    checked=granted,
                    on_toggled=partial(self._on_module_ai_consent_toggled, controls),
                )
            )
        if self._portfolio is not None:
            is_on = self._portfolio.status is not ModuleStatus.PAUSED
            rows.append(
                self._build_granted_consent_row(
                    theme,
                    icon_key="portfolio",
                    title=tr(MARKET_DATA_TITLE),
                    module_label="Portfolio",
                    description=tr(MARKET_DATA_DESCRIPTION),
                    meta=tr("Actif") if is_on else tr("Désactivé"),
                    checked=is_on,
                    on_toggled=partial(self._on_module_toggled, self._portfolio),
                )
            )
        if self._actions is not None and (listening := self._actions.hands_free) is not None:
            rows.append(
                self._build_granted_consent_row(
                    theme,
                    icon_key="microphone",
                    title=tr(HANDS_FREE_TITLE),
                    module_label="Autonomous Actions",
                    description=tr(HANDS_FREE_MICROPHONE),
                    meta=tr("Actif") if listening.is_on else tr("Désactivé"),
                    checked=listening.is_on,
                    on_toggled=partial(self._on_hands_free_toggled, listening),
                )
            )
        if self._finance is not None and self._finance.agreement is not None:
            connection = self._finance.agreement
            is_on = connection.is_allowed
            # Le reste se dit dans le module. Mais sans la clé, sa carte n'y est plus.
            left = ["maybe_open"] if connection.may_be_open else []
            if connection.problem in BANK_NOT_CLOSED:
                left.append(connection.problem)
            rows.append(
                self._build_granted_consent_row(
                    theme,
                    icon_key="finance",
                    title=tr(BANK_TITLE),
                    module_label="Finance Tracker",
                    description=f"{tr(BANK_AGREEMENT)} {tr(BANK_WITHDRAWAL)}",
                    meta=tr("Actif") if is_on else tr("Désactivé"),
                    checked=is_on,
                    on_toggled=partial(self._on_bank_consent_toggled, connection),
                    warning=" ".join(tr(BANK_PROBLEM_TEXTS[problem]) for problem in left),
                )
            )
        return build_settings_section(theme, tr("Accordés"), rows)

    def _build_granted_consent_row(
        self,
        theme: Theme,
        *,
        icon_key: str,
        title: str,
        module_label: str,
        description: str,
        meta: str,
        checked: bool,
        on_toggled: Callable[[bool], None],
        warning: str = "",
    ) -> QWidget:
        """Construit une ligne de consentement déjà accordé, révocable.

        Args:
            on_toggled: Appelé avec le nouvel état quand l'utilisateur
                bascule l'interrupteur.
            warning: Ce qui n'a pas marché, déjà traduit. Vide sinon.
        """
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 14, 0, 14)
        layout.setSpacing(14)
        layout.addWidget(
            make_icon_badge(
                icon_key, accent=theme.slate_600, tint=theme.slate_100, box_size=40, icon_size=20
            )
        )

        text_block = QVBoxLayout()
        text_block.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(make_label(title, color=theme.slate_900, size=13, bold=True))
        title_row.addWidget(
            make_pill(module_label, fg=theme.slate_600, bg=theme.slate_100, size=10, bold=True)
        )
        title_row.addStretch(1)
        text_block.addLayout(title_row)
        description_label = make_label(description, color=theme.slate_500, size=12)
        description_label.setWordWrap(True)
        text_block.addWidget(description_label)
        text_block.addWidget(make_label(meta, color=theme.slate_400, size=11))
        if warning:
            text_block.addWidget(make_paragraph(warning, theme.red, size=12))
        layout.addLayout(text_block, 1)

        control_block = QVBoxLayout()
        control_block.setSpacing(6)
        toggle = ToggleSwitch(
            checked=checked, on_color=theme.teal, off_color=theme.slate_200, knob_color=theme.white
        )
        toggle.toggled.connect(on_toggled)
        control_block.addWidget(toggle, 0, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(control_block)
        return row

    def _build_requested_consents_section(self, theme: Theme) -> QWidget:
        """Construit la section "Demandés par d'autres modules" (pas encore accordés)."""
        rows = [
            self._build_requested_consent_row(theme, icon_key, name, description, module_name, plan)
            for icon_key, name, description, module_name, plan in _PLACEHOLDER_REQUESTED_CONSENTS
        ]
        return build_settings_section(theme, tr("Demandés par d'autres modules"), rows)

    def _build_requested_consent_row(
        self, theme: Theme, icon_key: str, name: str, description: str, module_name: str, plan: Plan
    ) -> QWidget:
        """Construit une ligne de consentement pas encore demandé."""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 14, 0, 14)
        layout.setSpacing(14)
        layout.addWidget(
            make_icon_badge(
                icon_key,
                accent=theme.inactive_accent,
                tint=theme.inactive_tint,
                box_size=40,
                icon_size=20,
            )
        )

        text_block = QVBoxLayout()
        text_block.setSpacing(2)
        text_block.addWidget(make_label(tr(name), color=theme.slate_700, size=13, bold=True))
        text_block.addWidget(make_label(tr(description), color=theme.slate_500, size=12))
        layout.addLayout(text_block, 1)

        layout.addWidget(
            make_label(f"{module_name} · {plan.value}", color=theme.slate_400, size=11)
        )
        layout.addWidget(
            make_pill(
                tr("Pas encore demandé"), fg=theme.slate_500, bg=theme.slate_100, size=10, bold=True
            )
        )
        return row

    def _build_consent_data_section(self, theme: Theme) -> QWidget:
        """Construit la section "Tes données" : où elles sont, et de quoi les voir."""
        open_folder = make_button(
            tr("Ouvrir le dossier"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        open_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_data_dir())))
        )
        row = build_settings_row(
            theme,
            tr("Mémoire locale d'Iris"),
            tr("Tes réglages, tes accords et ce que retiennent les modules, dans un seul dossier."),
            open_folder,
        )
        return build_settings_section(theme, tr("Tes données"), [row])

    # ------------------------------------------------------------------ #
    # Écran "Focus Guard" (détail / réglages d'un module)
    # ------------------------------------------------------------------ #

    def _build_focus_guard_detail_screen(self, theme: Theme) -> QWidget:
        """Construit la page de réglages du module Focus Guard.

        Accessible depuis le bouton "Configurer" de l'écran "Modules".
        """
        content = QWidget()
        style_frame(content, "ui-focus-guard-detail-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(16)

        layout.addWidget(
            build_module_breadcrumb(theme, "Focus Guard", lambda: self._navigate(SCREEN_MODULES))
        )
        layout.addWidget(
            build_module_header(
                theme,
                icon_key="focus",
                name="Focus Guard",
                status=self._focus_guard_status(),
                toggle=self._build_running_toggle(theme),
            )
        )
        layout.addWidget(
            build_settings_section(
                theme, tr("Surveillance"), self._build_focus_guard_surveillance_rows(theme)
            )
        )
        layout.addWidget(
            build_settings_section(
                theme, tr("Bilan et rappels"), self._build_focus_guard_reports_rows(theme)
            )
        )
        layout.addWidget(
            build_settings_section(
                theme, tr("Toujours du travail"), self._build_work_list_rows(theme)
            )
        )
        if self._on_history_cleared is not None:
            layout.addWidget(self._build_focus_guard_data_section(theme))
        layout.addStretch(1)
        return content

    def _build_focus_guard_surveillance_rows(self, theme: Theme) -> list[QWidget]:
        """Construit les lignes de réglage de la section "Surveillance"."""
        return [
            self._build_office_hours_row(theme),
            self._build_surveillance_override_row(theme),
            self._build_mode_switch_row(theme),
            self._build_pomodoro_durations_row(theme),
            self._build_pomodoro_cycles_row(theme),
            self._build_popup_auto_close_row(theme),
        ]

    def _build_office_hours_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Horaires de bureau".

        Réglage réel (pas de présentation) : chaque champ relaie son
        changement vers `main.py`/`FocusGuard.set_office_hours` via
        `_on_office_hours_changed`, sur `editingFinished` plutôt que
        `valueChanged` — ces champs n'ont pas de flèches (`_style_spin_box`
        les masque, seule la saisie clavier reste possible) : `valueChanged`
        se déclencherait à CHAQUE caractère tapé, et `_rebuild()` (déclenché
        à chaque changement, même choix qu'ailleurs dans ce fichier)
        détruirait le champ en cours de frappe avant que l'utilisateur ait
        fini — `editingFinished` ne se déclenche qu'une fois, à la touche
        Entrée ou à la perte de focus.
        """
        start_h, end_h = self._office_hours
        start_spin = self._build_hour_spin_box(theme, start_h)
        end_spin = self._build_hour_spin_box(theme, end_h)

        def _on_either_finished() -> None:
            self._on_office_hours_changed(start_spin.value(), end_spin.value())

        start_spin.editingFinished.connect(_on_either_finished)
        end_spin.editingFinished.connect(_on_either_finished)

        control = QWidget()
        row = QHBoxLayout(control)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(start_spin)
        row.addWidget(make_label("–", color=theme.slate_400, size=12))
        row.addWidget(end_spin)
        return build_settings_row(
            theme,
            tr("Horaires de bureau"),
            tr(
                "Iris compte ton temps à toute heure. Hors de cette plage, pas d'alerte, sauf en"
                " Pomodoro ou en Deep Work."
            ),
            control,
        )

    def _build_surveillance_override_toggles(self, theme: Theme) -> QWidget:
        """Construit les 2 bascules de forçage manuel de la surveillance.

        Même motif que `_build_mode_toggles` (Pomodoro/Deep Work) : pas de
        3e bouton "Auto" séparé — désactiver celle déjà active y revient
        (`SURVEILLANCE_OVERRIDE_AUTO`). `_rebuild()` (déclenché par
        `_on_surveillance_override_changed`) redessine les 2 bascules à
        partir de `self._surveillance_override`, désactiver l'une active
        implicitement l'autre à l'affichage suivant sans synchronisation
        manuelle.
        """
        options = (
            (SURVEILLANCE_OVERRIDE_FORCED_ACTIVE, tr("Forcer active")),
            (SURVEILLANCE_OVERRIDE_FORCED_INACTIVE, tr("Forcer inactive")),
        )
        control = QWidget()
        row = QHBoxLayout(control)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        for value, label in options:
            active = value == self._surveillance_override
            toggle = ToggleSwitch(
                checked=active,
                on_color=theme.teal,
                off_color=theme.slate_200,
                knob_color=theme.white,
            )
            toggle.toggled.connect(
                lambda checked, v=value: self._on_surveillance_override_changed(
                    v if checked else SURVEILLANCE_OVERRIDE_AUTO
                )
            )
            pair = QHBoxLayout()
            pair.setSpacing(6)
            pair.addWidget(make_label(label, color=theme.slate_700, size=12))
            pair.addWidget(toggle)
            row.addLayout(pair)
        return control

    def _build_surveillance_override_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Forçage manuel" (hors/pendant les horaires de bureau)."""
        return build_settings_row(
            theme,
            tr("Forçage manuel"),
            tr(
                "Force la surveillance active ou inactive, même hors ou pendant les horaires de"
                " bureau."
            ),
            self._build_surveillance_override_toggles(theme),
        )

    def _build_mode_switch_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Mode actif" (bascules Pomodoro/Deep Work).

        Bascule réelle (pas un réglage de démarrage) : clique un mode et
        `FocusGuard.set_mode()` est appelé immédiatement via
        `HomeWindow._on_focus_mode_changed` (voir `main.py`). Les 2 boutons
        viennent de `_build_mode_toggles`, partagée avec la rangée
        Focus Guard de l'écran "Modules" (DRY) — pas de 3e bouton "Libre" ici
        non plus, voir sa docstring.
        """
        return build_settings_row(
            theme,
            tr("Mode actif"),
            tr("Focus Guard surveille par défaut — active Pomodoro ou Deep Work depuis ce socle."),
            self._build_mode_toggles(theme),
        )

    def _validate_pomodoro_durations(
        self, work_min: int, short_break_min: int, long_break_min: int
    ) -> str | None:
        """Valide les 3 durées Pomodoro.

        Args:
            work_min: Durée de travail proposée (minutes).
            short_break_min: Durée de pause courte proposée (minutes).
            long_break_min: Durée de pause longue proposée (minutes).

        Returns:
            Le message d'erreur traduit si une règle est violée, sinon `None`.
        """
        if not (
            POMODORO_WORK_DURATION_MIN_MINUTES <= work_min <= POMODORO_WORK_DURATION_MAX_MINUTES
        ):
            return tr("Le temps de travail doit être entre {min} et {max} min.").format(
                min=POMODORO_WORK_DURATION_MIN_MINUTES, max=POMODORO_WORK_DURATION_MAX_MINUTES
            )
        if short_break_min > work_min or long_break_min > work_min:
            return tr("Une pause ne peut pas dépasser le temps de travail.")
        return None

    def _build_pomodoro_durations_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Durées Pomodoro" (3 champs numériques + erreur).

        Réglage réel — même raison que `_build_office_hours_row` d'utiliser
        `editingFinished` plutôt que `valueChanged` sur chacun des 3 champs.
        Travail borné à [5, 60] min, et aucune pause ne peut dépasser le
        temps de travail (retour de Gaston, 2026-12-17) : une valeur qui
        viole une de ces règles est refusée (champs remis à la dernière
        valeur valide) et signalée par un message d'erreur sous les champs.
        """
        work_min, short_break_min, long_break_min = self._pomodoro_durations
        fields = (
            (tr("Travail"), work_min),
            (tr("Pause courte"), short_break_min),
            (tr("Pause longue"), long_break_min),
        )
        spin_boxes = [self._build_minutes_spin_box(theme, minutes) for _, minutes in fields]
        control = self._build_labeled_spin_boxes(theme, [label for label, _ in fields], spin_boxes)

        error_label = make_label("", color=theme.red, size=11)
        error_label.setWordWrap(True)
        error_label.hide()

        def _on_any_finished() -> None:
            work, short_break, long_break = (box.value() for box in spin_boxes)
            error = self._validate_pomodoro_durations(work, short_break, long_break)
            if error is not None:
                error_label.setText(error)
                error_label.show()
                for box, minutes in zip(spin_boxes, self._pomodoro_durations, strict=True):
                    box.blockSignals(True)
                    box.setValue(minutes)
                    box.blockSignals(False)
                return
            error_label.hide()
            self._on_pomodoro_durations_changed(work, short_break, long_break)

        for spin_box in spin_boxes:
            spin_box.editingFinished.connect(_on_any_finished)

        wrapper = QWidget()
        wrapper_layout = QVBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(0, 0, 0, 0)
        wrapper_layout.setSpacing(4)
        wrapper_layout.addWidget(
            build_settings_row(
                theme,
                tr("Durées Pomodoro"),
                tr("Travail, pause courte et pause longue, en minutes."),
                control,
            )
        )
        wrapper_layout.addWidget(error_label)
        return wrapper

    def _build_labeled_spin_boxes(
        self, theme: Theme, labels: list[str], spin_boxes: list[QSpinBox]
    ) -> QWidget:
        """Aligne des champs numériques, chacun sous son libellé."""
        control = QWidget()
        row = QHBoxLayout(control)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        for label, spin_box in zip(labels, spin_boxes, strict=True):
            column = QVBoxLayout()
            column.setSpacing(3)
            column.addWidget(make_label(label, color=theme.slate_400, size=10))
            column.addWidget(spin_box)
            row.addLayout(column)
        return control

    def _build_pomodoro_cycles_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Cycles Pomodoro" (sessions par cycle, cycles).

        `editingFinished`, même raison que `_build_office_hours_row`. Aucun
        message d'erreur : les champs refusent d'eux-mêmes une valeur hors plage.
        """
        spin_boxes = [self._build_count_spin_box(theme, count) for count in self._pomodoro_cycles]
        sessions_spin, cycles_spin = spin_boxes
        for spin_box in spin_boxes:
            spin_box.editingFinished.connect(
                lambda: self._on_pomodoro_cycles_changed(sessions_spin.value(), cycles_spin.value())
            )
        return build_settings_row(
            theme,
            tr("Cycles Pomodoro"),
            tr("Après le dernier cycle, Iris te demande si tu repars."),
            self._build_labeled_spin_boxes(
                theme, [tr("Sessions par cycle"), tr("Cycles")], spin_boxes
            ),
        )

    def _build_popup_auto_close_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Fermeture automatique du popup".

        Réglage réel — même raison que `_build_office_hours_row` d'utiliser
        `editingFinished` plutôt que `valueChanged`.
        """
        spin_box = QSpinBox()
        spin_box.setRange(5, 120)
        spin_box.setValue(self._popup_auto_close_s)
        spin_box.setSuffix(f" {tr('sec')}")
        self._style_spin_box(spin_box, theme)
        spin_box.editingFinished.connect(
            lambda: self._on_popup_auto_close_changed(spin_box.value())
        )
        return build_settings_row(
            theme,
            tr("Fermeture automatique du popup"),
            tr("Délai avant fermeture si aucune action n'est prise."),
            spin_box,
        )

    def _build_hour_spin_box(self, theme: Theme, hour: int) -> QSpinBox:
        """Construit un champ numérique d'heure (0-23h)."""
        spin_box = QSpinBox()
        spin_box.setRange(0, 23)
        spin_box.setValue(hour)
        spin_box.setSuffix("h")
        self._style_spin_box(spin_box, theme)
        return spin_box

    def _build_count_spin_box(self, theme: Theme, count: int) -> QSpinBox:
        """Construit un champ numérique de quantité (1 à `POMODORO_MAX_COUNT`)."""
        spin_box = QSpinBox()
        spin_box.setRange(1, POMODORO_MAX_COUNT)
        spin_box.setValue(count)
        self._style_spin_box(spin_box, theme)
        return spin_box

    def _build_minutes_spin_box(self, theme: Theme, minutes: int) -> QSpinBox:
        """Construit un champ numérique de durée en minutes."""
        spin_box = QSpinBox()
        spin_box.setRange(1, 180)
        spin_box.setValue(minutes)
        spin_box.setSuffix(f" {tr('min')}")
        self._style_spin_box(spin_box, theme)
        return spin_box

    def _style_spin_box(self, spin_box: QSpinBox, theme: Theme) -> None:
        """Applique un style cohérent avec le design à un `QSpinBox`.

        Masque les flèches natives (`NoButtons`) : tous les autres contrôles
        de l'app sont peints à la main (`ToggleSwitch`, `make_button`...),
        les flèches natives détonnent visuellement et, en plus, se
        chevauchaient avec le texte dans ce champ étroit.
        """
        spin_box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin_box.setFixedWidth(72)
        spin_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin_box.setStyleSheet(
            "QSpinBox {"
            f" background-color: {theme.bg_card}; color: {theme.slate_700};"
            f" border: 1px solid {theme.slate_200}; border-radius: 8px;"
            " padding: 4px 6px; font-size: 12px; font-weight: 600;"
            "}"
        )

    def _build_focus_guard_reports_rows(self, theme: Theme) -> list[QWidget]:
        """Construit les lignes de réglage de la section "Bilan et rappels"."""
        return [
            self._build_end_of_day_summary_row(theme),
            self._build_break_reminder_row(theme),
        ]

    def _build_break_reminder_row(self, theme: Theme) -> QWidget:
        """Construit la ligne de réglage "Rappel de pause".

        Même motif que `_build_end_of_day_summary_row` : réglage réel câblé
        à `FocusGuard.break_reminder_enabled`/`set_break_reminder_enabled`
        via `break_reminder_enabled_provider`/`on_break_reminder_toggled`.
        """
        toggle = ToggleSwitch(
            checked=self._break_reminder_enabled,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        toggle.toggled.connect(self._on_break_reminder_toggled)
        return build_settings_row(
            theme,
            tr("Rappel de pause"),
            tr("Alerte après une période prolongée sans pause."),
            toggle,
        )

    def _build_work_list_rows(self, theme: Theme) -> list[QWidget]:
        """Construit la liste des pages et applis marquées « C'est du travail »."""
        rows = [
            build_settings_row(
                theme,
                tr("Pages et applis de travail"),
                tr(
                    "Quand Iris se trompe, clique « C'est du travail » sur l'alerte : elle ne "
                    "signalera plus cette page ou cette appli."
                ),
                QWidget(),
            )
        ]
        items = self._work_list_provider() if self._work_list_provider is not None else ()
        return rows + [self._build_work_item_row(theme, item) for item in items]

    def _build_work_item_row(self, theme: Theme, item: str) -> QWidget:
        """Construit la ligne d'une page ou d'une appli de travail, avec son bouton "Retirer"."""
        remove_button = make_button(
            tr("Retirer"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        remove_button.clicked.connect(lambda: self._on_work_item_removed(item))
        shown = QFontMetrics(self.font()).elidedText(
            item, Qt.TextElideMode.ElideRight, _WORK_ITEM_MAX_WIDTH_PX
        )
        return build_settings_row(theme, shown, "", remove_button)

    def _on_work_item_removed(self, item: str) -> None:
        """Relaie le retrait d'une page ou d'une appli de travail vers `main.py`."""
        if self._on_work_item_removed_callback is not None:
            self._on_work_item_removed_callback(item)

    def _build_focus_guard_data_section(self, theme: Theme) -> QWidget:
        """Construit la section "Données du module" (historique + effacement)."""
        clear = make_button(
            tr("Effacer l'historique"), bg=theme.bg_card, fg=DANGER_TEXT, border=DANGER_TEXT
        )
        clear.clicked.connect(self._clear_history)
        text = "Sessions, distractions et classifications enregistrées localement."
        if self._is_history_stuck:
            text = "Iris n'a pas pu effacer l'historique. Réessaie dans un instant."
        row = build_settings_row(theme, tr("Historique Focus Guard"), tr(text), clear)
        return build_settings_section(theme, tr("Données du module"), [row])

    def _clear_history(self) -> None:
        """Efface l'historique de Focus Guard, après avoir demandé."""
        question = tr(
            "Tes bilans du jour, de la semaine et du mois repartiront de zéro. Ta liste « Toujours "
            "du travail » ne change pas. C'est définitif."
        )
        title = tr("Effacer l'historique de Focus Guard ?")
        if self._on_history_cleared is None or not confirm(
            self, title, question, tr("Effacer"), is_final=True
        ):
            return
        self._is_history_stuck = not self._on_history_cleared()
        self._refresh_live_data()

    # ------------------------------------------------------------------ #
    # Section héro (bilan Focus Guard)
    # ------------------------------------------------------------------ #

    def _build_hero_qml(self, theme: Theme) -> QWidget:
        """Construit la rangée héro et le catalogue de modules en QML.

        Remplace l'ancienne rangée en widgets Qt (anneau `FocusRing`, barres
        `HourlyBars`...) ainsi que la grille de tuiles du catalogue par
        `shared/launcher/qml/AccueilContent.qml` — mêmes données
        (`self._summary`, `self._catalog`), rendu plus proche de la maquette
        validée avec Gaston (animations d'entrée, ombres douces). Voir
        `.claude/registry.md` pour la décision et `qml_data_adapter.py` pour
        la mise en forme des données.
        """
        payload = build_home_payload(self._summary, theme)
        payload["catalog"] = build_catalog_payload(
            self._catalog,
            CURRENT_PLAN,
            self._tile_statuses(),
        )
        widget = AccueilQmlWidget(
            payload,
            skip_intro=self._qml_intro_played,
            on_open_module=self._on_tile_opened,
            on_module_toggled=self._on_tile_toggled,
        )
        self._qml_intro_played = True
        return widget

    def _tile_statuses(self) -> dict[str, TileStatus]:
        """État de la tuile de chaque module actif."""
        running = self._focus_guard_running
        statuses = {
            FOCUS_GUARD_KEY: TileStatus(
                on=running,
                live=running,
                label=tr("En cours") if running else tr("En pause"),
                metric=self._summary.focused_time_label,
                metric_label=tr("concentré aujourd'hui"),
            )
        }
        for key, module in self._modules.items():
            statuses[key] = module_tile(module.status)
        if self._tutor is not None:
            statuses[TUTOR_KEY] = tutor_tile(self._tutor)
        if self._portfolio is not None:
            statuses[PORTFOLIO_KEY] = ideas_tile(self._portfolio)
        if self._finance is not None:
            statuses[FINANCE_TRACKER_KEY] = finance_tile(self._finance)
        return statuses

    def _build_legend_item(self, theme: Theme, text: str, color: str) -> QHBoxLayout:
        """Construit une entrée de légende (carré coloré + texte)."""
        item = QHBoxLayout()
        item.setSpacing(5)
        swatch = QFrame()
        swatch.setFixedSize(9, 9)
        swatch.setStyleSheet(f"background-color: {color}; border-radius: 2px;")
        item.addWidget(swatch)
        item.addWidget(make_label(text, color=theme.slate_500, size=11))
        return item

    def _build_app_breakdown_card(
        self,
        theme: Theme,
        title: str,
        apps: tuple[tuple[str, str, float], ...],
        colors: tuple[str, str, str],
        *,
        count_badge: int | None = None,
        shadow: bool = True,
    ) -> QWidget:
        """Construit une carte de répartition par application (jusqu'à 3 lignes).

        Réutilisée par les deux cartes "Applications productives"/"Distractions
        interceptées" de l'écran "Bilan" (l'Accueil a son équivalent QML
        depuis `qml/AppsCard.qml`, voir `_build_hero_qml`) : une seule boucle
        d'affichage au lieu de la dupliquer (DRY). `apps` peut avoir moins de
        3 entrées (ex. une seule distraction aujourd'hui) : pas de
        `strict=True` sur le zip, pour ne jamais exiger un emplacement vide
        en face d'une couleur inutilisée.
        """
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=shadow)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(11)

        header = QHBoxLayout()
        header.addWidget(make_label(title, color=theme.slate_600, size=13, bold=True))
        if count_badge is not None:
            header.addStretch(1)
            header.addWidget(
                make_pill(
                    str(count_badge),
                    fg=theme.amber_dark,
                    bg=theme.amber_badge_bg,
                    bold=True,
                    size=11,
                )
            )
        layout.addLayout(header)

        for (name, duration, fraction), bar_color in zip(apps, colors, strict=False):
            layout.addWidget(
                LabeledProgress(
                    name,
                    duration,
                    fraction,
                    bar_color=bar_color,
                    label_color=theme.slate_700,
                    value_color=theme.slate_500,
                    track_color=theme.track_bg,
                )
            )
        return card
