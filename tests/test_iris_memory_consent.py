"""Tests de `shared/iris_memory` (consentements)."""

from __future__ import annotations

from pathlib import Path

from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature, ConsentStatus
from shared.iris_memory.use_cases.manage_consent import ConsentManager

_FEATURE = ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION


def test_is_granted_defaults_to_false_when_never_statued(tmp_path: Path) -> None:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    assert manager.is_granted(_FEATURE) is False


def test_set_consent_true_then_is_granted_true(tmp_path: Path) -> None:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    manager.set_consent(_FEATURE, granted=True)
    assert manager.is_granted(_FEATURE) is True


def test_set_consent_can_be_revoked(tmp_path: Path) -> None:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    manager.set_consent(_FEATURE, granted=True)
    manager.set_consent(_FEATURE, granted=False)
    assert manager.is_granted(_FEATURE) is False


def test_consent_persists_across_repository_instances(tmp_path: Path) -> None:
    db_path = tmp_path / "iris_memory.db"
    ConsentManager(SqliteConsentRepository(db_path)).set_consent(_FEATURE, granted=True)
    reloaded = ConsentManager(SqliteConsentRepository(db_path))
    assert reloaded.is_granted(_FEATURE) is True


def test_status_is_undecided_when_never_statued(tmp_path: Path) -> None:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    assert manager.status(_FEATURE) is ConsentStatus.UNDECIDED


def test_status_is_granted_after_consent(tmp_path: Path) -> None:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    manager.set_consent(_FEATURE, granted=True)
    assert manager.status(_FEATURE) is ConsentStatus.GRANTED


def test_status_is_declined_not_undecided_after_explicit_refusal(tmp_path: Path) -> None:
    """Distingue un refus explicite d'un consentement jamais demandé (ne jamais re-solliciter)."""
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    manager.set_consent(_FEATURE, granted=False)
    assert manager.status(_FEATURE) is ConsentStatus.DECLINED
