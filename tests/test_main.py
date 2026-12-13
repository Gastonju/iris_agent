"""Tests des helpers de présentation de `main.py` (racine de composition)."""

from __future__ import annotations

from main import _app_slots
from modules.focus_guard.entities.activity_summary import AppTime


def test_app_slots_does_not_pad_with_empty_entries_below_three_apps() -> None:
    """Une seule app suivie -> 1 seul emplacement, pas 3 dont 2 vides sans nom."""
    slots = _app_slots((AppTime(label="Instagram", seconds=120),))

    assert slots == (("Instagram", "2 min", 1.0),)


def test_app_slots_returns_empty_tuple_when_no_apps_tracked() -> None:
    assert _app_slots(()) == ()


def test_app_slots_caps_at_three_most_time_consuming_apps() -> None:
    apps = (
        AppTime(label="Instagram", seconds=600),
        AppTime(label="YouTube", seconds=300),
        AppTime(label="Reddit", seconds=150),
        AppTime(label="Netflix", seconds=60),
    )
    slots = _app_slots(apps)

    assert len(slots) == 3
    assert [name for name, _, _ in slots] == ["Instagram", "YouTube", "Reddit"]
