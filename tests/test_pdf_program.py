"""Relevés et cours en PDF sont lus dans un programme à part : un fichier piégé n'emporte pas Iris.

Les seuls essais qui lancent le vrai petit programme. Ailleurs, `conftest.py` le remplace.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from threading import Event
from typing import Any

import psutil
import pytest

from modules.tutor import course
from modules.tutor.page import Page
from modules.tutor.study_page import as_written_in_pdf, exercises_of
from shared import pdf_answers, pdf_program, pdf_statement
from shared.pdf_figures import PdfFigures
from shared.pdf_program import read_pdf_safely
from shared.pdf_statement import PdfStatement, read_pdf_statement
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.table_file import read_table_file
from shared.table_problem import FileProblem, TableFileError
from tests._figure_ai import use_figure_ai
from tests._finance import TODAY
from tests._pdf_files import curve, photo, sentence, table_row, write_pdf
from tests._web_site import use_web_site

_ROOT = Path(__file__).resolve().parents[1]
# Gardé avant que `conftest.py` ne le remplace.
_RUN_THE_PROGRAM = pdf_program._run


@pytest.fixture
def program(monkeypatch: pytest.MonkeyPatch, _pdf_read_here: None) -> list[subprocess.Popen[bytes]]:
    """Le vrai petit programme, comme dans Iris. Rend ceux qui ont été lancés."""
    started: list[subprocess.Popen[bytes]] = []

    class Popen(subprocess.Popen[bytes]):
        def __init__(self, *args: Any, **options: Any) -> None:
            super().__init__(*args, **options)
            started.append(self)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    monkeypatch.setattr(pdf_program, "_run", _RUN_THE_PROGRAM)
    return started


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


@pytest.mark.skipif(sys.platform == "darwin", reason="Un Mac ne borne pas la mémoire.")
def test_a_trapped_course_stops_the_program_and_not_iris(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ajouté au Tutor, ou seulement ouvert dans le navigateur de l'élève."""
    path = _nested_drawings(tmp_path / "TD 1.pdf", 8)
    with pytest.raises(PdfError) as caught:
        course.pdf_pages(path)
    assert caught.value.problem is PdfProblem.UNREADABLE
    # La page du navigateur reste lisible telle qu'il la donne.
    (exercise,) = exercises_of(Page("TD 1.pdf", "Exercice 1. Calculer.", pdf=path))
    assert exercise.name == "Exercice 1"
    ai = use_figure_ai(monkeypatch)
    figures = PdfFigures(path)
    figures.explain()
    assert (len(program), ai.asked) == (3, [])
    # Chaque partie du cours redemande ses schémas : il ne retombe pas dans le piège.
    figures.explain()
    assert len(program) == 3


