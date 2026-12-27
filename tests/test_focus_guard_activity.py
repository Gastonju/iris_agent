"""Tests du bilan d'activité Focus Guard (entités, cas d'usage, adapter SQLite)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from modules.focus_guard.adapters.sqlite_activity_repository import SqliteActivityRepository
from modules.focus_guard.constants import EVENT_LOG_DISPLAY_LIMIT
from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import DailySummary
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry
from modules.focus_guard.use_cases.activity_repository import ActivityRow
from modules.focus_guard.use_cases.compute_daily_summary import ComputeDailySummary
from modules.focus_guard.use_cases.compute_monthly_summary import ComputeMonthlySummary
from modules.focus_guard.use_cases.compute_weekly_summary import ComputeWeeklySummary
from modules.focus_guard.use_cases.track_activity_time import TrackActivityTime

_DAY = date(2026, 10, 15)


class FakeActivityRepository:
    """Implémentation en mémoire du port `ActivityRepository`, pour les tests."""

    def __init__(self) -> None:
        self.rows_by_day: dict[date, list[ActivityRow]] = defaultdict(list)
        self.alert_counts: dict[date, int] = defaultdict(int)
        self.events_by_day: dict[date, list[EventLogEntry]] = defaultdict(list)

    def add_activity_seconds(
        self, day: date, hour: int, category: ActivityCategory, label: str, seconds: int
    ) -> None:
        self.rows_by_day[day].append(
            ActivityRow(hour=hour, category=category, label=label, seconds=seconds)
        )

    def add_alert(self, day: date) -> None:
        self.alert_counts[day] += 1

    def get_day_rows(self, day: date) -> list[ActivityRow]:
        return list(self.rows_by_day.get(day, []))

    def get_alert_count(self, day: date) -> int:
        return self.alert_counts.get(day, 0)

    def get_range_rows(self, start_day: date, end_day: date) -> dict[date, list[ActivityRow]]:
        return {day: rows for day, rows in self.rows_by_day.items() if start_day <= day <= end_day}

    def get_alert_counts_range(self, start_day: date, end_day: date) -> dict[date, int]:
        return {
            day: count for day, count in self.alert_counts.items() if start_day <= day <= end_day
        }

    def add_event(self, moment: datetime, kind: EventKind, label: str) -> None:
        self.events_by_day[moment.date()].insert(
            0, EventLogEntry(moment=moment, kind=kind, label=label)
        )

    def get_day_events(self, day: date) -> list[EventLogEntry]:
        return list(self.events_by_day.get(day, []))

    def count_ai_verdicts(self, day: date) -> int:
        alert = EventKind.ALERT_SENT
        return sum(event.kind is not alert for event in self.events_by_day.get(day, []))

    def clear_history(self) -> None:
        self.rows_by_day.clear()
        self.alert_counts.clear()
        self.events_by_day.clear()


# ─── DailySummary (entité) ──────────────────────────────────────────────────


def test_daily_summary_concentration_pct_zero_when_nothing_tracked() -> None:
    summary = DailySummary(
        day=_DAY,
        productive_seconds=0,
        distracting_seconds=0,
        alert_count=0,
        hourly_buckets=(),
        top_productive_apps=(),
        top_distracting_apps=(),
    )
    assert summary.concentration_pct == 0


def test_daily_summary_concentration_pct_computed() -> None:
    summary = DailySummary(
        day=_DAY,
        productive_seconds=75,
        distracting_seconds=25,
        alert_count=0,
        hourly_buckets=(),
        top_productive_apps=(),
        top_distracting_apps=(),
    )
    assert summary.concentration_pct == 75


# ─── TrackActivityTime ──────────────────────────────────────────────────────


def test_track_activity_time_records_productive_and_distracting() -> None:
    repository = FakeActivityRepository()
    use_case = TrackActivityTime(repository)
    now = datetime(2026, 10, 15, 10, 30)
    use_case.record(ActivityCategory.PRODUCTIVE, "VS Code", 120, now)
    use_case.record(ActivityCategory.DISTRACTING, "Instagram", 60, now)
    assert len(repository.get_day_rows(_DAY)) == 2


def test_track_activity_time_ignores_unknown_category() -> None:
    repository = FakeActivityRepository()
    use_case = TrackActivityTime(repository)
    use_case.record(ActivityCategory.UNKNOWN, "Jeu", 120, datetime(2026, 10, 15, 10, 30))
    assert repository.get_day_rows(_DAY) == []


def test_track_activity_time_ignores_zero_or_negative_seconds() -> None:
    repository = FakeActivityRepository()
    use_case = TrackActivityTime(repository)
    use_case.record(ActivityCategory.PRODUCTIVE, "VS Code", 0, datetime(2026, 10, 15, 10, 30))
    assert repository.get_day_rows(_DAY) == []


def test_track_activity_time_record_alert_increments_counter() -> None:
    repository = FakeActivityRepository()
    use_case = TrackActivityTime(repository)
    now = datetime(2026, 10, 15, 10, 30)
    use_case.record_alert(now)
    use_case.record_alert(now)
    assert repository.get_alert_count(_DAY) == 2


# ─── ComputeDailySummary ────────────────────────────────────────────────────


def test_compute_daily_summary_empty_day_is_all_zero() -> None:
    summary = ComputeDailySummary(FakeActivityRepository()).execute(_DAY)
    assert summary.productive_seconds == 0
    assert summary.distracting_seconds == 0
    assert summary.concentration_pct == 0
    assert summary.top_productive_apps == ()


def test_compute_daily_summary_aggregates_rows() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    tracker.record(ActivityCategory.PRODUCTIVE, "VS Code", 600, datetime(2026, 10, 15, 10, 0))
    tracker.record(ActivityCategory.DISTRACTING, "Instagram", 120, datetime(2026, 10, 15, 11, 0))
    tracker.record_alert(datetime(2026, 10, 15, 11, 1))

    summary = ComputeDailySummary(repository).execute(_DAY)

    assert summary.productive_seconds == 600
    assert summary.distracting_seconds == 120
    assert summary.alert_count == 1
    assert summary.top_productive_apps == (summary.top_productive_apps[0],)
    assert summary.top_productive_apps[0].label == "VS Code"
    assert summary.hourly_buckets[10].productive_seconds == 600
    assert summary.hourly_buckets[11].distracting_seconds == 120


def test_compute_daily_summary_top_apps_ranked_by_time_descending() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    now = datetime(2026, 10, 15, 10, 0)
    tracker.record(ActivityCategory.DISTRACTING, "Instagram", 60, now)
    tracker.record(ActivityCategory.DISTRACTING, "Reddit", 300, now)

    summary = ComputeDailySummary(repository).execute(_DAY)

    assert [app.label for app in summary.top_distracting_apps] == ["Reddit", "Instagram"]


# ─── ComputeWeeklySummary ───────────────────────────────────────────────────


def test_compute_weekly_summary_sums_across_seven_days() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    end_day = _DAY
    for offset in range(7):
        day = end_day - timedelta(days=offset)
        tracker.record(
            ActivityCategory.PRODUCTIVE, "VS Code", 60, datetime.combine(day, datetime.min.time())
        )

    summary = ComputeWeeklySummary(repository).execute(end_day)

    assert summary.productive_seconds == 7 * 60
    assert len(summary.daily_totals) == 7
    assert summary.daily_totals[-1].day == end_day


def test_compute_weekly_summary_excludes_rows_outside_the_window() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    end_day = _DAY
    too_old = datetime.combine(end_day, datetime.min.time()) - timedelta(days=10)
    tracker.record(ActivityCategory.PRODUCTIVE, "VS Code", 600, too_old)

    summary = ComputeWeeklySummary(repository).execute(end_day)

    assert summary.productive_seconds == 0


def test_compute_weekly_summary_empty_window_is_all_zero() -> None:
    summary = ComputeWeeklySummary(FakeActivityRepository()).execute(_DAY)
    assert summary.productive_seconds == 0
    assert summary.concentration_pct == 0
    assert len(summary.daily_totals) == 7


# ─── ComputeMonthlySummary ──────────────────────────────────────────────────


def test_compute_monthly_summary_sums_across_thirty_days() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    end_day = _DAY
    for offset in range(30):
        day = end_day - timedelta(days=offset)
        tracker.record(
            ActivityCategory.PRODUCTIVE, "VS Code", 60, datetime.combine(day, datetime.min.time())
        )

    summary = ComputeMonthlySummary(repository).execute(end_day)

    assert summary.productive_seconds == 30 * 60
    assert len(summary.daily_totals) == 30
    assert summary.daily_totals[-1].day == end_day


def test_compute_monthly_summary_excludes_rows_outside_the_window() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    end_day = _DAY
    too_old = datetime.combine(end_day, datetime.min.time()) - timedelta(days=40)
    tracker.record(ActivityCategory.PRODUCTIVE, "VS Code", 600, too_old)

    summary = ComputeMonthlySummary(repository).execute(end_day)

    assert summary.productive_seconds == 0


def test_compute_monthly_summary_empty_window_is_all_zero() -> None:
    summary = ComputeMonthlySummary(FakeActivityRepository()).execute(_DAY)
    assert summary.productive_seconds == 0
    assert summary.concentration_pct == 0
    assert len(summary.daily_totals) == 30


# ─── TrackActivityTime.record_event / journal d'événements ────────────────


def test_track_activity_time_record_event_stores_it_on_the_right_day() -> None:
    repository = FakeActivityRepository()
    use_case = TrackActivityTime(repository)
    now = datetime(2026, 10, 15, 14, 32)

    use_case.record_event(EventKind.ALERT_SENT, "Instagram", now)

    events = repository.get_day_events(_DAY)
    assert len(events) == 1
    assert events[0] == EventLogEntry(moment=now, kind=EventKind.ALERT_SENT, label="Instagram")


def test_compute_daily_summary_includes_the_day_events() -> None:
    repository = FakeActivityRepository()
    tracker = TrackActivityTime(repository)
    tracker.record_event(EventKind.AI_CONFIRMED_PRODUCTIVE, "VS Code", datetime(2026, 10, 15, 9, 0))
    tracker.record_event(EventKind.ALERT_SENT, "Instagram", datetime(2026, 10, 15, 10, 0))

    summary = ComputeDailySummary(repository).execute(_DAY)

    assert len(summary.events) == 2
    assert summary.events[0].label == "Instagram"  # le plus récent d'abord


# ─── SqliteActivityRepository (bout en bout) ───────────────────────────────


def test_sqlite_repository_round_trips_activity_and_alerts(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    repository.add_activity_seconds(_DAY, 10, ActivityCategory.PRODUCTIVE, "VS Code", 120)
    repository.add_activity_seconds(_DAY, 10, ActivityCategory.PRODUCTIVE, "VS Code", 30)
    repository.add_alert(_DAY)
    repository.add_alert(_DAY)

    rows = repository.get_day_rows(_DAY)
    assert len(rows) == 1
    assert rows[0].seconds == 150
    assert repository.get_alert_count(_DAY) == 2


def test_sqlite_repository_range_queries(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    repository.add_activity_seconds(_DAY, 10, ActivityCategory.PRODUCTIVE, "VS Code", 60)
    earlier = date(2026, 10, 10)
    repository.add_activity_seconds(earlier, 9, ActivityCategory.DISTRACTING, "Instagram", 30)
    repository.add_alert(_DAY)

    rows_by_day = repository.get_range_rows(earlier, _DAY)
    alert_counts = repository.get_alert_counts_range(earlier, _DAY)

    assert set(rows_by_day.keys()) == {earlier, _DAY}
    assert alert_counts == {_DAY: 1}


def test_sqlite_repository_round_trips_events_newest_first(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    first = datetime(2026, 10, 15, 9, 0)
    second = datetime(2026, 10, 15, 14, 32)
    repository.add_event(first, EventKind.AI_CONFIRMED_PRODUCTIVE, "VS Code")
    repository.add_event(second, EventKind.ALERT_SENT, "Instagram")

    events = repository.get_day_events(_DAY)

    assert [event.label for event in events] == ["Instagram", "VS Code"]
    assert events[0].kind is EventKind.ALERT_SENT


def test_sqlite_repository_verdict_cache_is_unset_by_default(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    assert repository.get_cached_verdict("FUNNIEST Rabbits compilation - YouTube") is None


def test_sqlite_repository_verdict_cache_round_trips(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    repository.cache_verdict("FUNNIEST Rabbits compilation - YouTube", True)
    repository.cache_verdict("Quiet jazz for deep concentration - YouTube", False)

    assert repository.get_cached_verdict("FUNNIEST Rabbits compilation - YouTube") is True
    assert repository.get_cached_verdict("Quiet jazz for deep concentration - YouTube") is False


def test_sqlite_repository_verdict_cache_survives_a_new_instance(tmp_path: Path) -> None:
    """Simule un redémarrage de l'app : même fichier, nouvelle instance du dépôt."""
    db_path = tmp_path / "activity.db"
    SqliteActivityRepository(db_path).cache_verdict("Instagram.com - Chrome", True)

    reopened = SqliteActivityRepository(db_path)

    assert reopened.get_cached_verdict("Instagram.com - Chrome") is True


