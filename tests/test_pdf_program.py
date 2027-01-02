"""Tous les PDF sont lus dans un programme à part : un fichier piégé n'emporte pas Iris.

Les seuls essais qui lancent le vrai petit programme. Ailleurs, `conftest.py` le remplace.
"""

from __future__ import annotations

import io
import itertools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from queue import Empty
from threading import Event
from types import SimpleNamespace
from typing import Any, cast

import psutil
import pytest

import iris_pdf
from modules.article_reader.open_pdf import read_passage, read_pdf_file, read_web_pdf
from modules.tutor import course
from modules.tutor.page import Page
from modules.tutor.study_page import as_written_in_pdf, exercises_of
from shared import pdf_answers, pdf_program
from shared.pdf_figures import PdfFigures
from shared.pdf_program import PdfQuestion, read_pdf_safely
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
    return _write_objects(path, objects)


def _nested_patterns(path: Path) -> Path:
    """Un PDF de 1 Ko dont chaque motif en répète un autre partout : des heures, sans mémoire."""
    fill = "/Pattern cs /P scn 0 0 595 842 re f"
    inner = "0 0 1 1 re f"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Pattern << /P 5 0 R >> >> >>",
        f"<< /Length {len(fill)} >>\nstream\n{fill}\nendstream",
    ]
    for following, drawing in ((6, fill), (7, fill), (None, inner)):
        resources = f"/Pattern << /P {following} 0 R >>" if following else ""
        objects.append(
            "<< /Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 595 842] "
            f"/XStep 3 /YStep 3 /Resources << {resources} >> "
            f"/Length {len(drawing)} >>\nstream\n{drawing}\nendstream"
        )
    return _write_objects(path, objects)


def _write_objects(path: Path, objects: list[str]) -> Path:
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


@pytest.mark.usefixtures("program")
def test_a_file_made_to_fill_the_memory_stops_the_program_and_not_iris(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Il demanderait 30 Go."""
    path = _nested_drawings(tmp_path / "releve.pdf", 8)
    assert path.stat().st_size < 3_000
    assert _problem(path) is FileProblem.UNREADABLE
    assert "s'est arrêté" in caplog.text and path.name not in caplog.text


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


@pytest.mark.parametrize(("weight", "more"), [(30, 30), (100, 100), (5_000, 100)])
def test_a_heavy_book_gets_more_memory_but_not_all_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, weight: int, more: int
) -> None:
    monkeypatch.setattr(iris_pdf, "_MOST_MEMORY", 100)
    book = tmp_path / "livre.pdf"
    book.write_bytes(b"x" * weight)
    assert iris_pdf._memory_for(str(book)) == 100 + more
    # Déjà en mémoire, ou disparu : rien de plus.
    book.unlink()
    for path in (None, str(book)):
        assert iris_pdf._memory_for(path) == 100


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


def test_a_file_made_to_last_for_hours_is_stopped_once_it_falls_silent(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le vrai petit programme, pris dans un vrai piège, ne donne plus signe de vie."""
    monkeypatch.setattr(pdf_program, "_LONGEST_SILENCE_S", 5)
    trap = _nested_patterns(tmp_path / "cours.pdf")
    started = time.monotonic()
    with pytest.raises(PdfError) as caught:
        # Le texte ne suffirait pas : sans lecteur de pages scannées, la page n'est pas dessinée.
        pdf_program.ask_pdf_program(PdfQuestion.FIGURES, trap, dict, longest_s=60, pages=[1])
    assert caught.value.problem is PdfProblem.TOO_LONG
    assert time.monotonic() - started < 40
    assert program[0].returncode not in (None, 0)


_SIGN = b"\r\n"


@pytest.mark.parametrize(
    ("heard", "reply"),
    [
        # Quinze minutes sur un PC lent, avec des signes de vie irréguliers.
        ([_SIGN, None, _SIGN] * 15 + [b"{}\n"], b"{}\n"),
        # Muet.
        ([_SIGN, None, None, None, b"{}\n"], None),
        # Jamais un mot, dès le départ.
        ([None, None, None, b"{}\n"], None),
        # Il avance, mais n'en finit pas.
        ([_SIGN] * 90 + [b"{}\n"], None),
        # Tombé sans répondre.
        ([_SIGN, b""], b""),
    ],
)
def test_a_reading_goes_on_as_long_as_it_gives_signs_of_life(
    monkeypatch: pytest.MonkeyPatch, heard: list[bytes | None], reply: bytes | None
) -> None:
    """Chaque attente dure ici vingt-cinq secondes, et le PC dort une heure entre deux."""
    naps = itertools.count(0.0, 3600.0)

    class Lines:
        def put(self, _line: bytes) -> None:
            """Ce que dit le faux lecteur est écrit d'avance."""

        def get(self, timeout: float) -> bytes:
            assert timeout == 25
            line = heard.pop(0)
            if line is None:
                raise Empty
            return line

    monkeypatch.setattr(pdf_program, "SimpleQueue", Lines)
    monkeypatch.setattr(pdf_program, "_GLANCE_S", 25)
    monkeypatch.setattr(time, "monotonic", lambda: next(naps))
    silent = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO())
    reader = cast("subprocess.Popen[bytes]", silent)
    if reply is not None:
        assert pdf_program._reply_of(reader, b"", Event(), 1800) == reply
        return
    with pytest.raises(PdfError) as caught:
        pdf_program._reply_of(reader, b"", Event(), 1800)
    assert caught.value.problem is PdfProblem.TOO_LONG


