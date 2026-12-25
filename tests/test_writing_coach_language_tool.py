"""Tests du correcteur local : absent, réponses étranges, fichiers gardés."""

from __future__ import annotations

import http.server
import threading
from contextlib import nullcontext
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from modules.writing_coach import language_tool
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.text_language import Language
from scripts.build_language_tool import is_needed


def test_a_missing_corrector_is_not_an_error(tmp_path: Path) -> None:
    assert not LanguageTool(tmp_path).start()
    assert LanguageTool(tmp_path).ask("un texte", Language.FRENCH) is None


@pytest.mark.parametrize(("still_alive", "ready"), [(True, True), (False, False)])
def test_a_slow_start_is_awaited_unless_the_corrector_died(
    still_alive: bool, ready: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """PC chargé : trois minutes de démarrage, jouées avec une fausse horloge."""
    clock = [0.0]

    def connect(*_: object, **__: object) -> object:
        clock[0] += 1
        if clock[0] < 180:
            raise ConnectionRefusedError
        return nullcontext()

    java = tmp_path / language_tool.JAVA_DIR_NAME / "bin" / language_tool._java_name()
    java.parent.mkdir(parents=True)
    java.touch()
    (tmp_path / language_tool.SERVER_DIR_NAME).mkdir()
    process = SimpleNamespace(
        poll=lambda: None if still_alive else 1, kill=lambda: None, wait=lambda timeout: 0
    )
    monkeypatch.setattr(language_tool.subprocess, "Popen", lambda *_, **__: process)
    monkeypatch.setattr(language_tool, "_end_with_iris", lambda _process: None)
    monkeypatch.setattr(language_tool, "_RETRY_DELAY_S", 0)
    monkeypatch.setattr(language_tool, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(language_tool.socket, "create_connection", connect)
    monkeypatch.setattr(LanguageTool, "_request", lambda *_: None)
    assert LanguageTool(tmp_path).start() is ready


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
        assert tool.ask("ça & là", Language.FRENCH) == expected
        assert tool.ask("this", Language.ENGLISH) == expected
        server.shutdown()
    assert received == [b"language=fr&text=%C3%A7a+%26+l%C3%A0", b"language=en-US&text=this"]


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        ("languagetool-server.jar", True),
        ("languagetool.jar", False),
        ("libs/german-pos-dict.jar", False),
        ("libs/english-pos-dict.jar", True),
        ("libs/opennlp-postag-models.jar", True),
        ("org/languagetool/resource/fr/french.dict", True),
        ("org/languagetool/rules/en/grammar.xml", True),
        ("org/languagetool/rules/de/grammar.xml", False),
        ("org/languagetool/resource/de/german.dict", False),
        ("org/languagetool/rules/de/German.class", True),
    ],
)
def test_only_the_files_french_and_english_need_are_kept(path: str, kept: bool) -> None:
    assert is_needed(PurePosixPath(path)) is kept
