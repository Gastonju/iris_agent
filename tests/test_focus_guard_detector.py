"""Tests de `modules/focus_guard/detector.py` — logique pure, sans PySide6/Win32."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from modules.focus_guard import constants
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionDetector,
    activity_label,
    build_alert_message,
    build_break_reminder_message,
    build_end_of_day_summary_message,
    categorize,
    format_duration,
    is_ignorable_window,
    is_within_work_hours,
    site_scope_label,
    work_key,
)
from modules.focus_guard.entities.activity_summary import DailySummary
from modules.focus_guard.window_watcher import ActiveWindow

_T0 = datetime(2026, 10, 15, 10, 0, 0)
_DAY = _T0.date()


def _daily_summary(
    *, productive_seconds: int, distracting_seconds: int, alert_count: int
) -> DailySummary:
    return DailySummary(
        day=_DAY,
        productive_seconds=productive_seconds,
        distracting_seconds=distracting_seconds,
        alert_count=alert_count,
        hourly_buckets=(),
        top_productive_apps=(),
        top_distracting_apps=(),
    )


def _window(process: str, title: str = "") -> ActiveWindow:
    return ActiveWindow(process_name=process, title=title)


def _poll(
    detector: DistractionDetector,
    window: ActiveWindow,
    category: ActivityCategory,
    now: datetime,
    *,
    seconds: int,
    step_s: int = 2,
) -> datetime:
    """Simule `seconds` d'observation continue toutes les `step_s` (poll réaliste).

    Returns:
        Le nouvel horodatage courant après ces observations.
    """
    elapsed = 0
    while elapsed < seconds:
        now += timedelta(seconds=step_s)
        elapsed += step_s
        detector.observe(window, category, now)
    return now


# ─── categorize / activity_label ───────────────────────────────────────────


def test_categorize_productive_keyword() -> None:
    window = _window("Code.exe", "detector.py - iris_agent - Visual Studio Code")
    assert categorize(window) is ActivityCategory.PRODUCTIVE


def test_categorize_distracting_keyword() -> None:
    window = _window("chrome.exe", "Instagram.com - feed")
    assert categorize(window) is ActivityCategory.DISTRACTING


def test_categorize_recognizes_instagrams_real_chrome_tab_title() -> None:
    """Le titre réel observé ("Instagram - Google Chrome") ne contient pas
    "instagram.com" — sans le mot-clé nu, cette fenêtre tombait toujours en
    `UNKNOWN` (retour de Gaston, 2026-12-15)."""
    window = _window("chrome.exe", "Instagram - Google Chrome")
    assert categorize(window) is ActivityCategory.DISTRACTING


def test_categorize_unknown_when_no_keyword_matches() -> None:
    window = _window("lejeu.exe", "Un jeu quelconque")
    assert categorize(window) is ActivityCategory.UNKNOWN


def test_categorize_youtube_is_unknown_not_hardcoded() -> None:
    """YouTube/Vimeo n'ont aucune entrée dédiée : ils tombent naturellement en UNKNOWN."""
    window = _window("chrome.exe", "Cours de Python complet - YouTube")
    assert categorize(window) is ActivityCategory.UNKNOWN


# ─── Équivalents Linux (noms de process sans suffixe `.exe`) ──────────────


def test_categorize_recognizes_linux_steam_process_name() -> None:
    """ "steam.exe" ne matche jamais le process Linux réel ("steam", sans suffixe)."""
    window = _window("steam", "Steam")
    assert categorize(window) is ActivityCategory.DISTRACTING


def test_categorize_recognizes_linux_zoom_process_name() -> None:
    window = _window("zoom", "Zoom Meeting")
    assert categorize(window) is ActivityCategory.PRODUCTIVE


def test_categorize_recognizes_linux_terminal_emulators() -> None:
    for process in ("gnome-terminal", "konsole", "xterm"):
        window = _window(process, "")
        assert categorize(window) is ActivityCategory.PRODUCTIVE


def test_categorize_recognizes_linux_file_managers() -> None:
    for process in ("nautilus", "thunar", "nemo", "pcmanfm"):
        window = _window(process, "")
        assert categorize(window) is ActivityCategory.PRODUCTIVE


def test_activity_label_uses_display_name_for_distracting_keyword() -> None:
    window = _window("chrome.exe", "Instagram.com - feed")
    assert activity_label(window) == "Instagram"