def test_a_statement_is_given_up_sooner_than_a_book(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Piégé page après page, il donnerait des signes de vie jusqu'au bout."""
    allowed: list[float] = []

    def run(_question: bytes, _cancelled: Event, longest_s: float) -> bytes:
        allowed.append(longest_s)
        raise PdfError(PdfProblem.TOO_LONG)

    monkeypatch.setattr(pdf_program, "_run", run)
    assert _problem(tmp_path / "releve.pdf") is FileProblem.TOO_LONG
    with pytest.raises(PdfError):
        read_pdf_safely(tmp_path / "livre.pdf")
    assert allowed == [600, 1800]


def test_a_sign_of_life_never_cuts_the_answer() -> None:
    code = (
        "import iris_pdf, time; iris_pdf._BEAT_S = 0; "
        "iris_pdf.answer = lambda _: time.sleep(0.3) or b'x' * 10**7; iris_pdf.main()"
    )
    question = json.dumps({"path": None, "iris": os.getpid()}).encode() + b"\n"
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT, input=question, capture_output=True, timeout=60
    )
    *signs_of_life, reply = done.stdout.splitlines()
    assert set(signs_of_life) == {b""} and reply == b"x" * 10**7


def test_a_reading_given_up_stops_the_program_at_once(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_pdf(tmp_path / "cours.pdf", sentence("The Solow model explains growth."))
    given_up, popen = Event(), subprocess.Popen

    def start(_command: list[str], **options: Any) -> subprocess.Popen[bytes]:
        # Un lecteur qui n'en finit pas : sur un PC rapide, le vrai répondrait avant d'être arrêté.
        reader = popen([sys.executable, "-c", "import time; time.sleep(60)"], **options)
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


def test_an_answer_that_comes_once_given_up_is_thrown_away() -> None:
    given_up = Event()
    given_up.set()
    done = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(b"{}\n"))
    with pytest.raises(PdfError):
        pdf_program._reply_of(cast("subprocess.Popen[bytes]", done), b"", given_up, 1800)


@pytest.mark.parametrize("end", ["", "os.kill(os.getpid(), 9)"])
def test_the_program_never_outlives_iris(tmp_path: Path, end: str) -> None:
    """Iris quitte, ou est arrêtée de force, pendant une lecture qui n'en finit pas."""
    endless = tmp_path / "endless.py"
    endless.write_text(
        f"""
import json, os, sys, time
sys.path.insert(0, {str(_ROOT)!r})
from shared.process_limits import limit_this_process
limit_this_process(10**9, 60, json.loads(sys.stdin.buffer.readline())["iris"])
print(os.getpid(), file=open({str(tmp_path / "started")!r}, "w"), flush=True)
time.sleep(60)
""",
        encoding="utf-8",
    )
    iris = f"""
import os, threading, time
from pathlib import Path
from shared import pdf_program
pdf_program._SCRIPT, started = Path({str(endless)!r}), Path({str(tmp_path / "started")!r})
threading.Thread(target=pdf_program.read_pdf_safely, args=(b"",), daemon=True).start()
while not (pdf_program._readers and started.exists() and started.read_text()):
    time.sleep(0.01)
{end}
"""
    done = subprocess.run(
        [sys.executable, "-c", iris], cwd=_ROOT, capture_output=True, timeout=60, check=False
    )
    assert bool(done.returncode) is bool(end), done.stderr
    left = int((tmp_path / "started").read_text())
    deadline = time.monotonic() + 5
    while psutil.pid_exists(left) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not psutil.pid_exists(left)