def test_sqlite_repository_cache_verdict_overwrites_a_previous_one(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    repository.cache_verdict("Gmail - Chrome", True)
    repository.cache_verdict("Gmail - Chrome", False)

    assert repository.get_cached_verdict("Gmail - Chrome") is False


def test_sqlite_repository_clear_all_verdicts_empties_the_cache(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    repository.cache_verdict("FUNNIEST Rabbits compilation - YouTube", True)
    repository.cache_verdict("Quiet jazz for deep concentration - YouTube", False)

    repository.clear_all_verdicts()

    assert repository.get_cached_verdict("FUNNIEST Rabbits compilation - YouTube") is None
    assert repository.get_cached_verdict("Quiet jazz for deep concentration - YouTube") is None


def test_sqlite_repository_works_end_to_end_with_real_use_cases(tmp_path: Path) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    tracker = TrackActivityTime(repository)
    tracker.record(ActivityCategory.PRODUCTIVE, "VS Code", 600, datetime(2026, 10, 15, 10, 0))
    tracker.record(ActivityCategory.DISTRACTING, "Instagram", 120, datetime(2026, 10, 15, 11, 0))

    summary = ComputeDailySummary(repository).execute(_DAY)

    assert summary.concentration_pct == 83


def test_the_former_names_of_iris_become_one_app(tmp_path: Path) -> None:
    """Deux lignes « Iris » dans le bilan de Gaston, une par langue (2026-12-27)."""
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    browser_tabs = ("Iris — Wikipédia - Google Chrome", "Iris — fleur — Mozilla Firefox")
    iris = ("Iris — personal agent", "Iris — agent personnel", "Iris — Question 1", "Tutor", "Iris")
    for seconds, label in enumerate((*iris, *browser_tabs), 1):
        repository.add_activity_seconds(_DAY, 9, ActivityCategory.PRODUCTIVE, label, seconds)
    repository.add_event(datetime(2026, 10, 15, 9), EventKind.AI_CONFIRMED_PRODUCTIVE, iris[0])

    day = ComputeDailySummary(repository).execute(_DAY)
    week = ComputeWeeklySummary(repository).execute(_DAY)

    apps = [(app.label, app.seconds) for app in day.top_productive_apps]
    assert apps == [("Iris", 15), (browser_tabs[1], 7), (browser_tabs[0], 6)]
    assert week.top_productive_apps == day.top_productive_apps
    assert [event.label for event in day.events] == ["Iris"]


def test_sqlite_repository_counts_the_ai_verdicts_of_a_day(tmp_path: Path) -> None:
    """Tous, au-delà de la limite d'affichage du journal, et sans les alertes."""
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    morning = datetime(2026, 10, 15, 9, 0)
    for number in range(EVENT_LOG_DISPLAY_LIMIT + 5):
        repository.add_event(morning, EventKind.AI_CONFIRMED_PRODUCTIVE, f"Page {number}")
    repository.add_event(morning, EventKind.AI_CONFIRMED_DISTRACTING, "Jeu")
    repository.add_event(morning, EventKind.ALERT_SENT, "Jeu")
    repository.add_event(morning - timedelta(days=1), EventKind.AI_CONFIRMED_PRODUCTIVE, "Hier")

    assert repository.count_ai_verdicts(_DAY) == EVENT_LOG_DISPLAY_LIMIT + 6
    assert repository.count_ai_verdicts(_DAY + timedelta(days=1)) == 0


def test_sqlite_repository_clear_history_leaves_no_title_in_the_file(tmp_path: Path) -> None:
    path = tmp_path / "activity.db"
    repository = SqliteActivityRepository(path)
    moment = datetime(2026, 10, 15, 10, 0)
    for number in range(50):
        title = f"Page confidentielle {number}"
        repository.add_activity_seconds(_DAY, 10, ActivityCategory.PRODUCTIVE, title, 60)
        repository.add_event(moment, EventKind.AI_CONFIRMED_PRODUCTIVE, title)
        repository.cache_verdict(title, False)
    repository.add_alert(_DAY)
    # Une ligne déjà supprimée laisse aussi sa trace dans le fichier.
    repository.clear_all_verdicts()
    assert b"confidentielle" in path.read_bytes()

    repository.clear_history()

    assert b"confidentielle" not in path.read_bytes()
    assert repository.get_day_rows(_DAY) == []
    assert repository.get_day_events(_DAY) == []
    assert repository.get_alert_count(_DAY) == 0
    # Les tables sont toujours là : le suivi reprend aussitôt.
    repository.add_activity_seconds(_DAY, 10, ActivityCategory.PRODUCTIVE, "VS Code", 60)
    repository.add_event(moment, EventKind.ALERT_SENT, "Jeu")
    repository.add_alert(_DAY)
    repository.cache_verdict("Page", True)
    assert len(SqliteActivityRepository(path).get_day_rows(_DAY)) == 1