def test_activity_label_falls_back_to_window_title() -> None:
    window = _window("lejeu.exe", "Un jeu quelconque")
    assert activity_label(window) == "Un jeu quelconque"


def test_activity_label_falls_back_to_process_name_when_title_empty() -> None:
    window = _window("lejeu.exe", "")
    assert activity_label(window) == "lejeu.exe"


def test_activity_label_truncates_long_titles() -> None:
    long_title = "x" * (constants.ACTIVITY_LABEL_MAX_LENGTH + 20)
    window = _window("lejeu.exe", long_title)
    label = activity_label(window)
    assert len(label) == constants.ACTIVITY_LABEL_MAX_LENGTH
    assert label.endswith("…")


def test_activity_label_does_not_truncate_short_titles() -> None:
    window = _window("lejeu.exe", "Court")
    assert activity_label(window) == "Court"


def test_activity_label_strips_leading_notification_badge_count() -> None:
    """Chrome préfixe le titre par un compteur de notifications Gmail (ex. "(15631) ...")."""
    window = _window("chrome.exe", "(15631) Titre de la vidéo - YouTube")
    assert activity_label(window) == "Titre de la vidéo - YouTube"


@pytest.mark.parametrize(
    ("process", "title", "name"),
    [
        ("chrome.exe", "Vinted | Vêtements d'occasion - Google Chrome", "Vinted"),
        ("chrome.exe", "Play Chess Online - Chess.com - Google Chrome", "Chess.com"),
        ("chrome.exe", "Accueil / Pinterest - Google Chrome", "Pinterest"),
        ("RiotClientUx.exe", "Riot Client", "Riot Games"),
        ("cs2.exe", "Counter-Strike 2", "Counter-Strike 2"),
        ("chrome.exe", "GitHub (@github) • Instagram - Google Chrome", "Instagram"),
    ],
)
def test_known_distractions_are_recognised(process: str, title: str, name: str) -> None:
    window = _window(process, title)
    assert categorize(window) is ActivityCategory.DISTRACTING
    assert activity_label(window) == name


@pytest.mark.parametrize(
    ("process", "title", "name"),
    [
        ("chrome.exe", "gaston/iris_agent: assistant · GitHub - Google Chrome", "GitHub"),
        ("chrome.exe", "Cours de finance - Google Docs - Google Chrome", "Google Docs"),
        ("olk.exe", "Courrier - Gaston - Outlook", "Outlook"),
        ("ms-teams.exe", "Projet netflix | Microsoft Teams", "Teams"),
        ("Cursor.exe", "reddit_scraper.py - Cursor", "Cursor"),
        ("chrome.exe", "Netflix, Inc. (NFLX) - Yahoo Finance - Google Chrome", "Yahoo Finance"),
        ("chrome.exe", "How to scrape Instagram - Stack Overflow", "Stack Overflow"),
    ],
)
def test_known_work_tools_are_recognised(process: str, title: str, name: str) -> None:
    window = _window(process, title)
    assert categorize(window) is ActivityCategory.PRODUCTIVE
    assert activity_label(window) == name


@pytest.mark.parametrize(
    "title",
    [
        "Excellent but de dernière minute - YouTube",
        "Economic outlook 2027 - YouTube",
        "Zoom sur l'économie - YouTube",
        "Finding Nemo - YouTube",
    ],
)
def test_a_word_containing_an_app_name_is_left_to_the_ai(title: str) -> None:
    assert categorize(_window("chrome.exe", title)) is ActivityCategory.UNKNOWN


# ─── is_within_work_hours ──────────────────────────────────────────────────


def test_is_within_work_hours_at_start_boundary_is_included() -> None:
    assert is_within_work_hours(datetime(2026, 10, 15, constants.WORK_HOURS_START_H, 0)) is True


def test_is_within_work_hours_at_end_boundary_is_excluded() -> None:
    assert is_within_work_hours(datetime(2026, 10, 15, constants.WORK_HOURS_END_H, 0)) is False


def test_is_within_work_hours_before_start_is_excluded() -> None:
    assert (
        is_within_work_hours(datetime(2026, 10, 15, constants.WORK_HOURS_START_H - 1, 0)) is False
    )


