"""Tests de `.github/scripts/review_pr.py` (réseau toujours simulé, jamais de vrai appel).

Écrits après un vrai bug trouvé en dry-run (2026-12-16, voir `.claude/
registry.md`) : une réponse Gemini tronquée (`finish_reason=MAX_TOKENS`)
avait été postée coupée en plein milieu sur une vraie PR, repéré seulement
après un aller-retour complet (push, Actions, lecture du commentaire posté).
Ces tests existent pour détecter ce genre de régression localement, en
secondes, sans ouvrir de PR à chaque fois.
"""

from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".github" / "scripts"))

import review_pr  # noqa: E402


class _FakeResponse:
    """Remplace l'objet retourné par `urllib.request.urlopen` (context manager)."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body

    def close(self) -> None:
        """`HTTPError.__init__` garde `fp` et appelle `close()` dessus à sa destruction."""


def _gemini_payload(text: str, finish_reason: str = "STOP") -> bytes:
    return json.dumps(
        {
            "candidates": [
                {
                    "content": {"parts": [{"text": text}]},
                    "finishReason": finish_reason,
                }
            ],
            "usageMetadata": {"totalTokenCount": 42},
        }
    ).encode("utf-8")


class TestCallGemini:
    def test_returns_the_text_on_a_normal_completion(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            review_pr.urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(_gemini_payload("Rien de notable.")),
        )
        assert review_pr._call_gemini("prompt", "key") == "Rien de notable."

    def test_returns_none_instead_of_a_truncated_review(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Régression directe du bug du 2026-12-16 : jamais poster une revue coupée."""
        monkeypatch.setattr(
            review_pr.urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(
                _gemini_payload("**Fichier :", finish_reason="MAX_TOKENS")
            ),
        )
        assert review_pr._call_gemini("prompt", "key") is None

    def test_returns_none_on_an_http_error_without_raising(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def raise_http_error(request: object, timeout: int) -> None:
            raise urllib.error.HTTPError(
                "https://example.invalid",
                400,
                "Bad Request",
                {},
                _FakeResponse(b"{}"),  # type: ignore[arg-type]
            )

        monkeypatch.setattr(review_pr.urllib.request, "urlopen", raise_http_error)
        assert review_pr._call_gemini("prompt", "key") is None

    def test_returns_none_on_a_network_error_without_raising(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def raise_url_error(request: object, timeout: int) -> None:
            raise urllib.error.URLError("quota dépassé")

        monkeypatch.setattr(review_pr.urllib.request, "urlopen", raise_url_error)
        assert review_pr._call_gemini("prompt", "key") is None

    def test_returns_none_on_an_unexpected_response_shape(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            review_pr.urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(json.dumps({"surprise": True}).encode("utf-8")),
        )
        assert review_pr._call_gemini("prompt", "key") is None

    def test_never_sends_the_api_key_in_the_request_body(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_urlopen(request: Any, timeout: int) -> _FakeResponse:
            captured["headers"] = dict(request.header_items())
            captured["body"] = request.data
            return _FakeResponse(_gemini_payload("ok"))

        monkeypatch.setattr(review_pr.urllib.request, "urlopen", fake_urlopen)
        review_pr._call_gemini("prompt", "le-secret")

        assert b"le-secret" not in captured["body"]
        assert any(v == "le-secret" for v in captured["headers"].values())


class TestPrDiff:
    def test_returns_the_diff_unmodified_when_short(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            review_pr.subprocess,
            "run",
            lambda *a, **k: review_pr.subprocess.CompletedProcess(
                args=a, returncode=0, stdout="diff --git a b\n"
            ),
        )
        assert review_pr._pr_diff("base", "head") == "diff --git a b\n"

    def test_truncates_a_diff_over_the_size_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        huge_diff = "x" * (review_pr.MAX_DIFF_CHARS + 500)
        monkeypatch.setattr(
            review_pr.subprocess,
            "run",
            lambda *a, **k: review_pr.subprocess.CompletedProcess(
                args=a, returncode=0, stdout=huge_diff
            ),
        )
        result = review_pr._pr_diff("base", "head")
        assert len(result) < len(huge_diff)
        assert "tronqué" in result


class TestBuildPrompt:
    def test_includes_both_the_rules_and_the_diff(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        rules_file = tmp_path / "rules.md"
        rules_file.write_text("## Règle X\n", encoding="utf-8")
        monkeypatch.setattr(review_pr, "RULES_PATH", rules_file)

        prompt = review_pr._build_prompt("+ligne ajoutée")

        assert "Règle X" in prompt
        assert "+ligne ajoutée" in prompt


class TestPostComment:
    def test_sends_the_body_and_bearer_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict[str, Any] = {}

        def fake_urlopen(request: Any, timeout: int) -> _FakeResponse:
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return _FakeResponse(b"{}")

        monkeypatch.setattr(review_pr.urllib.request, "urlopen", fake_urlopen)
        review_pr._post_comment("gaston/iris_agent", 7, "**bonjour**", "le-jeton")

        assert captured["url"] == "https://api.github.com/repos/gaston/iris_agent/issues/7/comments"
        assert captured["body"] == {"body": "**bonjour**"}
        assert captured["headers"]["Authorization"] == "Bearer le-jeton"


class TestEventPayload:
    def test_reads_the_github_event_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        event_file = tmp_path / "event.json"
        event_file.write_text(json.dumps({"pull_request": {"number": 3}}), encoding="utf-8")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))

        assert review_pr._event_payload() == {"pull_request": {"number": 3}}


class TestMain:
    def _set_common_env(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        event_file = tmp_path / "event.json"
        event_file.write_text(
            json.dumps(
                {"pull_request": {"number": 9, "base": {"sha": "base"}, "head": {"sha": "head"}}}
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
        monkeypatch.setenv("GEMINI_API_KEY", "key")
        monkeypatch.setenv("GITHUB_TOKEN", "token")
        monkeypatch.setenv("GITHUB_REPOSITORY", "gaston/iris_agent")

    def test_exits_with_an_error_when_gemini_api_key_is_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.setenv("GITHUB_TOKEN", "token")
        monkeypatch.setenv("GITHUB_REPOSITORY", "gaston/iris_agent")

        with pytest.raises(SystemExit) as exc_info:
            review_pr.main()
        assert exc_info.value.code == 1

    def test_posts_nothing_when_the_diff_is_empty(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._set_common_env(monkeypatch, tmp_path)
        monkeypatch.setattr(review_pr, "_pr_diff", lambda base, head: "   \n")
        posted = []
        monkeypatch.setattr(
            review_pr,
            "_post_comment",
            lambda *a, **k: posted.append(a),  # noqa: ARG005
        )

        review_pr.main()

        assert posted == []

    def test_posts_the_review_end_to_end_on_a_real_diff(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._set_common_env(monkeypatch, tmp_path)
        monkeypatch.setattr(review_pr, "_pr_diff", lambda base, head: "+print('x')")
        monkeypatch.setattr(review_pr, "_call_gemini", lambda prompt, api_key: "Utilise logging.")
        posted = []
        monkeypatch.setattr(
            review_pr,
            "_post_comment",
            lambda repo, pr_number, body, token: posted.append((repo, pr_number, body, token)),
        )

        review_pr.main()

        assert len(posted) == 1
        repo, pr_number, body, token = posted[0]
        assert (repo, pr_number, token) == ("gaston/iris_agent", 9, "token")
        assert "Utilise logging." in body
