"""Un relevé en PDF est lu dans un programme à part : un fichier piégé n'emporte jamais Iris.

Les seuls essais qui lancent le vrai petit programme. Ailleurs, `conftest.py` le remplace.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from shared import pdf_statement
from shared.pdf_statement import PdfStatement, read_pdf_statement
from shared.table_file import read_table_file
from shared.table_problem import FileProblem, TableFileError
from tests._finance import TODAY
from tests._pdf_files import photo, sentence, table_row, write_pdf

_ROOT = Path(__file__).resolve().parents[1]
# Gardé avant que `conftest.py` ne le remplace.
_ASK_THE_PROGRAM = pdf_statement._ask


@pytest.fixture
def program(monkeypatch: pytest.MonkeyPatch, _pdf_read_here: None) -> None:
    """Le vrai petit programme, comme dans Iris."""
    monkeypatch.setattr(pdf_statement, "_ask", _ASK_THE_PROGRAM)


def _nested_drawings(path: Path, levels: int) -> Path:
    """Un PDF de 2 Ko dont chaque dessin contient dix fois le suivant : dix fois plus par niveau."""
    page = (
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /XObject << /X 5 0 R >> >> >>"
    )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page,
        "<< /Length 5 >>\nstream\n/X Do\nendstream",
    ]
    for level in range(1, levels + 1):
        drawing = "q Q\n" if level == levels else "/X Do\n" * 10
        objects.append(
            "<< /Type /XObject /Subtype /Form /BBox [0 0 595 842] "
            f"/Resources << /XObject << /X {len(objects) + 2} 0 R >> >> "
            f"/Length {len(drawing)} >>\nstream\n{drawing}endstream"
        )
    numbered = "".join(f"{n} 0 obj\n{body}\nendobj\n" for n, body in enumerate(objects, start=1))
    # Sans table des objets : Qt la refait en lisant le fichier.
    path.write_text(f"%PDF-1.4\n{numbered}trailer\n<< /Root 1 0 R >>\n%%EOF", encoding="ascii")
    return path


def _problem(path: Path) -> FileProblem:
    with pytest.raises(TableFileError) as caught:
        read_pdf_statement(path, TODAY)
    return caught.value.problem


@pytest.mark.usefixtures("program")
def test_the_program_reads_a_statement_and_names_its_pictures(tmp_path: Path) -> None:
    titles = table_row(700, (40, "Date"), (110, "Libellé"), (480, "Montant"))
    line = table_row(680, (40, "03/12/2026"), (110, "Café Zoé"), (-520, "-4,10"))
    path = write_pdf(tmp_path / "relevé d'été.pdf", f"{titles}\n{line}", photo())
    assert read_pdf_statement(path, TODAY) == PdfStatement(
        [["Date", "Libellé", "Montant"], ["03/12/2026", "Café Zoé", "-4,10"]], (2,)
    )
    assert read_table_file(path)[0] == ["Date Libellé Montant"]


@pytest.mark.usefixtures("program")
def test_the_program_says_why_a_file_cannot_be_read(tmp_path: Path) -> None:
    broken = tmp_path / "abime.pdf"
    broken.write_bytes(b"%PDF-1.4 rien")
    assert _problem(broken) is FileProblem.UNREADABLE
    endless = write_pdf(tmp_path / "long.pdf", *[sentence("Bonjour")] * 61)
    assert _problem(endless) is FileProblem.TOO_LONG


@pytest.mark.skipif(sys.platform == "darwin", reason="Un Mac ne borne pas la mémoire.")
@pytest.mark.usefixtures("program")
def test_a_file_made_to_fill_the_memory_stops_the_program_and_not_iris(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Il demanderait 30 Go."""
    path = _nested_drawings(tmp_path / "releve.pdf", 8)
    assert path.stat().st_size < 3_000
    assert _problem(path) is FileProblem.UNREADABLE
    assert "s'est arrêté" in caplog.text and path.name not in caplog.text


@pytest.mark.usefixtures("program")
def test_a_file_made_to_keep_the_computer_busy_is_given_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_statement, "_LONGEST_S", 0.5)
    assert _problem(_nested_drawings(tmp_path / "releve.pdf", 6)) is FileProblem.TOO_LONG


@pytest.mark.usefixtures("program")
def test_the_installed_iris_uses_the_program_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "iris-agent.exe"))
    path = write_pdf(tmp_path / "a.pdf", sentence("Bonjour"))
    # Un antivirus peut l'avoir retiré.
    assert _problem(path) is FileProblem.UNREADABLE
    assert "ne démarre pas" in caplog.text
    started = []

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        started.append(command)
        return subprocess.CompletedProcess(command, 0, b'{"rows": [["a"]], "unread_pages": []}')

    monkeypatch.setattr(subprocess, "run", run)
    assert read_pdf_statement(path, TODAY).rows == [["a"]]
    assert started == [[str(tmp_path / "iris-pdf.exe")]]


@pytest.mark.parametrize(
    "reply", [b"", b"[]", b"{}", b'{"rows": 3, "unread_pages": []}', b'{"problem": "autre"}']
)
def test_an_answer_that_makes_no_sense_is_refused(
    monkeypatch: pytest.MonkeyPatch, reply: bytes
) -> None:
    monkeypatch.setattr(pdf_statement, "_ask", lambda _question: reply)
    assert _problem(Path("releve.pdf")) is FileProblem.UNREADABLE


def test_a_page_with_endless_text_is_too_long(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un relevé de courtier n'a pas de colonnes : c'est tout son texte qui est borné."""
    path = write_pdf(tmp_path / "a.pdf", sentence("Une phrase de plus de vingt signes."))
    assert len(read_pdf_statement(path, None).rows) == 1
    monkeypatch.setattr(pdf_statement, "_MOST_SIGNS", 30)
    with pytest.raises(TableFileError) as caught:
        read_pdf_statement(path, None)
    assert caught.value.problem is FileProblem.TOO_LONG


def _limited(memory: int, work: str) -> int:
    """Code de fin d'un programme qui se donne une seconde de calcul, puis fait ce travail."""
    code = f"from shared.process_limits import limit_this_process as f; f({memory}, 1); {work}"
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT, capture_output=True, timeout=60, check=False
    )
    return done.returncode


def test_the_system_stops_a_program_that_works_too_long() -> None:
    assert _limited(10**9, "sum(range(10))") == 0
    # Un seul calcul, dont Python ne reprend jamais la main.
    assert _limited(10**9, "pow(7, 10**9)") != 0


@pytest.mark.skipif(sys.platform == "darwin", reason="Un Mac ne borne pas la mémoire.")
def test_the_system_refuses_too_much_memory() -> None:
    assert _limited(300 * 10**6, "bytearray(100 * 10**6)") == 0
    assert _limited(300 * 10**6, "bytearray(400 * 10**6)") != 0