def test_is_within_work_hours_respects_custom_bounds() -> None:
    """Horaires personnalisés (réglage utilisateur) : 7h-15h au lieu des 9h-20h par défaut."""
    assert is_within_work_hours(datetime(2026, 10, 15, 7, 0), start_h=7, end_h=15) is True
    assert is_within_work_hours(datetime(2026, 10, 15, 15, 0), start_h=7, end_h=15) is False
    assert is_within_work_hours(datetime(2026, 10, 15, 10, 0), start_h=7, end_h=15) is True
    assert is_within_work_hours(datetime(2026, 10, 15, 16, 0), start_h=7, end_h=15) is False


# ─── format_duration ────────────────────────────────────────────────────────


def test_format_duration_shows_seconds_under_a_minute() -> None:
    assert format_duration(45) == "45 s"


def test_format_duration_shows_minutes_under_an_hour() -> None:
    assert format_duration(12 * 60) == "12 min"


def test_format_duration_shows_hours_and_minutes_beyond_an_hour() -> None:
    assert format_duration(90 * 60) == "1 h 30"


# ─── build_alert_message ────────────────────────────────────────────────────


def test_alert_messages_change_tone_across_levels() -> None:
    messages = {build_alert_message("Instagram", None, level) for level in range(3)}
    assert len(messages) == 3


def test_alert_message_caps_at_last_template_beyond_range() -> None:
    assert build_alert_message("Instagram", None, 99) == build_alert_message("Instagram", None, 2)


def test_alert_message_shows_site_scope_instead_of_label_when_present() -> None:
    title, _phrase = build_alert_message("Funny cats - YouTube", "YouTube", 0)
    assert "YouTube" in title
    assert "Funny cats" not in title


def test_alert_message_shows_label_when_no_site_scope() -> None:
    title, _phrase = build_alert_message("Instagram", None, 0)
    assert "Instagram" in title


# ─── Accueil et fils des sites vidéo (sans contenu précis) ─────────────────


@pytest.mark.parametrize(
    ("title", "site"),
    [
        # Titre exact relevé chez Gaston le 2026-12-22, jugé "légitime" par l'IA.
        ("YouTube - Google Chrome", "YouTube"),
        ("(15631) YouTube - Google Chrome", "YouTube"),
        ("YouTube", "YouTube"),
        ("YouTube — Mozilla Firefox", "YouTube"),
        ("YouTube - Microsoft\u200b Edge", "YouTube"),
        ("YouTube - Personnel - Microsoft\u200b Edge", "YouTube"),
        ("YouTube et 3 autres pages - Personnel - Microsoft\u200b Edge", "YouTube"),
        ("YouTube and 1 more page - Personal - Microsoft\u200b Edge", "YouTube"),
        ("Abonnements - YouTube - Google Chrome", "YouTube"),
        ("(2) Subscriptions - YouTube — Mozilla Firefox", "YouTube"),
        ("Twitch - Google Chrome", "Twitch"),
    ],
)
def test_video_site_home_is_a_distraction_without_asking_the_ai(title: str, site: str) -> None:
    window = _window("chrome.exe", title)
    assert categorize(window) is ActivityCategory.DISTRACTING
    assert activity_label(window) == site


@pytest.mark.parametrize(
    "title",
    [
        "Cours de finance quantitative - YouTube - Google Chrome",
        "YouTube is dying - YouTube - Google Chrome",
        "YouTube - Recherche Google - Google Chrome",
        "youtube api python - Google Chrome",
        "Shorts - Boutique de sport - Google Chrome",
        "Shorts",
        " - ",
        "",
    ],
)
def test_other_titles_are_still_left_to_the_ai(title: str) -> None:
    assert categorize(_window("chrome.exe", title)) is ActivityCategory.UNKNOWN


def test_a_folder_named_youtube_is_not_a_distraction() -> None:
    assert categorize(_window("explorer.exe", "YouTube")) is ActivityCategory.PRODUCTIVE


# ─── build_end_of_day_summary_message ──────────────────────────────────────


def test_end_of_day_summary_message_reports_nothing_tracked_when_day_is_empty() -> None:
    summary = _daily_summary(productive_seconds=0, distracting_seconds=0, alert_count=0)
    assert "Aucune activité" in build_end_of_day_summary_message(summary)[1]


