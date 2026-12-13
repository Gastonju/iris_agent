"""Tests de `scripts/import_api_key_from_env.py` (parsing `.env`, jamais le vrai trousseau)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from import_api_key_from_env import _read_env_value  # noqa: E402


def test_read_env_value_finds_matching_key(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GROQ_API_KEY=sk-abc123\nOTHER=value\n", encoding="utf-8")
    assert _read_env_value(env_file, "GROQ_API_KEY") == "sk-abc123"


def test_read_env_value_strips_quotes(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('GROQ_API_KEY="sk-abc123"\n', encoding="utf-8")
    assert _read_env_value(env_file, "GROQ_API_KEY") == "sk-abc123"


def test_read_env_value_ignores_comments_and_blank_lines(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("# commentaire\n\nGROQ_API_KEY=sk-abc123\n", encoding="utf-8")
    assert _read_env_value(env_file, "GROQ_API_KEY") == "sk-abc123"


def test_read_env_value_returns_none_when_key_absent(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OTHER=value\n", encoding="utf-8")
    assert _read_env_value(env_file, "GROQ_API_KEY") is None


def test_read_env_value_returns_none_when_file_missing(tmp_path: Path) -> None:
    assert _read_env_value(tmp_path / "missing.env", "GROQ_API_KEY") is None
