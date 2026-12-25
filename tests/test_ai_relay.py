"""Le relais de l'IA : ses propres tests, et son accord avec l'application."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from modules.tutor import teacher
from modules.writing_coach import ai_review
from modules.writing_coach.text_field import PASSAGE_CHARS
from shared.ai_models import GROQ_TEXT_MODEL

_RELAY = Path(__file__).resolve().parent.parent / "relay"
_WORKER = (_RELAY / "worker.mjs").read_text(encoding="utf-8")


def _constant(name: str) -> str:
    found = re.search(rf"^const {name} = (.+);$", _WORKER, re.MULTILINE)
    assert found is not None
    return found.group(1).strip('"').replace("_", "")


def test_the_relay_behaves() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js absent")
    result = subprocess.run(
        [node, "--test", str(_RELAY / "worker.test.mjs")],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout


def test_the_relay_accepts_the_model_of_iris() -> None:
    assert _constant("MODEL") == GROQ_TEXT_MODEL


def test_the_relay_accepts_the_longest_answers_iris_asks_for() -> None:
    # Le passage relu s'étend des deux côtés du curseur.
    longest_rewrite = ai_review._BASE_TOKENS + 2 * PASSAGE_CHARS // ai_review._CHARS_PER_TOKEN
    assert int(_constant("MAX_ANSWER_TOKENS")) >= max(teacher._MAX_TOKENS, longest_rewrite)


def test_the_key_is_nowhere_in_the_relay() -> None:
    for file in _RELAY.iterdir():
        if file.is_file():
            assert not re.search(r"gsk_[A-Za-z0-9]{20}", file.read_text(encoding="utf-8"))