def test_end_of_day_summary_message_includes_productive_and_distracting_durations() -> None:
    summary = _daily_summary(productive_seconds=90 * 60, distracting_seconds=12 * 60, alert_count=3)
    _, message = build_end_of_day_summary_message(summary)
    assert "1 h 30" in message
    assert "12 min" in message
    assert "3 alerte" in message


def test_end_of_day_summary_message_includes_concentration_percentage() -> None:
    summary = _daily_summary(productive_seconds=75, distracting_seconds=25, alert_count=0)
    assert "75 %" in build_end_of_day_summary_message(summary)[1]


# ─── build_break_reminder_message ──────────────────────────────────────────


def test_break_reminder_message_includes_the_streak_duration() -> None:
    assert "1 h 30" in build_break_reminder_message(90 * 60)[1]


def test_break_reminder_message_mentions_pausing() -> None:
    assert "pause" in build_break_reminder_message(60 * 60)[0]


# ─── DistractionDetector ────────────────────────────────────────────────────


def test_observe_accumulates_time_on_distracting_window() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    detector.observe(window, ActivityCategory.DISTRACTING, _T0)
    detector.observe(window, ActivityCategory.DISTRACTING, _T0 + timedelta(seconds=30))
    assert detector.session.total_distracted_s() == 30


def test_observe_sets_requires_ai_confirmation_for_unknown() -> None:
    detector = DistractionDetector()
    window = _window("lejeu.exe", "Un jeu")
    detector.observe(window, ActivityCategory.UNKNOWN, _T0)
    assert detector.requires_ai_confirmation is True


def test_observe_keyword_distraction_does_not_require_ai_confirmation() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    detector.observe(window, ActivityCategory.DISTRACTING, _T0)
    assert detector.requires_ai_confirmation is False


def test_switching_distracting_apps_keeps_total_but_resets_current_app() -> None:
    """Zapper entre deux apps distrayantes garde le cumul général, pas le cumul par app.

    Polling continu (toutes les `step_s`) : condition réelle dont dépend ce
    comportement, voir `DistractionDetector.observe`.
    """
    detector = DistractionDetector()
    instagram = _window("chrome.exe", "Instagram.com")
    xbox = _window("xbox.exe", "Xbox")
    now = _T0
    detector.observe(instagram, ActivityCategory.DISTRACTING, now)
    now = _poll(detector, instagram, ActivityCategory.DISTRACTING, now, seconds=4 * 60)
    assert detector.session.total_distracted_s() == 4 * 60
    now = _poll(detector, xbox, ActivityCategory.DISTRACTING, now, seconds=2 * 60)
    assert detector.session.current_app_distracted_s() == 2 * 60
    assert detector.session.total_distracted_s() == 6 * 60


def test_brief_productive_dip_does_not_reset_accumulated_time() -> None:
    """Un aller-retour productif sous `DISTRACTION_RECOVERY_S` n'efface pas l'épisode."""
    detector = DistractionDetector()
    distracting = _window("chrome.exe", "Instagram.com")
    productive = _window("Code.exe", "Visual Studio Code")
    now = _T0
    detector.observe(distracting, ActivityCategory.DISTRACTING, now)
    now = _poll(detector, distracting, ActivityCategory.DISTRACTING, now, seconds=4 * 60)
    accumulated_before_dip = detector.session.total_distracted_s()
    assert accumulated_before_dip == 4 * 60
    now = _poll(
        detector,
        productive,
        ActivityCategory.PRODUCTIVE,
        now,
        seconds=constants.DISTRACTION_RECOVERY_S - 10,
    )
    now = _poll(detector, distracting, ActivityCategory.DISTRACTING, now, seconds=2)
    assert detector.session.total_distracted_s() == accumulated_before_dip + 2


def test_prolonged_productive_recovery_resets_the_episode() -> None:
    """Une reprise productive qui dépasse `DISTRACTION_RECOVERY_S` efface l'épisode."""
    detector = DistractionDetector()
    distracting = _window("chrome.exe", "Instagram.com")
    productive = _window("Code.exe", "Visual Studio Code")
    now = _T0
    detector.observe(distracting, ActivityCategory.DISTRACTING, now)
    now = _poll(detector, distracting, ActivityCategory.DISTRACTING, now, seconds=4 * 60)
    _poll(
        detector,
        productive,
        ActivityCategory.PRODUCTIVE,
        now,
        seconds=constants.DISTRACTION_RECOVERY_S + 10,
    )
    assert detector.session.total_distracted_s() == 0


