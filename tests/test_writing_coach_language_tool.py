"""Tests du correcteur local : absent, réponses étranges, fichiers gardés."""

from __future__ import annotations

import http.server
import threading
from pathlib import Path, PurePosixPath

import pytest

from modules.writing_coach.language_tool import LanguageTool
from scripts.build_language_tool import is_needed


def test_a_missing_corrector_is_not_an_error(tmp_path: Path) -> None:
    assert not LanguageTool(tmp_path).start()
    assert LanguageTool(tmp_path).ask("un texte") is None


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [(200, b'{"matches": []}', {"matches": []}), (500, b"{}", None), (200, b"<html>", None)],
)
def test_strange_answers_of_the_corrector(status: int, body: bytes, expected: object) -> None:
    received: list[bytes] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            received.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            """Rien dans la sortie des tests."""

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        tool = LanguageTool(Path("absent"))
        tool._port = server.server_port
        assert tool.ask("ça & là") == expected
        server.shutdown()
    assert received == [b"language=fr&text=%C3%A7a+%26+l%C3%A0"]


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        ("languagetool-server.jar", True),
        ("languagetool.jar", False),
        ("libs/german-pos-dict.jar", False),
        ("libs/english-pos-dict.jar", True),
        ("org/languagetool/resource/fr/french.dict", True),
        ("org/languagetool/resource/de/german.dict", False),
        ("org/languagetool/rules/de/German.class", True),
    ],
)
def test_only_the_files_french_needs_are_kept(path: str, kept: bool) -> None:
    assert is_needed(PurePosixPath(path)) is kept
