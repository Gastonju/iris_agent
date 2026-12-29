"""Tests de `.github/scripts/review_pr.py` (réseau toujours simulé, jamais de vrai appel).

Écrits après un vrai bug trouvé en dry-run (2026-12-16, voir `.claude/
registry.md`) : une réponse Gemini tronquée (`finish_reason=MAX_TOKENS`)
avait été postée coupée en plein milieu sur une vraie PR, repéré seulement
après un aller-retour complet (push, Actions, lecture du commentaire posté).
Ces tests existent pour détecter ce genre de régression — et toute
régression sur l'orchestrateur petites/grosses modifications ajouté après
coup — localement, en secondes, sans ouvrir de PR à chaque fois.
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / ".github" / "scripts"))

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
            urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(_gemini_payload("Rien de notable.")),
        )
        assert (
            review_pr._call_gemini("prompt", "key", "gemini-3.5-flash-lite") == "Rien de notable."
        )

    def test_returns_none_instead_of_a_truncated_review(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Régression directe du bug du 2026-12-16 : jamais poster une revue coupée."""
        monkeypatch.setattr(
            urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(
                _gemini_payload("**Fichier :", finish_reason="MAX_TOKENS")
            ),
        )
        assert review_pr._call_gemini("prompt", "key", "gemini-3.5-flash-lite") is None

    def test_returns_none_on_an_http_error_without_raising(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def raise_http_error(request: object, timeout: int) -> None:
            raise urllib.error.HTTPError(
                "https://example.invalid",
                400,
                "Bad Request",
                Message(),
                _FakeResponse(b"{}"),  # type: ignore[arg-type]
            )

        monkeypatch.setattr(urllib.request, "urlopen", raise_http_error)
        assert review_pr._call_gemini("prompt", "key", "gemini-3.5-flash-lite") is None

    def test_returns_none_on_a_network_error_without_raising(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def raise_url_error(request: object, timeout: int) -> None:
            raise urllib.error.URLError("quota dépassé")

        monkeypatch.setattr(urllib.request, "urlopen", raise_url_error)
        assert review_pr._call_gemini("prompt", "key", "gemini-3.5-flash-lite") is None

    def test_returns_none_on_an_unexpected_response_shape(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            urllib.request,
            "urlopen",
            lambda request, timeout: _FakeResponse(json.dumps({"surprise": True}).encode("utf-8")),
        )
        assert review_pr._call_gemini("prompt", "key", "gemini-3.5-flash-lite") is None

    def test_never_sends_the_api_key_in_the_request_body(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_urlopen(request: Any, timeout: int) -> _FakeResponse:
            captured["headers"] = dict(request.header_items())
            captured["body"] = request.data
            return _FakeResponse(_gemini_payload("ok"))

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        review_pr._call_gemini("prompt", "le-secret", "gemini-3.5-flash-lite")

        assert b"le-secret" not in captured["body"]
        assert any(v == "le-secret" for v in captured["headers"].values())


class TestCallGeminiCascade:
    def test_returns_the_first_model_that_succeeds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_call(prompt: str, api_key: str, model: str) -> str | None:
            return "ok" if model == "gemini-4-hydrogen" else None

        monkeypatch.setattr(review_pr, "_call_gemini", fake_call)
        result = review_pr._call_gemini_cascade("p", "k", ("gemini-4-hydrogen", "gemini-3.8-flash"))
        assert result == ("ok", "gemini-4-hydrogen")

    def test_falls_back_to_the_next_model_on_failure(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_call(prompt: str, api_key: str, model: str) -> str | None:
            return "ok" if model == "gemini-3.8-flash" else None

        monkeypatch.setattr(review_pr, "_call_gemini", fake_call)
        result = review_pr._call_gemini_cascade("p", "k", ("gemini-4-hydrogen", "gemini-3.8-flash"))
        assert result == ("ok", "gemini-3.8-flash")

    def test_returns_none_when_every_model_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(review_pr, "_call_gemini", lambda prompt, api_key, model: None)
        result = review_pr._call_gemini_cascade("p", "k", ("gemini-4-hydrogen", "gemini-3.8-flash"))
        assert result is None


class TestPrDiff:
    def test_returns_the_diff_unmodified_when_short(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="diff --git a b\n"
            ),
        )
        assert review_pr._pr_diff("base", "head") == "diff --git a b\n"

    def test_truncates_a_diff_over_the_size_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        huge_diff = "x" * (review_pr.MAX_DIFF_CHARS + 500)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess(args=a, returncode=0, stdout=huge_diff),
        )
        result = review_pr._pr_diff("base", "head")
        assert len(result) < len(huge_diff)
        assert "tronqué" in result


class TestDiffStats:
    def test_counts_added_and_deleted_lines_per_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        numstat = "3\t1\tmodules/focus_guard/focus_guard.py\x005\t0\ttests/test_x.py\x00"
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess(args=a, returncode=0, stdout=numstat),
        )
        files, total = review_pr._diff_stats("base", "head")
        assert files == ["modules/focus_guard/focus_guard.py", "tests/test_x.py"]
        assert total == 3 + 1 + 5 + 0

    def test_weighs_a_binary_file_heavily(self, monkeypatch: pytest.MonkeyPatch) -> None:
        numstat = "-\t-\tassets/icon/icon.ico\0"
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **k: subprocess.CompletedProcess(args=a, returncode=0, stdout=numstat),
        )
        files, total = review_pr._diff_stats("base", "head")
        assert files == ["assets/icon/icon.ico"]
        assert total == review_pr.BINARY_FILE_LINE_WEIGHT

    def test_a_file_moved_out_of_a_sensitive_folder_stays_sensitive(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Avec le vrai `git` : c'est lui qui résume un déplacement en `{ancien => nouveau}`."""
        monkeypatch.chdir(tmp_path)

        def git(*arguments: str) -> str:
            author = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")
            done = subprocess.run(
                ["git", *author, *arguments], capture_output=True, text=True, check=True
            )
            return done.stdout.strip()

        git("init", "-q")
        (tmp_path / "relay").mkdir()
        (tmp_path / "relay" / "worker.mjs").write_text("ligne\n" * 20, encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", "avant")
        before = git("rev-parse", "HEAD")
        (tmp_path / "docs").mkdir()
        git("mv", "relay/worker.mjs", "docs/worker.mjs")
        git("commit", "-q", "-m", "après")

        moved = git("rev-parse", "HEAD")
        files, _ = review_pr._diff_stats(before, moved)
        assert sorted(files) == ["docs/worker.mjs", "relay/worker.mjs"]
        assert review_pr._route(files, 2, has_issues=True) == "claude"

        # `git` écrit un nom accentué entre guillemets : il n'était plus reconnu.
        (tmp_path / "relay").mkdir(exist_ok=True)
        (tmp_path / "relay" / "clé.mjs").write_text("ligne\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", "accent")
        files, total = review_pr._diff_stats(moved, git("rev-parse", "HEAD"))
        assert (files, total) == (["relay/clé.mjs"], 1)
        assert review_pr._route(files, total, has_issues=True) == "claude"


class TestRoute:
    def test_none_when_the_review_found_no_issue(self) -> None:
        assert review_pr._route(["main.py"], 5, has_issues=False) == "none"

    def test_gemini_for_a_small_change_with_no_sensitive_path(self) -> None:
        assert (
            review_pr._route(["modules/focus_guard/focus_guard.py"], 10, has_issues=True)
            == "gemini"
        )

    def test_claude_when_the_diff_is_too_large(self) -> None:
        assert (
            review_pr._route(
                ["main.py"], review_pr.SMALL_FIX_MAX_CHANGED_LINES + 1, has_issues=True
            )
            == "claude"
        )

    @pytest.mark.parametrize(
        "path",
        [
            "modules/portfolio/entities/position.py",
            "relay/worker.mjs",
            ".github/scripts/review_pr.py",
            ".github/workflows/ci.yml",
            "shared/iris_memory/use_cases/manage_consent.py",
            "shared/billing/__init__.py",
            "shared/ai_client.py",
            "scripts/export_shared_key.py",
            "modules/planner/adapters/sign_in.py",
            "Shared/Security/keys.py",
            "scripts/market_data/release.py",
            "packaging/iris_agent.spec",
            "modules/tutor/ai_desk.py",
            "modules/autonomous_actions/use_cases/links.py",
            "shared/phone_number.py",
        ],
    )
    def test_claude_for_a_sensitive_path_even_when_small(self, path: str) -> None:
        assert review_pr._route(["main.py", path], 2, has_issues=True) == "claude"

    @pytest.mark.parametrize("path", review_pr.SENSITIVE_PATH_PREFIXES)
    def test_every_sensitive_path_still_exists(self, path: str) -> None:
        """Un chemin renommé ou supprimé sort de la liste sans bruit : ce test le signale."""
        found = _ROOT / path
        is_there = found.is_dir() if path.endswith("/") else found.is_file()
        assert is_there, f"{path} : corriger SENSITIVE_PATH_PREFIXES"
        assert path == path.casefold(), "Une majuscule ne serait jamais reconnue."

    def test_at_the_exact_threshold_still_routes_to_gemini(self) -> None:
        assert (
            review_pr._route(["main.py"], review_pr.SMALL_FIX_MAX_CHANGED_LINES, has_issues=True)
            == "gemini"
        )


class TestParseIssueMarker:
    def test_oui_is_detected_and_stripped(self) -> None:
        has_issues, cleaned = review_pr._parse_issue_marker("Un souci trouvé.\n\nISSUES: OUI")
        assert has_issues is True
        assert "ISSUES" not in cleaned
        assert cleaned == "Un souci trouvé."

    def test_non_is_detected_and_stripped(self) -> None:
        has_issues, cleaned = review_pr._parse_issue_marker("Rien de notable.\nISSUES: NON")
        assert has_issues is False
        assert cleaned == "Rien de notable."

    def test_defaults_to_false_when_the_marker_is_missing(self) -> None:
        """Pas de marqueur : mieux vaut ne rien corriger tout seul qu'agir à tort."""
        has_issues, cleaned = review_pr._parse_issue_marker("Une revue sans le format attendu.")
        assert has_issues is False
        assert cleaned == "Une revue sans le format attendu."

    def test_is_case_insensitive(self) -> None:
        has_issues, _ = review_pr._parse_issue_marker("texte\nissues: oui")
        assert has_issues is True


class TestParseFixResponse:
    def test_parses_a_plain_json_response(self) -> None:
        text = json.dumps({"files": {"a.py": "contenu a"}})
        assert review_pr._parse_fix_response(text, ["a.py"]) == {"a.py": "contenu a"}

    def test_strips_a_markdown_code_fence(self) -> None:
        text = '```json\n{"files": {"a.py": "contenu a"}}\n```'
        assert review_pr._parse_fix_response(text, ["a.py"]) == {"a.py": "contenu a"}

    def test_rejects_a_path_outside_the_diff(self) -> None:
        text = json.dumps({"files": {"a.py": "x", "outside.py": "y"}})
        assert review_pr._parse_fix_response(text, ["a.py"]) is None

    def test_rejects_malformed_json(self) -> None:
        assert review_pr._parse_fix_response("pas du json du tout", ["a.py"]) is None

    def test_rejects_an_empty_files_dict(self) -> None:
        assert review_pr._parse_fix_response(json.dumps({"files": {}}), ["a.py"]) is None


class TestRunLintGate:
    """Pas de mock ici : `ruff` tourne pour de vrai sur un fichier jetable."""

    def test_passes_on_a_clean_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        clean = tmp_path / "clean.py"
        clean.write_text(
            '"""Module propre."""\n\n\ndef f() -> int:\n    """Renvoie 1."""\n    return 1\n',
            encoding="utf-8",
        )
        assert review_pr._run_lint_gate(["clean.py"]) is True

    def test_fails_on_a_file_ruff_check_rejects(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        bad = tmp_path / "bad.py"
        bad.write_text("import os\n", encoding="utf-8")  # import inutilisé : F401
        assert review_pr._run_lint_gate(["bad.py"]) is False


class TestCommitAndPushFix:
    def test_returns_the_new_commit_sha_on_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[list[str]] = []

        def fake_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            if args[:2] == ["git", "rev-parse"]:
                return subprocess.CompletedProcess(args, 0, stdout="abc123\n")
            return subprocess.CompletedProcess(args, 0, stdout="")

        monkeypatch.setattr(subprocess, "run", fake_run)
        sha = review_pr._commit_and_push_fix(["a.py"], "gemini-3.5-flash-lite", "feature-branch")

        assert sha == "abc123"
        assert ["git", "push", "origin", "HEAD:feature-branch"] in calls

    def test_returns_none_without_raising_when_git_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            raise subprocess.CalledProcessError(1, args)

        monkeypatch.setattr(subprocess, "run", fake_run)
        assert review_pr._commit_and_push_fix(["a.py"], "gemini-3.5-flash-lite", "branch") is None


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

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        review_pr._post_comment("gaston/iris_agent", 7, "**bonjour**", "le-jeton")

        assert captured["url"] == "https://api.github.com/repos/gaston/iris_agent/issues/7/comments"
        assert captured["body"] == {"body": "**bonjour**"}
        assert captured["headers"]["Authorization"] == "Bearer le-jeton"

    def test_a_problem_is_a_remark_that_can_be_resolved(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Un simple commentaire ne se résout pas : il ne bloquerait pas la fusion."""
        sent: list[Any] = []

        def fake_urlopen(request: Any, timeout: int) -> _FakeResponse:
            sent.append((request.full_url, json.loads(request.data.decode("utf-8"))))
            return _FakeResponse(b"{}")

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        review_pr._open_remark(
            "gaston/iris_agent",
            7,
            "Un souci.",
            path="a.py",
            head_sha="abc",
            github_token="jeton",  # noqa: S106
        )

        assert sent == [
            (
                "https://api.github.com/repos/gaston/iris_agent/pulls/7/comments",
                {"body": "Un souci.", "commit_id": "abc", "path": "a.py", "subject_type": "file"},
            )
        ]


class TestWriteGithubOutput:
    def test_appends_name_equals_value_to_the_output_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        output_file = tmp_path / "output.txt"
        monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))

        review_pr._write_github_output("route", "gemini")

        assert output_file.read_text(encoding="utf-8") == "route=gemini\n"

    def test_does_nothing_when_github_output_is_unset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        review_pr._write_github_output("route", "gemini")  # ne doit pas lever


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
                {
                    "pull_request": {
                        "number": 9,
                        "base": {"sha": "base"},
                        "head": {"sha": "head", "ref": "feature-branch"},
                    }
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
        monkeypatch.setenv("GEMINI_API_KEY", "key")
        monkeypatch.setenv("GITHUB_TOKEN", "token")
        monkeypatch.setenv("GITHUB_REPOSITORY", "gaston/iris_agent")
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)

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
        monkeypatch.setattr(review_pr, "_post_comment", lambda *a, **k: posted.append(a))  # noqa: ARG005

        review_pr.main()

        assert posted == []

    def test_posts_the_review_and_does_not_autofix_when_there_is_no_issue(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._set_common_env(monkeypatch, tmp_path)
        monkeypatch.setattr(review_pr, "_pr_diff", lambda base, head: "+print('x')")
        monkeypatch.setattr(review_pr, "_diff_stats", lambda base, head: (["a.py"], 1))
        monkeypatch.setattr(
            review_pr,
            "_call_gemini",
            lambda prompt, api_key, model: "Rien à signaler.\nISSUES: NON",
        )
        posted = []
        monkeypatch.setattr(
            review_pr,
            "_post_comment",
            lambda repo, pr_number, body, token: posted.append((repo, pr_number, body, token)),
        )
        autofix_called = []
        monkeypatch.setattr(
            review_pr, "_attempt_gemini_autofix", lambda **kwargs: autofix_called.append(kwargs)
        )

        review_pr.main()

        assert len(posted) == 1
        assert "ISSUES" not in posted[0][2]
        assert autofix_called == []

    def test_routes_a_small_fixable_issue_to_the_gemini_autofix(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._set_common_env(monkeypatch, tmp_path)
        monkeypatch.setattr(review_pr, "_pr_diff", lambda base, head: "+print('x')")
        monkeypatch.chdir(tmp_path)
        (tmp_path / "a.py").touch()
        files = ["moved_away.py", "a.py"]
        monkeypatch.setattr(review_pr, "_diff_stats", lambda base, head: (files, 5))
        monkeypatch.setattr(
            review_pr,
            "_call_gemini",
            lambda prompt, api_key, model: "Utilise logging.\nISSUES: OUI",
        )
        remarks: list[Any] = []
        monkeypatch.setattr(review_pr, "_open_remark", lambda *a, **k: remarks.append((a, k)))
        autofix_calls = []
        monkeypatch.setattr(
            review_pr, "_attempt_gemini_autofix", lambda **kwargs: autofix_calls.append(kwargs)
        )

        review_pr.main()

        ((_repo, pr_number, body), options) = remarks[0]
        assert (pr_number, options["path"], options["head_sha"]) == (9, "a.py", "head")
        assert "Utilise logging." in body
        assert "ISSUES" not in body
        assert len(autofix_calls) == 1
        assert autofix_calls[0]["changed_files"] == files
        assert autofix_calls[0]["head_ref"] == "feature-branch"

    def test_a_large_diff_is_routed_to_claude_without_calling_the_gemini_autofix(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._set_common_env(monkeypatch, tmp_path)
        output_file = tmp_path / "output.txt"
        monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))
        monkeypatch.setattr(review_pr, "_pr_diff", lambda base, head: "+print('x')")
        monkeypatch.setattr(
            review_pr,
            "_diff_stats",
            lambda base, head: (["a.py"], review_pr.SMALL_FIX_MAX_CHANGED_LINES + 1),
        )
        monkeypatch.setattr(
            review_pr, "_call_gemini", lambda prompt, api_key, model: "Un souci.\nISSUES: OUI"
        )
        monkeypatch.setattr(review_pr, "_open_remark", lambda *a, **k: None)
        autofix_calls = []
        monkeypatch.setattr(
            review_pr, "_attempt_gemini_autofix", lambda **kwargs: autofix_calls.append(kwargs)
        )

        review_pr.main()

        assert autofix_calls == []
        assert output_file.read_text(encoding="utf-8") == "route=claude\n"


class TestAttemptGeminiAutofix:
    def test_writes_lints_commits_and_posts_a_follow_up_comment_on_success(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(review_pr, "_checkout_pr_head_branch", lambda ref, sha: None)
        monkeypatch.setattr(
            review_pr,
            "_call_gemini_cascade",
            lambda prompt, api_key, models: (
                json.dumps({"files": {"a.py": "x = 1\n"}}),
                "gemini-4-hydrogen",
            ),
        )
        monkeypatch.setattr(review_pr, "_run_lint_gate", lambda paths: True)
        monkeypatch.setattr(
            review_pr,
            "_commit_and_push_fix",
            lambda paths, model, ref: "deadbeef1234",  # pragma: allowlist secret
        )
        posted = []
        monkeypatch.setattr(review_pr, "_post_comment", lambda *a, **k: posted.append(a))

        review_pr._attempt_gemini_autofix(
            api_key="key",  # pragma: allowlist secret
            rules="règles",
            diff="+x",
            review_text="revue",
            changed_files=["a.py"],
            head_ref="feature-branch",
            head_sha="headsha",
            repo="gaston/iris_agent",
            pr_number=1,
            github_token="token",  # noqa: S106
        )

        assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\n"
        assert len(posted) == 1
        assert "gemini-4-hydrogen" in posted[0][2]

    def test_does_not_push_when_the_lint_gate_rejects_the_fix(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(review_pr, "_checkout_pr_head_branch", lambda ref, sha: None)
        monkeypatch.setattr(
            review_pr,
            "_call_gemini_cascade",
            lambda prompt, api_key, models: (
                json.dumps({"files": {"a.py": "x=1"}}),
                "gemini-3.8-flash",
            ),
        )
        monkeypatch.setattr(review_pr, "_run_lint_gate", lambda paths: False)
        push_calls: list[tuple[object, ...]] = []

        def fake_commit_and_push(*args: object, **kwargs: object) -> str:
            push_calls.append(args)
            return "sha"

        monkeypatch.setattr(review_pr, "_commit_and_push_fix", fake_commit_and_push)

        review_pr._attempt_gemini_autofix(
            api_key="key",  # pragma: allowlist secret
            rules="règles",
            diff="+x",
            review_text="revue",
            changed_files=["a.py"],
            head_ref="feature-branch",
            head_sha="headsha",
            repo="gaston/iris_agent",
            pr_number=1,
            github_token="token",  # noqa: S106
        )

        assert push_calls == []

    def test_does_nothing_when_no_model_in_the_cascade_responds(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(review_pr, "_checkout_pr_head_branch", lambda ref, sha: None)
        monkeypatch.setattr(review_pr, "_call_gemini_cascade", lambda prompt, api_key, models: None)
        posted = []
        monkeypatch.setattr(review_pr, "_post_comment", lambda *a, **k: posted.append(a))

        review_pr._attempt_gemini_autofix(
            api_key="key",  # pragma: allowlist secret
            rules="règles",
            diff="+x",
            review_text="revue",
            changed_files=["a.py"],
            head_ref="feature-branch",
            head_sha="headsha",
            repo="gaston/iris_agent",
            pr_number=1,
            github_token="token",  # noqa: S106
        )

        assert posted == []