def test_should_alert_false_below_threshold() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    detector.observe(window, ActivityCategory.DISTRACTING, _T0)
    detector.observe(window, ActivityCategory.DISTRACTING, _T0 + timedelta(seconds=30))
    assert detector.should_alert(_T0 + timedelta(seconds=30), threshold_s=60) is False


@pytest.mark.parametrize(
    ("process", "title", "expected"),
    [
        # Une page : son titre exact, sans le compteur de notifications.
        ("chrome.exe", "(3) Cours de maths - YouTube - Google Chrome", None),
        ("chrome.exe", "Netflix (NFLX) : cours de l'action - Google Chrome", None),
        ("firefox.exe", "Cours de maths — Mozilla Firefox", "Cours de maths — Mozilla Firefox"),
        # Edge ajoute le nombre d'onglets ouverts, qui change sans cesse.
        ("msedge.exe", "Cours et 3 autres pages - Personnel - Microsoft\u200b Edge", None),
        ("msedge.exe", "Cours et 1 autre page - Personnel - Microsoft\u200b Edge", None),
        # Un titre qui ressemble au compteur d'Edge reste entier ailleurs.
        ("chrome.exe", "Top 10 films et 20 séries - Google Chrome", None),
        # Une appli : toute l'appli, quel que soit son titre.
        ("Discord.exe", "#maths | Groupe de TD - Discord", "discord"),
        ("discord", "#général | Groupe de TD - Discord", "discord"),
    ],
)
def test_work_key_is_the_page_or_the_whole_app(
    process: str, title: str, expected: str | None
) -> None:
    if expected is None:
        expected = {
            "(3) Cours de maths - YouTube - Google Chrome": (
                "Cours de maths - YouTube - Google Chrome"
            ),
            "Cours et 3 autres pages - Personnel - Microsoft\u200b Edge": (
                "Cours - Personnel - Microsoft\u200b Edge"
            ),
            "Cours et 1 autre page - Personnel - Microsoft\u200b Edge": (
                "Cours - Personnel - Microsoft\u200b Edge"
            ),
        }.get(title, title)
    assert work_key(_window(process, title)) == expected


def test_should_alert_true_at_threshold() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    detector.observe(window, ActivityCategory.DISTRACTING, _T0)
    now = _T0 + timedelta(seconds=60)
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    assert detector.should_alert(now, threshold_s=60) is True


def test_should_alert_false_with_zero_threshold_and_no_accumulated_time() -> None:
    """Deep Work (`threshold_s=0`) juste après un `reset()` : pas d'alerte sans
    la moindre seconde accumulée (régression, retour de Gaston 2026-12-15 :
    fenêtre légitime minimisée alors que `accumulated_s` valait 0)."""
    detector = DistractionDetector()
    now = _T0
    assert detector.should_alert(now, threshold_s=0) is False


def test_should_alert_true_with_zero_threshold_once_time_accumulates() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    detector.observe(window, ActivityCategory.DISTRACTING, _T0)
    now = _T0 + timedelta(seconds=1)
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    assert detector.should_alert(now, threshold_s=0) is True


def test_should_alert_respects_cooldown_between_alerts() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    now = _T0
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    now += timedelta(seconds=60)
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    assert detector.should_alert(now, threshold_s=60) is True
    detector.record_alert_sent(now)
    now += timedelta(seconds=1)
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    assert detector.should_alert(now, threshold_s=60) is False


def test_should_alert_respects_max_alerts_per_session() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram.com")
    now = _T0
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    for _ in range(constants.MAX_ALERTS_PER_SESSION):
        now += timedelta(seconds=constants.ALERT_COOLDOWN_S + 1)
        detector.observe(window, ActivityCategory.DISTRACTING, now)
        assert detector.should_alert(now, threshold_s=1) is True
        detector.record_alert_sent(now)
    now += timedelta(seconds=constants.ALERT_COOLDOWN_S + 1)
    detector.observe(window, ActivityCategory.DISTRACTING, now)
    assert detector.should_alert(now, threshold_s=1) is False


# ─── unflushed_distracted_s / mark_distracted_seconds_flushed ──────────────


