"""Tests de `shared/security/keyring_manager.py` (trousseau simulé, jamais le vrai trousseau OS)."""

from __future__ import annotations

import keyring.errors
import pytest

from shared.security import keyring_manager

_SERVICE = "groq"


@pytest.fixture(autouse=True)
def _in_memory_keyring() -> None:
    """Remplace le backend keyring par un backend mémoire isolé pour chaque test."""
    keyring.set_keyring(keyring.backends.fail.Keyring())
    store: dict[tuple[str, str], str] = {}

    def fake_get(service: str, username: str) -> str | None:
        return store.get((service, username))

    def fake_set(service: str, username: str, password: str) -> None:
        store[(service, username)] = password

    def fake_delete(service: str, username: str) -> None:
        if (service, username) not in store:
            raise keyring.errors.PasswordDeleteError
        del store[(service, username)]

    keyring.get_password = fake_get  # type: ignore[assignment]
    keyring.set_password = fake_set  # type: ignore[assignment]
    keyring.delete_password = fake_delete  # type: ignore[assignment]


def test_get_api_key_returns_none_when_absent() -> None:
    assert keyring_manager.get_api_key(_SERVICE) is None


def test_set_then_get_api_key_round_trips() -> None:
    assert keyring_manager.set_api_key(_SERVICE, "sk-test-123") is True
    assert keyring_manager.get_api_key(_SERVICE) == "sk-test-123"


def test_delete_api_key_removes_value() -> None:
    keyring_manager.set_api_key(_SERVICE, "sk-test-123")
    assert keyring_manager.delete_api_key(_SERVICE) is True
    assert keyring_manager.get_api_key(_SERVICE) is None


def test_delete_api_key_absent_key_is_not_an_error() -> None:
    assert keyring_manager.delete_api_key(_SERVICE) is True


def test_get_api_key_never_logs_the_value(caplog: pytest.LogCaptureFixture) -> None:
    keyring_manager.set_api_key(_SERVICE, "sk-super-secret")
    with caplog.at_level("DEBUG"):
        keyring_manager.get_api_key(_SERVICE)
    assert "sk-super-secret" not in caplog.text


@pytest.mark.parametrize(
    "error", [OSError(1312, "CredRead"), UnicodeDecodeError("utf-8", b"", 0, 1, "")]
)
def test_a_broken_keyring_never_stops_iris(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    """Sous Windows, `keyring` laisse passer les erreurs du système, qui ne sont pas les siennes."""

    def fail(*_: str) -> None:
        raise error

    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring, name, fail)
    assert keyring_manager.get_api_key(_SERVICE) is None
    assert keyring_manager.set_api_key(_SERVICE, "sk-super-secret") is False
    assert keyring_manager.delete_api_key(_SERVICE) is False
    assert keyring_manager.get_long_secret(_SERVICE) is None
    assert keyring_manager.set_long_secret(_SERVICE, "sk-super-secret") is False
    # Il s'y lit encore : il n'est pas effacé.
    monkeypatch.setattr(keyring, "get_password", lambda *_: "sk-super-secret")
    assert keyring_manager.delete_long_secret(_SERVICE) is False
    assert "sk-super-secret" not in caplog.text
