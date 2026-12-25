"""Tests de l'accès à l'IA : clé personnelle ou relais. Aucun appel réel, clés inventées."""

from __future__ import annotations

from pathlib import Path

import groq
import httpx
import pytest

from shared import ai_client
from shared.ai_client import connect_to_ai

_KEY = "gsk_" + "p" * 40
_RELAY = "https://relay.example/access-code"


@pytest.fixture
def relay_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fichier qui donne l'adresse du relais, encore absent. Aucune clé dans le trousseau."""
    file = tmp_path / "address.txt"
    monkeypatch.setattr(ai_client, "_RELAY_FILE", file)
    monkeypatch.setattr(ai_client, "get_api_key", lambda _name: None)
    # Un réglage du PC ne doit pas détourner les textes vers une autre adresse.
    monkeypatch.setenv("GROQ_BASE_URL", "https://elsewhere.example")
    return file


@pytest.mark.parametrize("has_relay", [True, False])
def test_a_personal_key_goes_straight_to_groq(
    monkeypatch: pytest.MonkeyPatch, relay_file: Path, has_relay: bool
) -> None:
    monkeypatch.setattr(ai_client, "get_api_key", lambda _name: _KEY)
    if has_relay:
        relay_file.write_text(_RELAY, encoding="ascii")
    client = connect_to_ai(12)
    assert client is not None
    assert (client.api_key, client.base_url.host) == (_KEY, "api.groq.com")
    assert (client.timeout, client.max_retries) == (12, 0)


def test_without_a_key_everything_goes_through_the_relay(relay_file: Path) -> None:
    relay_file.write_text(f"{_RELAY}\r\n", encoding="ascii")
    client = connect_to_ai(12)
    assert client is not None
    assert client.base_url == f"{_RELAY}/"
    assert not client.api_key.startswith("gsk_")
    assert client.max_retries == 0


def test_the_access_code_is_part_of_every_request(
    relay_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    relay_file.write_text(_RELAY, encoding="ascii")
    asked: list[str] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(404)

    real_client = groq.Groq
    http_client = httpx.Client(transport=httpx.MockTransport(refuse))
    monkeypatch.setattr(
        groq, "Groq", lambda **options: real_client(**options, http_client=http_client)
    )
    client = connect_to_ai(12)
    assert client is not None
    with pytest.raises(groq.NotFoundError):
        client.chat.completions.create(model="m", messages=[])
    assert asked == [f"{_RELAY}/openai/v1/chat/completions"]


def test_no_key_and_no_relay_means_no_ai(relay_file: Path) -> None:
    assert not relay_file.exists()
    assert connect_to_ai(12) is None


@pytest.mark.parametrize("address", ["", "http://relay.example", "relay.example", "https://é"])
def test_an_address_that_is_not_safe_is_ignored(relay_file: Path, address: str) -> None:
    relay_file.write_text(address, encoding="utf-8")
    assert connect_to_ai(12) is None


def test_the_address_of_the_relay_never_goes_to_git() -> None:
    root = Path(ai_client.__file__).parent.parent
    ignored = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "relay/address.txt" in ignored
    assert ai_client.__file__ and ".workers.dev" not in Path(ai_client.__file__).read_text("utf-8")
