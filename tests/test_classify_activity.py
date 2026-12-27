"""Tests de la classification IA niveau 2 (`ClassifyActivity` + adapter Groq)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import groq
import httpx
import pytest

from modules.focus_guard.adapters.groq_activity_classifier import (
    GroqActivityClassifier,
    _parse_verdict,
)
from modules.focus_guard.use_cases.classify_activity import ClassifyActivity
from shared.ask_ai import AiError, AiProblem
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager


class _FixedClassifier:
    """Classifieur factice : retourne toujours la même réponse (ou `None`)."""

    def __init__(self, verdict: bool | None) -> None:
        self._verdict = verdict

    def is_distracting(self, context: str) -> bool | None:
        return self._verdict


def _consent_manager(tmp_path: Path, *, granted: bool) -> ConsentManager:
    manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=granted)
    return manager


# ─── ClassifyActivity ───────────────────────────────────────────────────────


def test_confirm_returns_default_when_no_classifier_configured(tmp_path: Path) -> None:
    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=True), classifier=None)
    assert use_case.confirm("contexte", default_if_unavailable=True) is True
    assert use_case.confirm("contexte", default_if_unavailable=False) is False


def test_confirm_returns_default_when_consent_not_granted(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=False), classifier=_FixedClassifier(True)
    )
    assert use_case.confirm("contexte", default_if_unavailable=False) is False


def test_confirm_never_calls_classifier_without_consent(tmp_path: Path) -> None:
    class _ExplodingClassifier:
        def is_distracting(self, context: str) -> bool | None:
            raise AssertionError("ne doit jamais être appelé sans consentement")

    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=False), _ExplodingClassifier())
    use_case.confirm("contexte", default_if_unavailable=True)


def test_confirm_uses_classifier_verdict_when_consented(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=True), classifier=_FixedClassifier(True)
    )
    assert use_case.confirm("contexte", default_if_unavailable=False) is True


def test_confirm_falls_back_to_default_when_classifier_unavailable(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=True), classifier=_FixedClassifier(None)
    )
    assert use_case.confirm("contexte", default_if_unavailable=False) is False
    assert use_case.confirm("contexte", default_if_unavailable=True) is True


@pytest.mark.parametrize("problem", [AiProblem.LIMIT_REACHED, AiProblem.OFFLINE])
def test_confirm_falls_back_to_default_when_the_ai_was_not_reached(
    tmp_path: Path, problem: AiProblem
) -> None:
    class _Unreachable:
        def is_distracting(self, context: str) -> bool | None:
            raise AiError(problem)

    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=True), _Unreachable())
    assert use_case.confirm("contexte", default_if_unavailable=False) is False
    assert use_case.confirm("contexte", default_if_unavailable=True) is True


def test_confirm_verdict_returns_none_when_no_classifier_configured(tmp_path: Path) -> None:
    """Contrairement à `confirm()`, pas de repli masqué : `None` reste `None`."""
    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=True), classifier=None)
    assert use_case.confirm_verdict("contexte") is None


def test_confirm_verdict_returns_none_when_consent_not_granted(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=False), classifier=_FixedClassifier(True)
    )
    assert use_case.confirm_verdict("contexte") is None


def test_confirm_verdict_returns_none_when_classifier_unavailable(tmp_path: Path) -> None:
    """Erreur/timeout IA (`is_distracting` renvoie `None`) : `None` remonte tel quel, sans repli."""
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=True), classifier=_FixedClassifier(None)
    )
    assert use_case.confirm_verdict("contexte") is None


def test_confirm_verdict_returns_real_positive_verdict(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=True), classifier=_FixedClassifier(True)
    )
    assert use_case.confirm_verdict("contexte") is True


def test_confirm_verdict_returns_real_negative_verdict(tmp_path: Path) -> None:
    use_case = ClassifyActivity(
        _consent_manager(tmp_path, granted=True), classifier=_FixedClassifier(False)
    )
    assert use_case.confirm_verdict("contexte") is False


def test_is_consent_granted_reflects_consent_manager(tmp_path: Path) -> None:
    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=True), classifier=None)
    assert use_case.is_consent_granted() is True


def test_set_consent_updates_consent_manager(tmp_path: Path) -> None:
    use_case = ClassifyActivity(_consent_manager(tmp_path, granted=True), classifier=None)
    use_case.set_consent(granted=False)
    assert use_case.is_consent_granted() is False


# ─── _parse_verdict (adapter Groq, parsing strict) ─────────────────────────


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("OUI", True),
        ("oui", True),
        ("OUI.", True),
        ("NON", False),
        ("non.", False),
        ("Je ne sais pas", None),
        ("", None),
        (None, None),
        # Enrobage (markdown, préambule) que la version stricte (préfixe exact)
        # ratait — constaté en usage réel (Gaston, 2026-12-13) : une réponse
        # Groq légèrement enrobée armait le cooldown d'alerte sans jamais
        # afficher de popup.
        ("**OUI**", True),
        ("Réponse : NON", False),
        ("Je pense que oui, c'est une distraction.", True),
    ],
)
def test_parse_verdict(content: str | None, expected: bool | None) -> None:
    assert _parse_verdict(content) is expected


# ─── GroqActivityClassifier (réseau mocké, jamais de vrai appel API) ───────


def test_is_distracting_returns_none_on_network_error() -> None:
    classifier = GroqActivityClassifier(groq.Groq(api_key="sk-fake"))

    def _raise(*args: object, **kwargs: object) -> None:
        raise ConnectionError("simulated network failure")

    classifier._client.chat.completions.create = _raise  # type: ignore[method-assign]
    assert classifier.is_distracting("contexte") is None


_CONTEXT = "Titre de fenêtre complet : Page confidentielle."


def _classifier(answer: Callable[[httpx.Request], httpx.Response]) -> GroqActivityClassifier:
    """Le vrai client Groq, sans réseau."""
    transport = httpx.MockTransport(answer)
    return GroqActivityClassifier(
        groq.Groq(api_key="essai", max_retries=0, http_client=httpx.Client(transport=transport))
    )


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"retry-after": "30000"}, 30000),
        ({"retry-after": "60"}, 60),
        ({}, None),
        ({"retry-after": "demain"}, None),
        ({"retry-after": "nan"}, None),
        ({"retry-after": "-5"}, None),
        ({"retry-after": "1e300"}, None),
    ],
)
def test_the_limit_of_the_ai_is_told_with_the_wait_it_asks(
    headers: dict[str, str], expected: float | None
) -> None:
    classifier = _classifier(
        lambda _: httpx.Response(429, headers=headers, json={"error": {"message": _CONTEXT}})
    )
    with pytest.raises(AiError) as raised:
        classifier.is_distracting(_CONTEXT)
    assert raised.value.problem is AiProblem.LIMIT_REACHED
    assert raised.value.retry_after_s == expected


def test_a_request_that_never_left_is_told_apart_from_one_without_answer() -> None:
    def _offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sans réseau", request=request)

    def _too_slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=request)

    with pytest.raises(AiError) as raised:
        _classifier(_offline).is_distracting(_CONTEXT)
    assert raised.value.problem is AiProblem.OFFLINE
    # L'IA a pu travailler : la demande compte.
    assert _classifier(_too_slow).is_distracting(_CONTEXT) is None


@pytest.mark.parametrize("status", [400, 401, 429, 500])
def test_an_error_of_the_ai_never_puts_the_title_in_the_log(
    caplog: pytest.LogCaptureFixture, status: int
) -> None:
    """Le message d'erreur de Groq peut réciter le texte envoyé."""
    caplog.set_level(logging.INFO)
    classifier = _classifier(
        lambda _: httpx.Response(status, json={"error": {"message": f"refusé : {_CONTEXT}"}})
    )
    try:
        assert classifier.is_distracting(_CONTEXT) is None
    except AiError as error:
        assert status == 429
        assert "confidentielle" not in str(error)
    assert "Error" in caplog.text
    assert "confidentielle" not in caplog.text


def test_an_answer_without_choices_is_not_a_verdict() -> None:
    classifier = _classifier(lambda _: httpx.Response(200, json={"choices": []}))
    assert classifier.is_distracting(_CONTEXT) is None
