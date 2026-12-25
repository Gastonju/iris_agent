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
from shared.ai_models import GROQ_TEXT_MODEL, GROQ_VISION_MODEL, MAX_PICTURES
from shared.pdf_text.figure_sheets import _MAX_JPEG_BYTES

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


def _max_body_chars() -> dict[str, int]:
    """Modèles acceptés, et la plus grande demande de chacun."""
    found = re.findall(r'^  \["([^"]+)", ([\d_]+)\],$', _WORKER, re.MULTILINE)
    return {model: int(size.replace("_", "")) for model, size in found}


def test_the_relay_accepts_the_models_of_iris_and_no_other() -> None:
    assert set(_max_body_chars()) == {GROQ_TEXT_MODEL, GROQ_VISION_MODEL}


def test_the_relay_accepts_the_heaviest_pictures_iris_sends() -> None:
    # Une image devient du texte un tiers plus long. Le reste : consignes et début des pages.
    pictures = MAX_PICTURES * _MAX_JPEG_BYTES * 4 // 3
    assert _max_body_chars()[GROQ_VISION_MODEL] >= pictures + 20_000


def test_the_relay_accepts_the_longest_answers_iris_asks_for() -> None:
    # Le passage relu s'étend des deux côtés du curseur.
    longest_rewrite = ai_review._BASE_TOKENS + 2 * PASSAGE_CHARS // ai_review._CHARS_PER_TOKEN
    assert int(_constant("MAX_ANSWER_TOKENS")) >= max(teacher._MAX_TOKENS, longest_rewrite)


def test_the_key_is_nowhere_in_the_relay() -> None:
    for file in _RELAY.iterdir():
        if file.is_file():
            assert not re.search(r"gsk_[A-Za-z0-9]{20}", file.read_text(encoding="utf-8"))
