"""Tests de l'appel à l'IA. Aucun appel réel : le client Groq reçoit un faux réseau."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable
from typing import Any

import groq
import httpx
import pytest

from shared import ai_client
from shared.ai_models import GROQ_VISION_MODEL
from shared.ask_ai import AiError, AiProblem, ask_ai, json_object

_PRIVATE_TEXT = "mon texte privé"
_KEY = "gsk_fausse"
_SCHEMA = json_object(answer={"type": "string"})

Handler = Callable[[httpx.Request], httpx.Response]


def _answer(content: str | None) -> Handler:
    def handle(_request: httpx.Request) -> httpx.Response:
        message = {"role": "assistant", "content": content}
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        body = {"id": "1", "object": "chat.completion", "created": 1, "model": "m"}
        return httpx.Response(200, json={**body, "choices": [choice]})

    return handle


def _error(status: int) -> Handler:
    # Groq recopie parfois la demande dans son message d'erreur.
    return lambda _request: httpx.Response(status, json={"error": {"message": _PRIVATE_TEXT}})


def _offline(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(_PRIVATE_TEXT, request=request)


def _use(
    monkeypatch: pytest.MonkeyPatch, handler: Handler, key: str | None = _KEY
) -> list[httpx.Request]:
    """Branche le vrai client Groq sur `handler`, et rend les requêtes reçues."""
    received: list[httpx.Request] = []
    real_client = groq.Groq

    def handle(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return handler(request)

    def make_client(**options: Any) -> groq.Groq:
        transport = httpx.MockTransport(handle)
        return real_client(**options, http_client=httpx.Client(transport=transport))

    monkeypatch.setattr(groq, "Groq", make_client)
    monkeypatch.setattr(ai_client, "get_api_key", lambda _name: key)
    return received


def test_the_text_travels_as_data_next_to_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    received = _use(monkeypatch, _answer('{"answer": "oui"}'))
    assert ask_ai("Consignes.", _PRIVATE_TEXT, _SCHEMA, max_tokens=50) == {"answer": "oui"}
    sent = json.loads(received[0].content)
    assert [message["content"] for message in sent["messages"]] == ["Consignes.", _PRIVATE_TEXT]
    assert sent["max_completion_tokens"] == 50
    assert sent["response_format"]["json_schema"]["schema"]["required"] == ["answer"]


def test_pictures_go_to_the_model_that_can_see(monkeypatch: pytest.MonkeyPatch) -> None:
    received = _use(monkeypatch, _answer('{"answer": "oui"}'))
    ask_ai("Consignes.", "Page 1", _SCHEMA, max_tokens=50, pictures=[b"une image", b"deux"])
    sent = json.loads(received[0].content)
    assert sent["model"] == GROQ_VISION_MODEL
    text, *pictures = sent["messages"][1]["content"]
    assert text == {"type": "text", "text": "Page 1"}
    addresses = [picture["image_url"]["url"] for picture in pictures]
    assert [base64.b64decode(address.partition(",")[2]) for address in addresses] == [
        b"une image",
        b"deux",
    ]
    assert all(address.startswith("data:image/jpeg;base64,") for address in addresses)


@pytest.mark.parametrize(
    ("handler", "problem"),
    [
        (_error(429), AiProblem.LIMIT_REACHED),
        (_error(401), AiProblem.NO_KEY),
        (_error(403), AiProblem.NO_KEY),
        (_error(400), AiProblem.FAILED),
        (_error(500), AiProblem.FAILED),
        (_offline, AiProblem.OFFLINE),
        (_answer(None), AiProblem.FAILED),
        (_answer('{"answer": '), AiProblem.FAILED),
        (_answer("[1]"), AiProblem.FAILED),
    ],
)
def test_a_failure_is_named_without_retry_and_without_the_text(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    handler: Handler,
    problem: AiProblem,
) -> None:
    caplog.set_level(logging.WARNING)
    received = _use(monkeypatch, handler)
    with pytest.raises(AiError) as caught:
        ask_ai("Consignes.", _PRIVATE_TEXT, _SCHEMA, max_tokens=50)
    assert caught.value.problem is problem
    assert len(received) == 1
    assert caught.value.__cause__ is None
    for trace in (caplog.text, str(caught.value)):
        assert _PRIVATE_TEXT not in trace
        assert _KEY not in trace


@pytest.mark.parametrize(
    ("headers", "expected"),
    [({"retry-after": "12.5"}, 12.5), ({}, None), ({"retry-after": "demain"}, None)],
)
def test_a_limit_says_how_long_to_wait(
    monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], expected: float | None
) -> None:
    _use(monkeypatch, lambda _request: httpx.Response(429, headers=headers, json={"error": {}}))
    with pytest.raises(AiError) as failure:
        ask_ai("consignes", _PRIVATE_TEXT, _SCHEMA, max_tokens=10)
    assert failure.value.problem is AiProblem.LIMIT_REACHED
    assert failure.value.retry_after_s == expected


def test_nothing_is_sent_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    received = _use(monkeypatch, _answer("{}"), key=None)
    with pytest.raises(AiError) as caught:
        ask_ai("Consignes.", _PRIVATE_TEXT, _SCHEMA, max_tokens=50)
    assert caught.value.problem is AiProblem.NO_KEY
    assert received == []