def test_unflushed_distracted_s_is_zero_before_any_observation() -> None:
    detector = DistractionDetector()
    assert detector.unflushed_distracted_s() == 0


def test_unflushed_distracted_s_tracks_accumulated_time_until_flushed() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram")
    now = _T0
    detector.observe(window, ActivityCategory.UNKNOWN, now)
    now = _poll(detector, window, ActivityCategory.UNKNOWN, now, seconds=90)
    assert detector.unflushed_distracted_s() == 90


def test_mark_distracted_seconds_flushed_resets_unflushed_amount() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Instagram")
    now = _T0
    detector.observe(window, ActivityCategory.UNKNOWN, now)
    now = _poll(detector, window, ActivityCategory.UNKNOWN, now, seconds=90)
    detector.mark_distracted_seconds_flushed()
    assert detector.unflushed_distracted_s() == 0
    now = _poll(detector, window, ActivityCategory.UNKNOWN, now, seconds=10)
    assert detector.unflushed_distracted_s() == 10


def test_switching_app_resets_unflushed_amount_even_if_not_flushed() -> None:
    """Une 2e alerte sur une app différente ne doit pas hériter du temps non flush de la 1re."""
    detector = DistractionDetector()
    instagram = _window("chrome.exe", "Instagram")
    xbox = _window("xbox.exe", "Xbox")
    now = _T0
    detector.observe(instagram, ActivityCategory.UNKNOWN, now)
    now = _poll(detector, instagram, ActivityCategory.UNKNOWN, now, seconds=90)
    now = _poll(detector, xbox, ActivityCategory.UNKNOWN, now, seconds=10)
    assert detector.unflushed_distracted_s() == 10


# ─── discount_confirmed_productive_s (verdict IA "légitime" après coup) ───


def test_discount_confirmed_productive_s_reduces_the_episode_total() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Focus music - YouTube")
    now = _T0
    detector.observe(window, ActivityCategory.UNKNOWN, now)
    now = _poll(detector, window, ActivityCategory.UNKNOWN, now, seconds=90)
    assert detector.session.total_distracted_s() == 90

    detector.discount_confirmed_productive_s(90)

    assert detector.session.total_distracted_s() == 0


def test_discount_confirmed_productive_s_never_goes_below_zero() -> None:
    detector = DistractionDetector()
    window = _window("chrome.exe", "Focus music - YouTube")
    now = _T0
    detector.observe(window, ActivityCategory.UNKNOWN, now)
    _poll(detector, window, ActivityCategory.UNKNOWN, now, seconds=10)

    detector.discount_confirmed_productive_s(999)

    assert detector.session.total_distracted_s() == 0


# ─── Fenêtre `UNKNOWN` abandonnée sans verdict (voir observe()) ────────────


def test_switching_away_from_an_unconfirmed_unknown_window_drops_its_time() -> None:
    """Une fenêtre `UNKNOWN` jamais tranchée (classification ratée/jamais tentée)
    ne doit pas gonfler la distraction suivante une fois abandonnée (retour de
    Gaston, 2026-12-15 : alerte inexpliquée après <10 s sur une nouvelle fenêtre)."""
    detector = DistractionDetector()
    gmail = _window("chrome.exe", "Sign up or sign in - Google Chrome")
    rabbits = _window("chrome.exe", "FUNNIEST Rabbits - YouTube")
    now = _T0
    detector.observe(gmail, ActivityCategory.UNKNOWN, now)
    now += timedelta(seconds=15)
    detector.observe(gmail, ActivityCategory.UNKNOWN, now)
    # Jamais de `mark_current_app_confirmed_distracting()` ici : la
    # classification n'a jamais abouti pour `gmail`, exactement comme un
    # échec/timeout Groq ou un seuil jamais atteint.

    now += timedelta(seconds=5)
    detector.observe(rabbits, ActivityCategory.UNKNOWN, now)

    assert detector.session.total_distracted_s() == 5