@pytest.mark.usefixtures("qt_app")
def test_a_course_is_read_as_it_was_inside_iris(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = (sentence("L'épargne finance l'investissement."), curve(), f"{photo()}\n{curve(300)}")
    path = write_pdf(tmp_path / "Chapitre été.pdf", *pages)
    asked: list[tuple[str, list[bytes]]] = []

    def ask_ai(_rules: str, text: str, *_: object, pictures: list[bytes], **__: object) -> Any:
        asked.append((text, pictures))
        return {"figures": []}

    monkeypatch.setattr("shared.figure_explainer.ask_ai", ask_ai)
    # Un fichier, puis le même PDF venu d'un site et gardé en mémoire.
    for pdf in (path, path.read_bytes()):
        text = read_pdf_safely(pdf)
        PdfFigures(pdf).explain()
        assert len(program) == 3
        with monkeypatch.context() as here:
            here.setattr(pdf_program, "_run", lambda question, *_: pdf_answers.answer(question))
            assert read_pdf_safely(pdf) == text
            PdfFigures(pdf).explain()
        assert len(program) == 3
        program.clear()
    # La même image et le même texte sont montrés à l'IA.
    assert len(asked) == 4 and asked.count(asked[0]) == 4
    assert len(asked[0][1]) == 2


def test_an_unexpected_error_stops_the_program_without_a_word() -> None:
    """Une erreur qui sort d'un programme installé ouvre une fenêtre, qui attend un clic."""
    done = subprocess.run(
        [sys.executable, str(_ROOT / "iris_pdf.py")],
        input=b"pas une question",
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert (done.returncode, done.stdout, done.stderr) == (1, b"", b"")


def test_a_reading_that_lasts_too_long_is_stopped(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_statement, "_LONGEST_S", 0)
    path = write_pdf(tmp_path / "releve.pdf", sentence("Bonjour"))
    assert _problem(path) is FileProblem.TOO_LONG
    assert program[0].returncode not in (None, 0)


def test_a_reading_given_up_stops_the_program_at_once(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_pdf(tmp_path / "cours.pdf", sentence("The Solow model explains growth."))
    given_up, popen = Event(), subprocess.Popen

    def start(*args: Any, **options: Any) -> subprocess.Popen[bytes]:
        reader = popen(*args, **options)
        given_up.set()
        return reader

    def read_everything() -> None:
        """Le relevé, le texte d'un cours, puis ses schémas."""
        with pytest.raises(TableFileError):
            read_pdf_statement(path, TODAY, given_up)
        given_up.clear()
        with pytest.raises(PdfError):
            course.pdf_pages(path, given_up)
        given_up.clear()
        PdfFigures(path).explain(cancelled=given_up)

    with monkeypatch.context() as here:
        here.setattr(subprocess, "Popen", start)
        read_everything()
    assert len(program) == 3
    assert all(each.returncode not in (None, 0) for each in program)
    # Abandonné avant même son tour : rien n'est lancé.
    monkeypatch.setattr(given_up, "clear", lambda: None)
    read_everything()
    assert len(program) == 3
    # Ajouté de nouveau, il se lit.
    assert course.pdf_pages(path) == ("The Solow model explains growth.",)


def test_quitting_iris_stops_the_program(tmp_path: Path) -> None:
    """Un programme quitte pour de vrai, pendant une lecture qui n'en finit pas."""
    endless = tmp_path / "endless.py"
    endless.write_text("import time; time.sleep(60)", encoding="utf-8")
    iris = f"""
import threading, time
from pathlib import Path
from shared import pdf_program
pdf_program._SCRIPT = Path({str(endless)!r})
read = threading.Thread(target=pdf_program.read_pdf_safely, args=(b"",), daemon=True)
read.start()
while not pdf_program._readers:
    time.sleep(0.01)
print(*(reader.pid for reader in pdf_program._readers))
"""
    done = subprocess.run(
        [sys.executable, "-c", iris], cwd=_ROOT, capture_output=True, timeout=60, check=True
    )
    left = int(done.stdout)
    deadline = time.monotonic() + 5
    while psutil.pid_exists(left) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not psutil.pid_exists(left)


def test_no_program_starts_while_iris_quits(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La création d'un cours attend la lecture en cours, et prendrait sa place."""
    monkeypatch.setattr(pdf_program, "_is_quitting", Event())
    pdf_program._stop_all()
    with pytest.raises(PdfError):
        read_pdf_safely(write_pdf(tmp_path / "cours.pdf", sentence("Bonjour")))
    assert program == []


@pytest.mark.usefixtures("qt_app")
def test_the_tutor_opens_no_pdf_inside_iris(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chaque façon de lire un cours lance le petit programme."""
    path = write_pdf(tmp_path / "TD 1.pdf", sentence("Exercice 1. Calculer le capital."))
    address = "https://cours.test/td-1.pdf"
    use_web_site(monkeypatch, {address: path.read_bytes()})
    page = Page("TD 1.pdf", "Exercice 1. Calculer.", pdf=path)
    (exercise,) = exercises_of(page)
    assert len(program) == 1
    assert "le capital" in as_written_in_pdf(exercise).text
    assert len(program) == 2
    assert course.course_from_web("TD 1", "", address).is_numbered
    assert len(program) == 3
    assert course.course_from_pdf("TD 1", path).is_numbered
    assert len(program) == 4


@pytest.mark.usefixtures("program")
def test_the_installed_iris_uses_the_program_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    python, popen = sys.executable, subprocess.Popen
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "iris-agent.exe"))
    path = write_pdf(tmp_path / "a.pdf", sentence("Bonjour"))
    # Un antivirus peut l'avoir retiré : ce n'est pas la faute du fichier.
    assert _problem(path) is FileProblem.NO_READER
    with pytest.raises(PdfError) as caught:
        read_pdf_safely(path)
    assert caught.value.problem is PdfProblem.NO_READER
    assert "ne démarre pas" in caplog.text
    started = []
    reply = '{"rows": [["a"]], "unread_pages": []}'

    def start(command: list[str], **options: Any) -> subprocess.Popen[bytes]:
        started.append(command)
        return popen([python, "-c", f"print({reply!r})"], **options)

    monkeypatch.setattr(subprocess, "Popen", start)
    assert read_pdf_statement(path, TODAY).rows == [["a"]]
    assert started == [[str(tmp_path / "iris-pdf.exe")]]


@pytest.mark.parametrize(
    "reply", [b"", b"[]", b"{}", b'{"rows": 3, "unread_pages": []}', b'{"problem": "autre"}']
)
def test_an_answer_that_makes_no_sense_is_refused(
    monkeypatch: pytest.MonkeyPatch, reply: bytes
) -> None:
    monkeypatch.setattr(pdf_program, "_run", lambda *_: reply)
    assert _problem(Path("releve.pdf")) is FileProblem.UNREADABLE


def test_a_page_with_endless_text_is_too_long(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un relevé de courtier n'a pas de colonnes : c'est tout son texte qui est borné."""
    path = write_pdf(tmp_path / "a.pdf", sentence("Une phrase de plus de vingt signes."))
    assert len(read_pdf_statement(path, None).rows) == 1
    monkeypatch.setattr(pdf_answers, "_MOST_STATEMENT_SIGNS", 30)
    with pytest.raises(TableFileError) as caught:
        read_pdf_statement(path, None)
    assert caught.value.problem is FileProblem.TOO_LONG
    # Un cours peut être plus long, pas sans fin.
    assert len(read_pdf_safely(path)) == 1
    monkeypatch.setattr(pdf_answers, "_MOST_COURSE_SIGNS", 30)
    with pytest.raises(PdfError) as refused:
        read_pdf_safely(path)
    assert refused.value.problem is PdfProblem.TOO_LONG


def test_a_table_with_endless_columns_is_too_long(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    titles = table_row(700, (40, "Date"), (110, "Libellé"), (480, "Montant"))
    line = table_row(680, (40, "03/12/2026"), (110, "Café Zoé"), (-520, "-4,10"))
    path = write_pdf(tmp_path / "a.pdf", f"{titles}\n{line}")
    monkeypatch.setattr(pdf_answers, "_MOST_CELLS", 6)
    assert len(read_pdf_statement(path, TODAY).rows) == 2
    monkeypatch.setattr(pdf_answers, "_MOST_CELLS", 5)
    assert _problem(path) is FileProblem.TOO_LONG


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