def test_no_program_starts_while_iris_quits(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La création d'un cours attend la lecture en cours, et prendrait sa place."""
    stopped: list[bool] = []
    reading = SimpleNamespace(kill=lambda: stopped.append(True))
    monkeypatch.setattr(pdf_program, "_readers", {"reading": reading}.values())
    monkeypatch.setattr(pdf_program, "_is_quitting", Event())
    pdf_program._stop_all()
    assert stopped == [True]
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


def test_the_reading_help_opens_no_pdf_inside_iris(
    program: list[subprocess.Popen[bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chaque façon de lire un document lance le petit programme."""
    path = write_pdf(tmp_path / "Livre.pdf", *[sentence("The Solow model explains growth.")] * 2)
    address = "https://cours.test/livre.pdf"
    use_web_site(monkeypatch, {address: path.read_bytes()})
    assert len(read_pdf_file(path, Event()).pages) == 2
    # Le texte, puis les schémas.
    assert len(program) == 2
    source = read_web_pdf(address, Event())
    assert source is not None and len(source.pages) == 2
    assert len(program) == 4
    assert read_passage("Y( )t = K( )t\r\nL", path).pages
    assert len(program) == 5
    # Sans formule à remettre dans l'ordre, rien n'est ouvert.
    assert read_passage("Une phrase.", path).pages == ("Une phrase.",)
    assert len(program) == 5


def test_no_other_file_opens_a_pdf() -> None:
    """Une nouvelle lecture passe par `pdf_program.py`, sinon le piège revient."""
    opens_a_pdf = re.compile(r"QtPdf|\bread_pdf\(")
    allowed = {"shared/pdf_answers.py", *(f.as_posix() for f in Path("shared/pdf_text").glob("*"))}
    sources = [
        file.relative_to(_ROOT).as_posix()
        for folder in ("modules", "shared")
        for file in (_ROOT / folder).rglob("*.py")
        if opens_a_pdf.search(file.read_text(encoding="utf-8"))
    ]
    assert "shared/pdf_answers.py" in sources
    assert [file for file in sources if file not in allowed] == []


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
    # Un cours ou un livre peut être plus long, pas sans fin.
    assert len(read_pdf_safely(path)) == 1
    monkeypatch.setattr(pdf_answers, "_MOST_SIGNS", 30)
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


def _limited(memory: int, work: str, launcher: str = "os.getppid()") -> int:
    """Code de fin d'un programme qui se donne une seconde de calcul, puis fait ce travail."""
    limits = f"limit_this_process({memory}, 1, {launcher})"
    code = f"import os; from shared.process_limits import limit_this_process; {limits}; {work}"
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT, capture_output=True, timeout=60, check=False
    )
    return done.returncode


def test_the_system_stops_a_program_that_works_too_long() -> None:
    assert _limited(10**9, "sum(range(10))") == 0
    # Un seul calcul, dont Python ne reprend jamais la main.
    assert _limited(10**9, "pow(7, 10**9)") != 0


@pytest.mark.skipif(sys.platform == "win32", reason="C'est Iris qui le lie à elle, avant.")
def test_a_program_whose_iris_is_already_gone_is_stopped() -> None:
    """Iris tuée juste après l'avoir lancé : son numéro n'est plus celui du parent."""
    assert _limited(10**9, "import time; time.sleep(1)") == 0
    assert _limited(10**9, "import time; time.sleep(10)", launcher="0") != 0


def test_a_program_that_takes_too_much_memory_is_stopped() -> None:
    assert _limited(300 * 10**6, "b'x' * (100 * 10**6)") == 0
    # Windows et Linux refusent aussitôt ; sur un Mac, le gardien arrête le programme.
    assert _limited(300 * 10**6, "a = b'x' * (400 * 10**6); import time; time.sleep(5)") != 0