def test_switching_away_from_a_confirmed_distracting_window_keeps_its_time() -> None:
    """Symétrique : une fois confirmée distraction, le zapping reste résistant,
    comme pour une distraction niveau 1 (mot-clé)."""
    detector = DistractionDetector()
    rabbits = _window("chrome.exe", "FUNNIEST Rabbits - YouTube")
    jazz = _window("chrome.exe", "Quiet jazz for deep concentration - YouTube")
    now = _T0
    detector.observe(rabbits, ActivityCategory.UNKNOWN, now)
    now += timedelta(seconds=15)
    detector.observe(rabbits, ActivityCategory.UNKNOWN, now)
    detector.mark_current_app_confirmed_distracting()

    now += timedelta(seconds=5)
    detector.observe(jazz, ActivityCategory.UNKNOWN, now)

    assert detector.session.total_distracted_s() == 20


# ─── site_scope_label (scope "site" pour l'option "Ignorer" de la popup) ───


def test_site_scope_label_recognizes_youtube() -> None:
    window = _window("chrome.exe", "Funny cats compilation - YouTube")
    assert site_scope_label(window) == "YouTube"


def test_site_scope_label_recognizes_twitch_and_vimeo() -> None:
    assert site_scope_label(_window("chrome.exe", "Streamer live - Twitch")) == "Twitch"
    assert site_scope_label(_window("chrome.exe", "Short film - Vimeo")) == "Vimeo"


def test_site_scope_label_is_none_for_a_fixed_keyword_app() -> None:
    """Instagram a déjà un libellé niveau 1 stable — pas besoin d'un second scope."""
    window = _window("chrome.exe", "Instagram.com")
    assert site_scope_label(window) is None


def test_site_scope_label_is_none_for_an_unrecognized_window() -> None:
    window = _window("lejeu.exe", "Un jeu quelconque")
    assert site_scope_label(window) is None


# ─── is_ignorable_window (vues utilitaires sans contenu, ex. PiP Chrome) ───


def test_is_ignorable_window_recognizes_chrome_picture_in_picture() -> None:
    """Retour de Gaston (2026-12-15) : bascule entre 2 onglets YouTube ->
    la popup flottante "Picture-in-picture" de Chrome devient la fenêtre au
    premier plan, masquant l'onglet réellement regardé."""
    window = _window("chrome.exe", "Picture-in-picture")
    assert is_ignorable_window(window) is True


def test_is_ignorable_window_is_case_insensitive() -> None:
    window = _window("chrome.exe", "PICTURE-IN-PICTURE")
    assert is_ignorable_window(window) is True


def test_is_ignorable_window_is_false_for_a_real_video_title() -> None:
    window = _window("chrome.exe", "FUNNIEST Rabbits - YouTube")
    assert is_ignorable_window(window) is False


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("Murder (2014) - Movix - Google Chrome", "Movix"),
        ("Netflix - Google Chrome", "Netflix"),
        ("TikTok - Make Your Day - Google Chrome", "TikTok"),
        ("(3) Home / X - Google Chrome", "X"),
        ("One Piece VOSTFR - Google Chrome", "Streaming"),
    ],
)
def test_sites_are_recognised_from_a_real_tab_title(title: str, label: str) -> None:
    window = ActiveWindow(process_name="chrome.exe", title=title)

    assert categorize(window) is ActivityCategory.DISTRACTING
    assert activity_label(window) == label


def test_a_work_file_named_after_a_site_is_not_a_distraction() -> None:
    window = ActiveWindow(process_name="EXCEL.EXE", title="Netflix valorisation.xlsx - Excel")

    assert categorize(window) is ActivityCategory.PRODUCTIVE
    assert activity_label(window) == "Excel"


def test_a_confirmed_distraction_says_nothing_about_a_page_with_the_same_start() -> None:
    """Deux titres qui ne diffèrent qu'après la coupure du libellé restent deux pages."""
    same_start = "Compte rendu complet de la conférence annuelle des passionnés"
    judged = ActiveWindow("chrome.exe", f"{same_start}, série saison 2 - Google Chrome")
    not_judged = ActiveWindow("chrome.exe", f"{same_start}, Black-Scholes - Google Chrome")
    assert activity_label(judged) == activity_label(not_judged)
    detector = DistractionDetector()
    start = datetime(2026, 10, 15, 10, 0)
    detector.observe(judged, ActivityCategory.UNKNOWN, start)
    detector.mark_current_app_confirmed_distracting()
    assert detector.is_distracted_now

    detector.observe(not_judged, ActivityCategory.UNKNOWN, start + timedelta(seconds=2))

    assert not detector.is_distracted_now
