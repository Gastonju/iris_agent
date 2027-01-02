"""Tests de l'Aide à la lecture : citations, IA simulée, PDF ouverts, panneau."""

from __future__ import annotations

import json
import logging
import platform
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Executor, Future
from datetime import datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any, cast

import groq
import httpx
import pytest
import shiboken6
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea, QWidget

from modules.article_reader import groq_reader, open_pdf, reading_view
from modules.article_reader.article_reader import ArticleReader
from modules.article_reader.chat_view import ExchangeView, QuestionBar
from modules.article_reader.document_watcher import DocumentWatcher
from modules.article_reader.formula_text import FormulaText
from modules.article_reader.groq_reader import GroqReader, Progress
from modules.article_reader.notebook import Notebook
from modules.article_reader.open_article import OpenArticle
from modules.article_reader.open_pdf import (
    OpenPdf,
    ReaderWindow,
    read_passage,
    read_pdf_file,
)
from modules.article_reader.passages import relevant_passages, split_text
from modules.article_reader.reading import (
    Answer,
    Exchange,
    Origin,
    PointKind,
    Problem,
    Reading,
    ReadingError,
    ReadingMode,
    ReadingPoint,
    SourceText,
)
from modules.article_reader.reading_view import MessageView, ReadingView, WaitingView
from shared import figure_explainer, pdf_answers, pdf_program
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.i18n.translator import translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.page_corner.page_corner import PageCorner
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.side_panel.ai_off_view import AiOffView
from shared.side_panel.side_panel import CONTENT_WIDTH_PX, SidePanel
from shared.text_selection.selection import Selection, SelectionAction
from shared.ui_theme.theme import THEMES, theme_manager
from shared.voice.audio_bar import AudioBar
from shared.voice.listening import Listening
from shared.voice.voice import Line
from tests._figure_ai import use_figure_ai
from tests._pdf_files import curve, sentence, signs, write_pdf
from tests._web_site import diagram_png, use_web_site

pytestmark = pytest.mark.usefixtures("qt_app")

ARTICLE = (
    "Le titre ACME a perdu −4,2 % ce matin. Le groupe annonce un chiffre d'affaires de\n"
    "1,8 milliard d'euros. Pour un analyste interrogé, la baisse est exagérée."
)


# ─── Citations ───


def test_a_quote_is_found_despite_layout_and_accents_and_shown_as_written() -> None:
    source = SourceText((ARTICLE,))
    quote, page, _ = source.find_quote("le groupe annonce un chiffre d’affaires de 1,8 milliard")
    assert quote == "Le groupe annonce un chiffre d'affaires de 1,8 milliard"
    assert page == 0


def test_a_quote_keeps_its_minus_sign() -> None:
    found = SourceText((ARTICLE,)).find_quote("4,2 % ce matin")
    assert found.quote == "−4,2 % ce matin."


@pytest.mark.parametrize("invented", ["ACME va être racheté par un concurrent", "ACME", ""])
def test_an_invented_or_tiny_quote_is_dropped(invented: str) -> None:
    assert SourceText((ARTICLE,)).find_quote(invented) == Origin("", 0)


MODEL = """Output at time t is given by
Y (t) = K(t)α [A(t)H(t)]1−α , 0 < α < 1, (1)
where K is capital and A is knowledge. Capital accumulates according to
K˙ (t) = sY (t) − δK(t), (2)
where s is the exogenous saving rate. Knowledge grows at a constant rate g:
A˙ (t) = gA(t). (3)
The ratio of physical capital to effective services is constant in the long run."""


@pytest.mark.parametrize(
    ("given", "written"),
    [
        (r"$Y(t) = K(t)^\alpha [A(t)H(t)]^{1-\alpha}$", "Y (t) = K(t)α [A(t)H(t)]1−α"),
        ("Y(t) = K(t)^{alpha}[A(t)H(t)]^{1-alpha}", "Y (t) = K(t)α [A(t)H(t)]1−α"),
        ("dotK(t) = sY(t) - deltaK(t)", "K˙ (t) = sY (t) − δK(t),"),
        (r"\dot{A}(t) = gA(t)", "A˙ (t) = gA(t)."),
        (
            "Capital accumulates according to dot{K}(t) = sY(t) - delta K(t)",
            "Capital accumulates according to K˙ (t) = sY (t) − δK(t),",
        ),
        (
            "The ratio of capital to effective services is constant in the long run",
            "The ratio of physical capital to effective services is constant in the long run.",
        ),
    ],
)
def test_a_quote_with_a_formula_is_found_and_shown_as_written(given: str, written: str) -> None:
    assert SourceText((MODEL,)).find_quote(given) == Origin(written, 0)


@pytest.mark.parametrize(
    "invented",
    [
        "L(t) = nL(t)",
        "C(t) = (1-s)Y(t)",
        "Knowledge is produced by researchers in a separate sector.",
        "The saving rate is equal to five percent in most countries.",
    ],
)
def test_a_close_search_never_accepts_an_invented_sentence(invented: str) -> None:
    assert SourceText((MODEL,)).find_quote(invented) == Origin("", 0)


REWRITTEN = (
    "The production function is:\n"
    "$Y(t) = K(t)^{α}[A(t)H(t)]^{1 − α}, 0 < α < 1$\n"
    "where $\\dot{K}(t) = \\frac{sY(t)}{L}$ is the change of capital."
)


@pytest.mark.parametrize(
    ("given", "written"),
    [
        (
            r"$Y(t)=K(t)^{\alpha}[A(t)H(t)]^{1-\alpha}$",
            "$Y(t) = K(t)^{α}[A(t)H(t)]^{1 − α}, 0 < α < 1$",
        ),
        (
            r"\frac{sY(t)}{L} is the change of capital",
            "$\\dot{K}(t) = \\frac{sY(t)}{L}$ is the change of capital.",
        ),
    ],
)
def test_a_quote_never_cuts_a_formula(given: str, written: str) -> None:
    assert SourceText((REWRITTEN,)).find_quote(given) == Origin(written, 0)


def test_a_quote_gives_its_page_number() -> None:
    source = SourceText(("Première page du rapport.", "", "La marge atteint 18 %."), numbered=True)
    assert source.find_quote("La marge atteint 18 %") == Origin("La marge atteint 18 %.", 3)


# ─── IA simulée ───


class FakeGroq:
    """Répond avec une liste préparée ; une exception de la liste est levée."""

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **request: Any) -> object:
        self.requests.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        content = answer if isinstance(answer, str) else json.dumps(answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class NoWait(Event):
    """Les pauses demandées par Groq passent aussitôt, mais sont notées."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float | None] = []

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(timeout)
        return self.is_set()


def _answer(*points: tuple[str, str, str], headline: str = "ACME baisse.") -> dict[str, Any]:
    keys = ("kind", "text", "quote")
    return {"headline": headline, "points": [dict(zip(keys, p, strict=True)) for p in points]}


def _status_error(kind: type[groq.APIStatusError], status: int, **headers: str) -> Exception:
    request = httpx.Request("POST", "https://groq.test")
    names = {name.replace("_", "-"): value for name, value in headers.items()}
    response = httpx.Response(status, headers=names, request=request)
    return kind("texte secret", response=response, body=None)


def _read(
    source: SourceText,
    *answers: object,
    mode: ReadingMode = ReadingMode.SUMMARY,
    cancelled: Event | None = None,
) -> tuple[Reading, FakeGroq, list[Progress]]:
    client = FakeGroq(*answers)
    progress: list[Progress] = []
    reading = GroqReader(cast(groq.Groq, client)).read(
        source,
        mode,
        language="fr",
        cancelled=cancelled or NoWait(),
        on_progress=progress.append,
    )
    return reading, client, progress


def test_a_short_text_is_summarized_in_one_request() -> None:
    answer = _answer(
        ("fait", "Le titre perd 4,2 %.", "Le titre ACME a perdu −4,2 % ce matin."),
        ("avis", "Un analyste juge la baisse exagérée.", "phrase inventée par l'IA"),
    )
    reading, client, _ = _read(SourceText((ARTICLE,)), answer)
    assert len(client.requests) == 1
    assert reading.headline == "ACME baisse."
    assert [p.kind for p in reading.points] == [PointKind.FACT, PointKind.OPINION]
    assert reading.points[0].quote == "Le titre ACME a perdu −4,2 % ce matin."
    assert reading.points[1].quote == ""


def test_formulas_are_asked_for_and_survive_the_trip() -> None:
    point = ("fait", "On a $\frac{K}{Y}$.", "Le titre ACME a perdu")
    reading, client, _ = _read(SourceText((ARTICLE,)), _answer(point, headline="Ici $\\alpha$."))
    assert "LaTeX entre deux signes $" in client.requests[0]["messages"][0]["content"]
    assert reading.headline == r"Ici $\alpha$."
    assert reading.points[0].text == r"On a $\frac{K}{Y}$."


def test_malformed_points_are_ignored() -> None:
    answer = _answer(("fait", "Bon point.", ""), ("rumeur", "Type inconnu.", ""), ("fait", " ", ""))
    answer["points"].append("pas un objet")
    reading, _, _ = _read(SourceText((ARTICLE,)), answer)
    assert [p.text for p in reading.points] == ["Bon point."]


@pytest.mark.parametrize("answer", ["pas du json", "[1, 2]", "", {"headline": "", "points": []}])
def test_an_unusable_answer_is_a_clear_failure(answer: object) -> None:
    with pytest.raises(ReadingError) as error:
        _read(SourceText((ARTICLE,)), answer)
    assert error.value.problem is Problem.FAILED


@pytest.mark.parametrize(
    ("failure", "problem"),
    [
        (_status_error(groq.AuthenticationError, 401), Problem.NO_KEY),
        (_status_error(groq.BadRequestError, 400), Problem.FAILED),
        (groq.APITimeoutError(httpx.Request("POST", "https://groq.test")), Problem.OFFLINE),
        (_status_error(groq.RateLimitError, 429, retry_after="3600"), Problem.LIMIT_REACHED),
        (_status_error(groq.RateLimitError, 429, retry_after="5"), Problem.LIMIT_REACHED),
    ],
)
def test_errors_are_explained_without_leaking_the_text(
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
    problem: Problem,
) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ReadingError) as error:
        _read(SourceText((ARTICLE,)), failure)
    assert error.value.problem is problem
    assert "secret" not in caplog.text
    assert "ACME" not in caplog.text


def test_a_short_pause_asked_by_groq_is_respected_then_resumed() -> None:
    pause = _status_error(groq.RateLimitError, 429, retry_after="12")
    cancelled = NoWait()
    reading, client, progress = _read(
        SourceText((ARTICLE,)),
        pause,
        _answer(("fait", "Un point.", "")),
        cancelled=cancelled,
    )
    assert cancelled.waits == [12.0]
    assert progress[0].wait_s == 12
    assert len(client.requests) == 2
    assert reading.points


def test_a_reading_survives_another_module_using_the_ai() -> None:
    """La place libérée est reprise par l'autre : il faut attendre plusieurs fois de suite."""
    pauses = [_status_error(groq.RateLimitError, 429, retry_after="30") for _ in range(5)]
    answer = _answer(("fait", "Un point.", ""))
    reading, client, _ = _read(SourceText((ARTICLE,)), *pauses, answer)
    assert len(client.requests) == 6
    assert reading.points


def test_an_answer_missed_by_the_ai_is_asked_once_more() -> None:
    missed = _status_error(groq.BadRequestError, 400)
    answer = _answer(("fait", "Un point.", ""))
    reading, client, _ = _read(SourceText((ARTICLE,)), missed, answer)
    assert len(client.requests) == 2
    assert reading.points


def test_a_cancelled_reading_sends_nothing() -> None:
    cancelled = NoWait()
    cancelled.set()
    client = FakeGroq(_answer())
    with pytest.raises(ReadingError) as error:
        GroqReader(cast(groq.Groq, client)).read(
            SourceText((ARTICLE,)),
            ReadingMode.SUMMARY,
            language="fr",
            cancelled=cancelled,
            on_progress=lambda _progress: None,
        )
    assert error.value.problem is Problem.CANCELLED
    assert client.requests == []


def _long_source(pages: int = 6) -> SourceText:
    filler = "Une phrase de remplissage assez banale. " * 200
    return SourceText(
        tuple(f"Chiffre clé numéro {n} du rapport. {filler}" for n in range(1, pages + 1)),
        numbered=True,
    )


def test_a_long_document_is_read_in_parts_then_reduced() -> None:
    source = _long_source()
    parts = list(split_text(source.text, groq_reader._CHUNK_CHARS))
    assert len(parts) > 2
    notes = [
        _answer(("fait", f"Note {i}.", f"Chiffre clé numéro {i} du rapport."))
        for i in range(1, len(parts) + 1)
    ]
    choice = {"headline": "Le rapport en bref.", "keep": [2, 1, 99, "x"]}
    reading, client, progress = _read(source, *notes, choice)
    assert reading.headline == "Le rapport en bref."
    assert [p.text for p in reading.points] == ["Note 1.", "Note 2."]
    assert [p.page for p in reading.points] == [1, 2]
    assert reading.complete and reading.is_sorted
    assert len(client.requests) == len(parts) + 1
    assert progress[-1] == Progress(len(parts) + 1, len(parts) + 1)


def test_the_parts_cover_the_whole_text_once() -> None:
    text = _long_source().text
    parts = list(split_text(text, groq_reader._CHUNK_CHARS))
    assert "".join(text[start:end] for start, end in parts) == text
    assert all(end - start <= groq_reader._CHUNK_CHARS for start, end in parts)


def test_the_daily_limit_keeps_what_was_read_and_says_so() -> None:
    limit = _status_error(groq.RateLimitError, 429, retry_after="7200")
    first = _answer(("fait", "Note 1.", ""))
    reading, _, _ = _read(_long_source(), first, limit)
    assert [p.text for p in reading.points] == ["Note 1."]
    assert not reading.complete
    assert reading.last_page == 2
    assert (reading.headline, reading.is_sorted) == ("ACME baisse.", False)


def test_the_daily_limit_at_the_last_step_gives_a_short_list_and_says_so() -> None:
    """Tout est lu, mais l'IA ne peut plus choisir : jusqu'à 90 points s'affichaient, sans titre."""
    source = _long_source(pages=40)
    parts = len(list(split_text(source.text, groq_reader._CHUNK_CHARS)))
    notes = [
        _answer(*(("fait", f"Partie {part}, point {n}.", "") for n in range(6)), headline=headline)
        for part, headline in enumerate(["", "Le début du rapport."] + ["Autre."] * (parts - 2))
    ]
    limit = _status_error(groq.RateLimitError, 429, retry_after="7200")
    reading, client, _ = _read(source, *notes, limit)
    assert len(client.requests) == parts + 1
    assert reading.complete and not reading.is_sorted
    # Le premier titre que l'IA a donné, en commençant par le début.
    assert reading.headline == "Le début du rapport."
    shown = [int(point.text.split()[1].rstrip(",")) for point in reading.points]
    assert len(shown) == groq_reader._MAX_UNSORTED_POINTS
    # Pris du début à la fin, dans l'ordre du document.
    assert shown == sorted(shown) and shown[0] == 0 and shown[-1] >= parts * 0.8


def test_a_huge_document_is_never_presented_as_fully_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(groq_reader, "_MAX_CHUNKS", 2)
    note = _answer(("fait", "Note.", ""))
    choice = {"headline": "Début du rapport.", "keep": [1]}
    reading, client, _ = _read(_long_source(), note, note, choice)
    assert len(client.requests) == 3
    assert not reading.complete
    assert reading.last_page > 0


def test_the_text_is_sent_as_data_with_the_right_language() -> None:
    _, client, _ = _read(
        SourceText((ARTICLE,)),
        _answer(("mot", "Marge : bénéfice.", "")),
        mode=ReadingMode.EXPLANATION,
    )
    system, user = client.requests[0]["messages"]
    assert ARTICLE not in system["content"]
    assert user == {"role": "user", "content": ARTICLE}
    assert "Réponds en français." in system["content"]


# ─── Fichiers PDF ───


def test_a_pdf_file_is_read_page_by_page(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "Rapport été.pdf",
        sentence("Première page du rapport annuel du groupe."),
        sentence("La marge : 18 %."),
    )
    source = read_pdf_file(path, Event())
    assert source.find_quote("La marge : 18 %.")[1] == 2


@pytest.mark.parametrize(
    ("content", "problem"), [(None, Problem.SCANNED), (b"pas un pdf", Problem.UNREADABLE)]
)
def test_an_unreadable_pdf_is_explained(
    tmp_path: Path, content: bytes | None, problem: Problem
) -> None:
    path = tmp_path / "document.pdf"
    if content is None:
        write_pdf(path, "")
    else:
        path.write_bytes(content)
    with pytest.raises(ReadingError) as error:
        read_pdf_file(path, Event())
    assert error.value.problem is problem


@pytest.mark.parametrize("problem", PdfProblem)
def test_each_reason_not_to_read_a_pdf_has_its_own_words(
    monkeypatch: pytest.MonkeyPatch, problem: PdfProblem
) -> None:
    def run(*_: object) -> bytes:
        raise PdfError(problem)

    monkeypatch.setattr(pdf_program, "_run", run)
    with pytest.raises(ReadingError) as error:
        read_pdf_file(Path("cours.pdf"), Event())
    assert error.value.problem.value == problem.value
    assert error.value.problem in reading_view._PROBLEM_MESSAGES


def test_a_whole_book_is_read(tmp_path: Path) -> None:
    """Un cours s'arrête à trois cents pages."""
    path = write_pdf(tmp_path / "livre.pdf", *[sentence("The Solow model explains it.")] * 301)
    assert len(read_pdf_file(path, Event()).pages) == 301
    assert len(pdf_program.read_pdf_safely(path)) == 300


def test_a_browser_address_gives_the_local_file_only(tmp_path: Path) -> None:
    path = tmp_path / "Rapport été 2026.pdf"
    path.write_bytes(b"%PDF")
    if path.drive:
        assert open_pdf._local_path(path.as_uri()) == path
    for address in (
        "https://example.test/rapport.pdf",
        "file://serveur/partage/rapport.pdf",
        "file:///C:/Users/absent/rapport.pdf",
        "file:///C:/Windows/win.ini",
        "",
    ):
        assert open_pdf._local_path(address) is None


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Rapport annuel.pdf - Adobe Acrobat Reader (64-bit)", "Rapport annuel.pdf"),
        ("*Notes.PDF - Lecteur", "Notes.PDF"),
        ("Adobe Acrobat Reader (64-bit)", ""),
    ],
)
def test_the_file_name_comes_from_the_window_title(title: str, name: str) -> None:
    assert open_pdf._pdf_name(title) == name


def test_a_recent_shortcut_leads_to_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "Microsoft/Windows/Recent"
    folder.mkdir(parents=True)
    path = tmp_path / "Rapport.pdf"
    path.write_bytes(b"%PDF")
    opened: list[str] = []
    for name in ("Rapport.lnk", "Rapport (2).lnk", "Paie secrète.lnk"):
        (folder / name).touch()

    def _target(link: str) -> Path:
        opened.append(Path(link).name)
        return path if Path(link).name == "Rapport.lnk" else tmp_path / "Rapport.docx"

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(open_pdf, "_link_target", _target)
    assert open_pdf._recent_file("Rapport.pdf") == path
    assert open_pdf._recent_file("Autre.pdf") is None
    assert "Paie secrète.lnk" not in opened


@pytest.mark.skipif(platform.system() != "Windows", reason="raccourcis Windows")
def test_a_real_windows_shortcut_is_followed(tmp_path: Path) -> None:
    import pythoncom
    from win32com.shell import shell

    link = tmp_path / "Rapport été.lnk"
    pythoncom.CoInitialize()
    shortcut = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    shortcut.SetPath(str(tmp_path / "Rapport été.pdf"))
    shortcut.QueryInterface(pythoncom.IID_IPersistFile).Save(str(link), 0)
    assert open_pdf._link_target(str(link)).name == "Rapport été.pdf"


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_other_systems_find_no_pdf(system: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: system)
    windows = open_pdf.pdf_windows()
    assert windows.foreground() is None
    assert windows.find_pdf(PDF_WINDOW) is None


# ─── Bouton des PDF ───


PDF_WINDOW = ReaderWindow(7, "Rapport.pdf - Acrobat", (0, 0, 800, 600))


class FakeWindows:
    def __init__(self, pdf: OpenPdf | None = None) -> None:
        self.window: ReaderWindow | None = PDF_WINDOW
        self.pdf = pdf
        self.searches = 0
        self.text = "Texte complet du PDF affiché."

    def foreground(self) -> ReaderWindow | None:
        return self.window

    def find_pdf(self, window: ReaderWindow) -> OpenPdf | None:
        self.searches += 1
        return self.pdf if window == PDF_WINDOW else None

    def read_text(self, pdf: OpenPdf, cancelled: Event) -> str:
        del pdf, cancelled
        return self.text


class FakeArticles:
    """Article affiché dans le navigateur, `None` si la page n'en est pas un."""

    def __init__(self, article: OpenArticle | None = None) -> None:
        self.article = article
        self.source = SourceText(("Texte complet de l'article affiché.",))
        self.problem: Problem | None = None
        self.reads = 0

    def find(self, window: ReaderWindow) -> OpenArticle | None:
        return self.article if window == PDF_WINDOW else None

    def read(self, article: OpenArticle) -> SourceText:
        assert article == self.article
        self.reads += 1
        if self.problem is not None:
            raise ReadingError(self.problem)
        return self.source


class ManualExecutor(Executor):
    """Exécute le travail quand le test le demande."""

    def __init__(self, *, immediate: bool = False) -> None:
        self.immediate = immediate
        self.pending: list[Callable[[], None]] = []

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        future: Future[Any] = Future()

        def _run() -> None:
            try:
                future.set_result(fn(*args, **kwargs))
            except Exception as error:
                future.set_exception(error)

        if self.immediate:
            _run()
        else:
            self.pending.append(_run)
        return future

    def run_all(self) -> None:
        while self.pending:
            self.pending.pop(0)()


def test_the_watcher_reports_a_pdf_then_its_disappearance() -> None:
    windows = FakeWindows(OpenPdf(7, address="https://example.test/a.pdf"))
    watcher = DocumentWatcher(windows.foreground, windows.find_pdf, ManualExecutor(immediate=True))
    events: list[str] = []
    watcher.found.connect(lambda _pdf, window: events.append(f"trouvé {window.area[2]}"))
    watcher.lost.connect(lambda: events.append("perdu"))
    watcher.poll()
    watcher.poll()
    windows.window = ReaderWindow(7, PDF_WINDOW.title, (0, 0, 500, 600))
    watcher.poll()
    windows.window = ReaderWindow(7, "Autre onglet", (0, 0, 500, 600))
    watcher.poll()
    assert events == ["trouvé 800", "trouvé 500", "perdu"]


def test_an_ordinary_window_is_searched_less_and_less() -> None:
    """Un article peut attendre derrière une demande de cookies, sans fatiguer le navigateur."""
    windows = FakeWindows(None)
    watcher = DocumentWatcher(windows.foreground, windows.find_pdf, ManualExecutor(immediate=True))
    searches = []
    for _ in range(3000):
        watcher.poll()
        searches.append(windows.searches)
    first_seconds, first_minute, half_an_hour = searches[4], searches[85], searches[-1]
    assert first_seconds >= 4
    assert first_minute <= 14
    # Encore cherché, mais au plus une fois par minute.
    assert first_minute + 20 < half_an_hour < first_minute + 40


def test_a_late_answer_about_another_tab_is_ignored() -> None:
    windows, executor = FakeWindows(OpenPdf(7)), ManualExecutor()
    watcher = DocumentWatcher(windows.foreground, windows.find_pdf, executor)
    found: list[object] = []
    watcher.found.connect(lambda pdf, _window: found.append(pdf))
    watcher.poll()
    windows.window = ReaderWindow(7, "Autre onglet", PDF_WINDOW.area)
    watcher.poll()
    executor.run_all()
    assert found == []


# ─── Enchaînement ───


class FakeAssistant:
    def __init__(self) -> None:
        self.actions: dict[str, SelectionAction] = {}

    def add_action(self, action: SelectionAction) -> None:
        self.actions[action.label] = action

    def remove_action(self, action: SelectionAction) -> None:
        del self.actions[action.label]


class FakeTextReader:
    def __init__(self) -> None:
        self.received: list[tuple[str, ReadingMode]] = []
        self.cancelled: list[Event] = []
        self.problem: Problem | None = None
        self.asked: list[tuple[str, tuple[Exchange, ...]]] = []
        self.reply = Answer("Une réponse simple.")

    def answer(
        self,
        source: SourceText,
        reading: Reading,
        history: Sequence[Exchange],
        question: str,
        *,
        cancelled: Event,
        on_pause: Callable[[int], None],
    ) -> Answer:
        del source, reading
        self.asked.append((question, tuple(history)))
        self.cancelled.append(cancelled)
        on_pause(12)
        if self.problem is not None:
            raise ReadingError(self.problem)
        return self.reply

    def read(
        self,
        source: SourceText,
        mode: ReadingMode,
        *,
        language: str,
        cancelled: Event,
        on_progress: Callable[[Progress], None],
    ) -> Reading:
        del language
        self.received.append((source.text, mode))
        self.cancelled.append(cancelled)
        on_progress(Progress(1, 3))
        if self.problem is not None:
            raise ReadingError(self.problem)
        return Reading(f"Résumé de : {source.text}", ())


class FakeCopier:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def copy(self, on_done: Callable[[str], None]) -> None:
        self.calls += 1
        on_done(self.text)


class SilentSpeaker:
    def say(self, line: Line, language: str, cancelled: Event) -> bytes:
        del line, language, cancelled
        return b""


class Bench:
    def __init__(
        self,
        tmp_path: Path,
        *,
        consent: bool = True,
        pdf: OpenPdf | None = None,
        article: OpenArticle | None = None,
    ) -> None:
        self.assistant = FakeAssistant()
        self.consents = ConsentManager(SqliteConsentRepository(tmp_path / "consents.db"))
        if consent:
            self.consents.set_consent(ConsentFeature.CLOUD_READING, granted=True)
        self.ai = FakeTextReader()
        self.windows = FakeWindows(pdf)
        self.articles = FakeArticles(article)
        self.copier = FakeCopier("Tout le document copié d'un coup.")
        self.executor = ManualExecutor()
        self.settings = SettingsStore(tmp_path / "settings.json")
        self.has_voice = True
        self.listened: list[Listening] = []
        self.corner = PageCorner()
        self.module = ArticleReader(
            self.settings,
            self.assistant,  # type: ignore[arg-type]
            self.consents,
            self.corner,
            make_reader=lambda: self.ai,
            windows=self.windows,
            articles=self.articles,
            copier=self.copier,  # type: ignore[arg-type]
            reading_executor=self.executor,
            window_executor=ManualExecutor(immediate=True),
            notebook=Notebook(tmp_path / "notes.db", now=lambda: datetime(2026, 12, 24, 21, 5)),
            listen_to=self._listen_to,
        )
        self.module.start()

    def _listen_to(self, reading: Reading) -> Listening | None:
        if not self.has_voice:
            return None
        speaker = SilentSpeaker()
        self.listened.append(
            Listening(
                (Line(reading.headline),), reading.language, speaker, executor=ManualExecutor()
            )
        )
        return self.listened[-1]

    def select(self, text: str, label: str = "Résumer") -> None:
        self.assistant.actions[label].handler(Selection(text))

    def view(self, kind: type[Any]) -> Any:
        views = self.module.panel.findChildren(kind)
        return views[-1] if views else None

    def texts(self) -> str:
        labels = self.module.panel.findChildren(QLabel)
        return " | ".join(label.text() for label in labels)

    def click(self, text: str) -> None:
        buttons = self.module.panel.findChildren(QPushButton)
        next(b for b in buttons if b.text() == text).click()


@pytest.fixture
def make_bench(tmp_path: Path) -> Iterator[Callable[..., Bench]]:
    benches: list[Bench] = []

    def _make(**options: Any) -> Bench:
        benches.append(Bench(tmp_path, **options))
        return benches[-1]

    yield _make
    for bench in benches:
        bench.module.stop()


def test_a_selection_is_read_and_shown(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.select("Un passage", "Expliquer")
    assert bench.view(WaitingView) is not None
    bench.executor.run_all()
    assert bench.ai.received == [("Un passage", ReadingMode.EXPLANATION)]
    assert "Résumé de : Un passage" in bench.texts()
    assert "Seuls le texte sélectionné et tes questions sont envoyés à l'IA." in bench.texts()


def test_without_consent_the_panel_only_points_to_the_settings(
    make_bench: Callable[..., Bench],
) -> None:
    """L'accord se donne dans Iris, jamais dans le panneau."""
    bench = make_bench(consent=False)
    asked: list[bool] = []
    bench.module.settings_requested.connect(lambda: asked.append(True))
    bench.select("Un passage")
    bench.executor.run_all()
    assert bench.view(AiOffView) is not None
    assert bench.ai.received == []

    bench.click("Ouvrir les réglages")
    assert asked == [True]
    assert not bench.module.panel.isVisible()
    assert not bench.consents.is_granted(ConsentFeature.CLOUD_READING)

    bench.module.set_ai_consent(True)
    bench.select("Un passage")
    bench.executor.run_all()
    assert len(bench.ai.received) == 1


def test_withdrawing_the_agreement_stops_a_reading_in_progress(
    make_bench: Callable[..., Bench],
) -> None:
    """Un long PDF part en plusieurs fois : la suite ne doit plus partir."""
    bench = make_bench()
    bench.select("Un passage")
    bench.module.set_ai_consent(False)
    assert not bench.module.ai_consent_granted
    assert bench.module._cancelled.is_set()
    assert not bench.module.panel.isVisible()
    bench.executor.run_all()
    assert not bench.module.panel.isVisible()
    bench.select("Un autre passage")
    assert bench.view(AiOffView) is not None


def test_switched_off_the_module_leaves_nothing_on_screen(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(pdf=OpenPdf(7))
    bench.module.watcher.poll()
    assert bench.corner.pill.isVisible()
    bench.select("Un passage")
    # Le panneau est de ce côté de l'écran : il prend la place de la pastille.
    assert not bench.corner.pill.isVisible()
    bench.module.set_enabled(False)
    assert bench.module.status is ModuleStatus.PAUSED
    assert bench.assistant.actions == {}
    assert not bench.corner.pill.isVisible()
    assert not bench.module.panel.isVisible()
    assert not bench.module.watcher._timer.isActive()
    bench.executor.run_all()
    assert not bench.module.panel.isVisible()


def test_switched_on_again_the_module_works_as_before(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(pdf=OpenPdf(7))
    _choose_on_page(bench, "Masquer")
    bench.module.set_enabled(False)
    bench.module.set_enabled(True)
    bench.module.set_enabled(True)
    assert bench.module.status is ModuleStatus.RUNNING
    assert list(bench.assistant.actions) == ["Résumer", "Expliquer"]
    bench.select("Un passage")
    bench.executor.run_all()
    assert "Résumé de : Un passage" in bench.texts()
    bench.module.panel.dismiss()
    # Rallumer le module fait aussi revenir une pastille masquée.
    bench.module.watcher.poll()
    assert bench.corner.pill.isVisible()


def test_the_choice_to_switch_off_survives_a_restart(make_bench: Callable[..., Bench]) -> None:
    first = make_bench()
    first.module.set_enabled(False)
    second = make_bench()
    assert second.module.status is ModuleStatus.PAUSED
    assert second.assistant.actions == {}
    second.module.set_enabled(True)
    assert make_bench().module.status is ModuleStatus.RUNNING


def test_quitting_does_not_switch_the_module_off_for_good(make_bench: Callable[..., Bench]) -> None:
    make_bench().module.stop()
    assert make_bench().module.status is ModuleStatus.RUNNING


def test_opening_a_panel_closes_the_one_of_another_module(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.select("Un passage")
    other = SidePanel("Writing Coach")
    other.set_content(QLabel("Une faute"))
    other.open_on()
    assert other.isVisible()
    assert not bench.module.panel.isVisible()
    assert bench.module._cancelled.is_set()
    bench.select("Un passage")
    assert bench.module.panel.isVisible()
    assert not other.isVisible()


def test_focus_guard_can_name_the_panel(make_bench: Callable[..., Bench]) -> None:
    """Sans titre, écrire une question passerait pour une application inconnue."""
    bench = make_bench()
    bench.select("Un passage")
    assert bench.module.panel.windowTitle() == "Iris — Aide à la lecture"


def test_only_the_last_request_is_shown(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.select("Premier")
    bench.select("Second")
    bench.executor.run_all()
    assert bench.ai.cancelled[0].is_set()
    assert not bench.ai.cancelled[1].is_set()
    assert "Second" in bench.texts()
    assert "Premier" not in bench.texts()


def test_closing_the_panel_cancels_the_reading(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.select("Un passage")
    bench.module.panel.dismiss()
    bench.executor.run_all()
    assert bench.ai.cancelled[0].is_set()
    assert not bench.module.panel.isVisible()


def test_a_failure_can_be_retried(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.ai.problem = Problem.OFFLINE
    bench.select("Un passage")
    bench.executor.run_all()
    assert bench.view(MessageView) is not None
    bench.ai.problem = None
    bench.click("Réessayer")
    bench.executor.run_all()
    assert "Résumé de : Un passage" in bench.texts()


def test_retry_is_only_offered_when_it_can_help() -> None:
    offered = {p for p in Problem if MessageView(p, lambda: None).findChildren(QPushButton)}
    assert set(Problem) - offered == {Problem.SCANNED, Problem.PROTECTED, Problem.NO_READER}


def _choose_on_page(bench: Bench, label: str) -> None:
    _open_card(bench)
    _choose_on_card(bench, label)


def _figure_pdf(tmp_path: Path, figures: int = 1) -> Path:
    """Une page de texte, puis des pages qui portent chacune une courbe."""
    curves = [f"{sentence('La croissance')}\n{curve(end=190 - 15 * n)}" for n in range(figures)]
    return write_pdf(tmp_path / "Cours.pdf", sentence("Première page du cours."), *curves)


def test_the_figures_of_a_pdf_are_read_with_its_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = use_figure_ai(monkeypatch)
    source = read_pdf_file(_figure_pdf(tmp_path), Event())
    assert ai.asked == [[2]]
    assert source.pages[1] == "La croissance\n⟦Schéma : La courbe 2 monte puis redescend.⟧"
    # L'explication d'un schéma vient de l'IA : jamais montrée comme une phrase du document.
    assert source.find_quote("La courbe 2 monte puis redescend.") == Origin("", 2, True)
    first = Origin("Première page du cours.", 1)
    assert source.find_quote("Première page du cours.") == first


def test_nothing_of_a_pdf_leaves_if_the_agreement_is_withdrawn_while_its_figures_are_drawn(
    make_bench: Callable[..., Bench], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch)
    client = FakeGroq(_answer())
    bench = make_bench(pdf=OpenPdf(7, path=_figure_pdf(tmp_path)))
    bench.module._make_reader = lambda: GroqReader(cast(groq.Groq, client))
    draw = pdf_answers.draw_figure

    def draw_slowly(*figure: Any) -> QImage:
        bench.module.set_ai_consent(False)
        return draw(*figure)

    monkeypatch.setattr(pdf_answers, "draw_figure", draw_slowly)
    _choose_on_page(bench, "Résumer")
    assert not bench.module.ai_consent_granted
    assert (figures.asked, client.requests) == ([], [])


def test_without_the_ai_of_the_figures_the_text_is_still_read(tmp_path: Path) -> None:
    source = read_pdf_file(_figure_pdf(tmp_path), Event())
    assert source.pages == ("Première page du cours.", "La croissance")
    assert source.figure_counts == (1, 0)


@pytest.mark.parametrize(
    ("question", "asked"),
    [("Explique la page {}", 1), ("Que montre la courbe ?", 2), ("Qui a écrit ?", 0)],
)
def test_a_question_looks_at_the_figures_it_is_about(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str, asked: int
) -> None:
    ai = use_figure_ai(monkeypatch)
    source = read_pdf_file(_figure_pdf(tmp_path, 8), Event())
    [first] = ai.asked
    assert (len(first), source.figure_counts) == (6, (8, 6))
    left = sorted({*range(2, 10)} - {*first})
    note = f"La courbe {left[0]} monte puis redescend."
    answer, client = _ask(source, _reply("Elle monte.", note), question=question.format(left[0]))
    assert ai.asked[1:] == ([left[:asked]] if asked else [])
    assert (note in client.requests[0]["messages"][1]["content"]) == bool(asked)
    if asked:
        assert (answer.quote, answer.page, answer.in_text) == ("", left[0], True)
        assert answer.from_figure


def test_the_panel_says_what_was_not_looked_at() -> None:
    for seen, expected in ((0, "n'a pas pu regarder"), (6, "a regardé 6 des 35"), (35, "")):
        view = ReadingView(Reading("Titre", (), figures=35, figures_seen=seen))
        notices = [
            text for label in view.findChildren(QLabel) if "schéma" in (text := label.text())
        ]
        assert len(notices) == bool(expected)
        assert expected in "".join(notices)
    view = ReadingView(Reading("Titre", (), figures_missing=True))
    assert any("Expliquer une image" in label.text() for label in view.findChildren(QLabel))


def test_the_panel_says_when_the_ai_could_not_sort_the_points() -> None:
    def text(reading: Reading) -> str:
        return " | ".join(label.text() for label in ReadingView(reading).findChildren(QLabel))

    point = ReadingPoint(PointKind.FACT, "Un point.")
    unsorted = Reading("Titre", (point,), is_sorted=False)
    assert "n'a plus de demandes pour aujourd'hui" in text(unsorted)
    assert "n'a plus de demandes" not in text(Reading("Titre", (point,)))
    translator.set_language("en")
    try:
        assert "no requests left for today" in text(unsorted)
    finally:
        translator.set_language("fr")


def test_a_point_taken_from_a_figure_says_so() -> None:
    for page, expected in ((4, "D'après un schéma de la page 4"), (0, "D'après une image")):
        point = ReadingPoint(PointKind.FACT, "Elle monte.", page=page, from_figure=True)
        view = ReadingView(Reading("Titre", (point,)))
        view.rows[0].toggle()
        assert expected in view.rows[0].quote.text()


def _open_card(bench: Bench) -> None:
    bench.module.watcher.poll()
    assert bench.corner.pill.isVisible()
    bench.corner.pill.clicked.emit()
    assert not bench.corner.pill.isVisible()


def _choose_on_card(bench: Bench, label: str) -> None:
    buttons = bench.corner.card.findChildren(QPushButton)
    next(b for b in buttons if b.text() == label).click()
    bench.executor.run_all()


def test_a_local_pdf_is_read_from_its_file(
    make_bench: Callable[..., Bench], tmp_path: Path
) -> None:
    path = write_pdf(tmp_path / "Rapport.pdf", sentence("Première page du rapport annuel."))
    bench = make_bench(pdf=OpenPdf(7, path=path))
    _choose_on_page(bench, "Résumer")
    assert bench.ai.received[0][0].startswith("Première page")
    footer = "Le texte et les images du PDF, et tes questions, sont envoyés à l'IA."
    assert footer in bench.texts()
    assert bench.copier.calls == 0


def _course(path: Path) -> str:
    """Cours où `Y(t) = K(t)/L` est rangé en désordre. Renvoie ce qu'on y copie."""
    formula = signs(
        *(("(", 59, 650), (")", 67, 650), ("(", 113, 658), (")", 121, 658), ("=", 80, 650)),
        *(("Y", 50, 650), ("t", 63, 650), ("K", 104, 658), ("t", 117, 658), ("L", 112, 640)),
    )
    bar = "100 652 28 0.8 re f"
    write_pdf(path, "\n".join([sentence("The output is given by:"), formula, bar]))
    document = QPdfDocument()
    document.load(str(path))
    return document.getAllText(0).text()


def test_a_formula_selected_in_an_open_pdf_is_read_in_order(
    make_bench: Callable[..., Bench], tmp_path: Path
) -> None:
    path = tmp_path / "Cours.pdf"
    copied = _course(path)
    bench = make_bench(pdf=OpenPdf(7, path=path))
    bench.module.watcher.poll()
    bench.select(copied)
    bench.executor.run_all()
    assert r"$Y(t) = \frac{K(t)}{L}$" in bench.ai.received[0][0]


def test_a_trapped_pdf_leaves_the_selected_text_as_it_was_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied = _course(tmp_path / "Cours.pdf")
    monkeypatch.setattr(pdf_program, "_run", lambda *_: b"")
    assert read_passage(copied, tmp_path / "Cours.pdf") == read_passage(copied)


_WEB_PDF = "https://example.test/a.pdf"


@pytest.mark.parametrize("way", ["file", "site", "selection"])
def test_closing_the_panel_stops_the_reading_of_the_pdf(
    make_bench: Callable[..., Bench], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    """Et le navigateur n'est pas relu à la place."""
    path = tmp_path / "Cours.pdf"
    copied = _course(path)
    use_web_site(monkeypatch, {_WEB_PDF: path.read_bytes()})
    pdf = OpenPdf(7, address=_WEB_PDF) if way == "site" else OpenPdf(7, path=path)
    bench = make_bench(pdf=pdf)
    stopped: list[bool] = []

    def run(_question: bytes, cancelled: Event, _longest_s: float) -> bytes:
        bench.module.panel.dismiss()
        stopped.append(cancelled.is_set())
        raise PdfError(PdfProblem.UNREADABLE)

    monkeypatch.setattr(pdf_program, "_run", run)
    monkeypatch.setattr(bench.windows, "read_text", lambda *_: pytest.fail("navigateur relu"))
    if way == "selection":
        bench.module.watcher.poll()
        bench.select(copied)
        bench.executor.run_all()
    else:
        _choose_on_page(bench, "Résumer")
    assert stopped == [True]
    assert bench.ai.received == []
    assert not bench.module.panel.isVisible()


def test_a_web_pdf_is_read_like_a_file(
    make_bench: Callable[..., Bench], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = use_figure_ai(monkeypatch)
    use_web_site(monkeypatch, {_WEB_PDF: _figure_pdf(tmp_path).read_bytes()})
    bench = make_bench(pdf=OpenPdf(7, address=_WEB_PDF))
    _choose_on_page(bench, "Expliquer")
    [(text, mode)] = bench.ai.received
    assert mode is ReadingMode.EXPLANATION and ai.asked == [[2]]
    assert text.startswith("Première page du cours.") and "⟦Schéma : La courbe 2" in text
    assert "ne donne pas ses images" not in bench.texts()


def test_a_web_pdf_behind_a_password_is_read_from_the_browser(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench(pdf=OpenPdf(7, address=_WEB_PDF))
    _choose_on_page(bench, "Expliquer")
    assert bench.ai.received == [(bench.windows.text, ReadingMode.EXPLANATION)]
    assert "Ce site ne donne pas ses images à Iris" in bench.texts()
    assert bench.copier.calls == 0


def test_a_web_pdf_iris_cannot_open_is_read_from_the_browser(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_web_site(monkeypatch, {_WEB_PDF: b"%PDF-1.7 mais la suite est coupee"})
    bench = make_bench(pdf=OpenPdf(7, address=_WEB_PDF))
    _choose_on_page(bench, "Résumer")
    assert bench.ai.received == [(bench.windows.text, ReadingMode.SUMMARY)]


def test_a_pdf_without_known_file_is_copied(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(pdf=OpenPdf(7))
    _choose_on_page(bench, "Résumer")
    assert bench.copier.calls == 1
    assert bench.ai.received[0][0] == bench.copier.text


def test_nothing_is_copied_from_another_window(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(pdf=OpenPdf(7))
    _open_card(bench)
    bench.windows.window = ReaderWindow(8, "Messagerie", PDF_WINDOW.area)
    _choose_on_card(bench, "Résumer")
    assert bench.copier.calls == 0
    assert bench.view(MessageView) is not None


def test_a_hidden_pill_stays_hidden_for_this_pdf(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(pdf=OpenPdf(7))
    _choose_on_page(bench, "Masquer")
    assert not bench.corner.pill.isVisible()
    bench.windows.window = None
    bench.module.watcher.poll()
    bench.windows.window = PDF_WINDOW
    bench.module.watcher.poll()
    assert not bench.corner.pill.isVisible()
    assert bench.ai.received == []


# ─── Article web ───


WEB_ARTICLE = OpenArticle(7, "Le loup revient", "https://journal.test/2026/le-loup-revient")


def test_an_article_is_read_without_selecting_anything(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench(article=WEB_ARTICLE)
    bench.module.watcher.poll()
    assert bench.articles.reads == 0
    _choose_on_page(bench, "Résumer")
    assert bench.ai.received == [("Texte complet de l'article affiché.", ReadingMode.SUMMARY)]
    footer = "Le texte et les images de l'article, et tes questions, sont envoyés à l'IA."
    assert footer in bench.texts()
    # Ce faux site refuse tout.
    assert "Ce site ne donne pas ses images à Iris" in bench.texts()
    assert "le début de cet article" not in bench.texts()
    assert bench.copier.calls == 0


def test_the_diagrams_of_an_article_are_read_with_its_text(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_figure_ai(monkeypatch)
    image = "https://journal.test/carte.png"
    html = b'<article><img src="/carte.png"></article>'
    requests = use_web_site(monkeypatch, {WEB_ARTICLE.address: html, image: diagram_png()})
    bench = make_bench(article=WEB_ARTICLE)
    for label in ("Résumer", "Expliquer"):
        _choose_on_page(bench, label)
        bench.module.panel.dismiss()
    note = "⟦Schéma : La courbe 1 monte puis redescend.⟧"
    expected = f"Texte complet de l'article affiché.\n{note}"
    assert [text for text, _ in bench.ai.received] == [expected, expected]
    # La page n'est demandée qu'une fois à son site.
    assert len(requests) == 2


def test_an_article_is_not_read_before_the_agreement(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = use_web_site(monkeypatch, {})
    bench = make_bench(consent=False, article=WEB_ARTICLE)
    _choose_on_page(bench, "Expliquer")
    assert bench.view(AiOffView) is not None
    assert (bench.articles.reads, requests, bench.ai.received) == (0, [], [])


def test_the_beginning_of_an_article_is_never_shown_as_the_whole(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench(article=WEB_ARTICLE)
    bench.articles.source = SourceText(("Début de l'article.",), is_excerpt=True)
    _choose_on_page(bench, "Résumer")
    assert "Le site ne montre que le début de cet article" in bench.texts()
    bench.click("Garder dans mes notes")
    (note,) = bench.module.notes
    assert note.source == WEB_ARTICLE.title
    bench.module.open_note(note.id)
    assert "Le site ne montre que le début de cet article" in bench.texts()


def test_an_article_left_in_the_meantime_is_not_replaced_by_another(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench(article=WEB_ARTICLE)
    bench.articles.problem = Problem.PAGE_LEFT
    _choose_on_page(bench, "Résumer")
    assert "L'article n'est plus affiché" in bench.texts()
    assert bench.ai.received == []
    bench.articles.problem = None
    bench.click("Réessayer")
    bench.executor.run_all()
    assert len(bench.ai.received) == 1


def test_a_page_that_is_a_pdf_is_never_taken_for_an_article(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench(pdf=OpenPdf(7, address="https://example.test/a.pdf"), article=WEB_ARTICLE)
    _choose_on_page(bench, "Résumer")
    assert bench.articles.reads == 0
    assert bench.ai.received[0][0] == bench.windows.text


# ─── Image entourée ───


def _describe(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any] | AiError) -> list[bytes]:
    """Fait répondre l'IA des images. Renvoie celles qu'elle a reçues."""
    received: list[bytes] = []

    def ask(*_: object, pictures: Sequence[bytes], **__: object) -> dict[str, Any]:
        received.extend(pictures)
        if isinstance(answer, AiError):
            raise answer
        return answer

    monkeypatch.setattr(figure_explainer, "ask_ai", ask)
    return received


def _circle_an_image(bench: Bench) -> None:
    bench.module._zone_picker.picked.emit(QImage(300, 200, QImage.Format.Format_RGB32))
    bench.executor.run_all()


def test_a_circled_image_is_explained(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    received = _describe(monkeypatch, {"sentences": ["Une cellule", "⟦et son noyau."]})
    bench = make_bench()
    _circle_an_image(bench)
    assert [QImage.fromData(jpeg).width() for jpeg in received] == [300]
    assert bench.ai.received == [
        ("⟦Schéma : Une cellule et son noyau.⟧", ReadingMode.EXPLANATION),
    ]
    assert "L'image entourée et tes questions sont envoyées à l'IA." in bench.texts()


def test_a_circled_image_stays_here_if_the_agreement_is_withdrawn_before_its_turn(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux lectures en cours font attendre la suivante : l'image partait quand même, à son tour."""
    received = _describe(monkeypatch, {"sentences": ["Une cellule."]})
    bench = make_bench()
    bench.module._zone_picker.picked.emit(QImage(300, 200, QImage.Format.Format_RGB32))
    bench.module.set_ai_consent(False)
    bench.executor.run_all()
    assert received == []
    assert not bench.module.panel.isVisible()


def test_an_image_that_teaches_nothing_gives_one_sentence_and_no_point(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    _describe(monkeypatch, {"kind": "decor", "sentences": ["Un œil entouré d'icônes."]})
    bench = make_bench()
    _circle_an_image(bench)
    # Aucune seconde demande à l'IA.
    assert bench.ai.received == []
    assert "Un œil entouré d'icônes. C'est une image d'illustration" in bench.texts()
    assert "Clique sur un point" not in bench.texts()
    # Il peut quand même poser une question dessus.
    assert bench.module.chat._conversation is not None
    assert bench.module.chat._conversation.source.text == "⟦Schéma : Un œil entouré d'icônes.⟧"


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (AiError(AiProblem.OFFLINE), "connexion"),
        (AiError(AiProblem.LIMIT_REACHED), "limite"),
        ({"sentences": [" "]}, "pas donné de réponse"),
        ({}, "pas donné de réponse"),
    ],
)
def test_an_image_the_ai_cannot_explain(
    make_bench: Callable[..., Bench],
    monkeypatch: pytest.MonkeyPatch,
    answer: dict[str, Any] | AiError,
    message: str,
) -> None:
    _describe(monkeypatch, answer)
    bench = make_bench()
    _circle_an_image(bench)
    assert bench.ai.received == []
    assert message in bench.texts()


def test_the_card_of_a_page_lets_the_user_circle_an_image(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[bool] = []
    bench = make_bench(article=WEB_ARTICLE)
    monkeypatch.setattr(bench.module._zone_picker, "start", lambda: started.append(True))
    _choose_on_page(bench, "Expliquer une image")
    assert started == [True]
    assert not bench.corner.card.isVisible() and not bench.module.panel.isVisible()


@pytest.mark.parametrize("is_allowed", [True, False])
def test_no_picture_is_taken_when_the_module_or_its_ai_is_off(
    make_bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch, is_allowed: bool
) -> None:
    started: list[bool] = []
    bench = make_bench(consent=is_allowed)
    if is_allowed:
        bench.module.set_enabled(False)
    monkeypatch.setattr(bench.module._zone_picker, "start", lambda: started.append(True))
    asked: list[bool] = []
    bench.module.settings_requested.connect(lambda: asked.append(True))
    bench.module.show_picture()
    assert (started, asked) == ([], [True])


# ─── Questions ───


QUESTION = "Pourquoi le titre baisse ?"


def _ask(
    source: SourceText,
    *answers: object,
    question: str = QUESTION,
    history: Sequence[Exchange] = (),
) -> tuple[Answer, FakeGroq]:
    client = FakeGroq(*answers)
    reading = Reading("ACME baisse.", (ReadingPoint(PointKind.FACT, "Le titre perd 4,2 %."),))
    answer = GroqReader(cast(groq.Groq, client)).answer(
        source, reading, history, question, cancelled=NoWait(), on_pause=lambda _seconds: None
    )
    return answer, client


def _reply(text: str, quote: str = "", *, in_text: bool = True) -> dict[str, object]:
    return {"answer": text, "in_text": in_text, "quote": quote}


def test_an_answer_shows_the_sentence_that_proves_it() -> None:
    reply = _reply("Les **ventes** déçoivent.", "le titre acme a perdu -4,2 % ce matin")
    answer, client = _ask(SourceText((ARTICLE,)), reply)
    assert answer == Answer(
        "Les ventes déçoivent.", "Le titre ACME a perdu −4,2 % ce matin.", 0, in_text=True
    )
    system, context, question = client.requests[0]["messages"]
    assert ARTICLE not in system["content"]
    assert ARTICLE in context["content"]
    assert "1. Le titre perd 4,2 %." in context["content"]
    assert question == {"role": "user", "content": QUESTION}


def test_an_answer_keeps_its_formulas_and_paragraphs() -> None:
    reply = _reply("D'abord $\\alpha$.\n\nPuis $\frac{1}{2}$.")
    answer, client = _ask(SourceText((ARTICLE,)), reply)
    assert answer.text == "D'abord $\\alpha$.\nPuis $\\frac{1}{2}$."
    assert "LaTeX entre deux signes $" in client.requests[0]["messages"][0]["content"]


def test_an_answer_from_general_knowledge_is_flagged() -> None:
    reply = _reply("Une action est une part.", "phrase inventée par l'IA", in_text=False)
    answer, _ = _ask(SourceText((ARTICLE,)), reply)
    assert not answer.in_text
    assert answer.quote == ""


def test_an_empty_answer_is_a_clear_failure() -> None:
    with pytest.raises(ReadingError) as error:
        _ask(SourceText((ARTICLE,)), _reply("  "))
    assert error.value.problem is Problem.FAILED


def test_previous_questions_are_remembered_but_not_forever() -> None:
    history = [Exchange(f"Question {n}", Answer(f"Réponse {n}")) for n in range(1, 6)]
    _, client = _ask(SourceText((ARTICLE,)), _reply("Oui."), history=history)
    contents = [message["content"] for message in client.requests[0]["messages"][2:]]
    expected = [text for n in (3, 4, 5) for text in (f"Question {n}", f"Réponse {n}")]
    assert contents == [*expected, QUESTION]


def _english_report() -> SourceText:
    filler = "Another sentence about the weather and the office. " * 60
    pages = [f"Section {n}. {filler}" for n in range(1, 41)]
    pages[30] = f"{filler} Net margin shrank because shipping costs doubled. {filler}"
    return SourceText(tuple(pages), numbered=True)


def test_a_long_document_is_searched_in_its_own_language() -> None:
    source = _english_report()
    search = {"language": "anglais", "words": ["margin", "shipping", 3]}
    reply = _reply("Le transport coûte plus cher.", "shipping costs doubled")
    answer, client = _ask(source, search, reply, question="Pourquoi la marge a baissé ?")
    assert answer.page == 31
    context = client.requests[1]["messages"][1]["content"]
    assert "[page 31]" in context
    assert "shipping costs doubled" in context
    assert len(context) < 12_000 < len(source.text)


def test_a_page_named_in_the_question_is_read() -> None:
    passages = relevant_passages(_english_report(), "Explique la page 12 du rapport", 10_000)
    assert 12 in {passage.page for passage in passages}
    assert sum(len(passage.text) for passage in passages) <= 10_000


def test_a_question_without_any_known_word_reads_the_beginning() -> None:
    passages = relevant_passages(_english_report(), "zzz", 5_000)
    assert passages[0].page == 1


def test_plurals_and_accents_do_not_hide_a_passage() -> None:
    filler = "Phrase banale. " * 200
    source = SourceText((filler, f"{filler} Les dépréciations pèsent.", filler), numbered=True)
    passages = relevant_passages(source, "depreciation", 1_600)
    assert any("dépréciations" in passage.text for passage in passages)


def _type_question(bench: Bench, text: str) -> QuestionBar:
    bar: QuestionBar = bench.view(QuestionBar)
    bar.field.setText(text)
    QTest.keyClick(bar.field, Qt.Key.Key_Return)
    return bar


def _open_reading(bench: Bench) -> None:
    bench.select("Un passage")
    bench.executor.run_all()


def test_a_question_is_answered_under_the_summary(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.ai.reply = Answer("La marge baisse.", "La marge recule.", 12)
    bar = _type_question(bench, "  Et   la marge ? ")
    assert bar.field.text() == ""
    assert "Iris réfléchit…" in bench.texts()
    bench.executor.run_all()
    assert bench.ai.asked == [("Et la marge ?", ())]
    texts = bench.texts()
    assert "Résumé de : Un passage" in texts
    assert "La marge baisse. | «\u00a0La marge recule.\u00a0» (page 12)" in texts


def test_the_panel_grows_with_the_answer(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    panel = bench.module.panel
    before = panel.height()
    bench.ai.reply = Answer("Une réponse. " * 20)
    _type_question(bench, "Et la marge ?")
    bench.executor.run_all()
    QTest.qWait(50)
    assert panel.height() > before
    assert panel.findChildren(QScrollArea)[0].verticalScrollBar().maximum() == 0


def test_a_long_conversation_scrolls_to_the_last_question(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.ai.reply = Answer("Une réponse. " * 40)
    for number in range(8):
        _type_question(bench, f"Question {number} ?")
        bench.executor.run_all()
    QTest.qWait(50)
    panel = bench.module.panel
    viewport = panel.findChildren(QScrollArea)[0].viewport()
    last = panel.findChildren(ExchangeView)[-1]
    top = last.mapTo(viewport, QPoint(0, 0)).y()
    assert 0 <= top < viewport.height()
    assert panel.height() <= panel.screen().availableGeometry().height()


def test_the_next_question_knows_the_previous_one(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    for text in ("Première ?", "Seconde ?"):
        _type_question(bench, text)
        bench.executor.run_all()
    assert bench.ai.asked[1] == ("Seconde ?", (Exchange("Première ?", bench.ai.reply),))


def test_one_question_at_a_time_without_losing_the_next(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    _type_question(bench, "Première ?")
    bar = _type_question(bench, "Trop tôt ?")
    assert bar.field.text() == "Trop tôt ?"
    bench.executor.run_all()
    assert len(bench.ai.asked) == 1
    bar.send_button.click()
    bench.executor.run_all()
    assert len(bench.ai.asked) == 2


def test_an_empty_question_sends_nothing(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    _type_question(bench, "   ")
    bench.executor.run_all()
    assert bench.ai.asked == []


def test_a_failed_question_can_be_asked_again(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.ai.problem = Problem.OFFLINE
    _type_question(bench, "Et la marge ?")
    bench.executor.run_all()
    bench.ai.problem = None
    bench.click("Réessayer")
    bench.executor.run_all()
    assert [question for question, _ in bench.ai.asked] == ["Et la marge ?"] * 2
    assert "Une réponse simple." in bench.texts()


def test_general_knowledge_is_shown_as_such(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.ai.reply = Answer("Une action est une part.", in_text=False)
    _type_question(bench, "C'est quoi une action ?")
    bench.executor.run_all()
    assert "Pas trouvé dans le texte" in bench.texts()


def test_closing_forgets_the_conversation(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    _type_question(bench, "Et la marge ?")
    bench.module.panel.dismiss()
    bench.executor.run_all()
    assert bench.ai.cancelled[-1].is_set()
    _open_reading(bench)
    assert "Une réponse simple." not in bench.texts()
    _type_question(bench, "Nouvelle ?")
    bench.executor.run_all()
    assert bench.ai.asked[-1] == ("Nouvelle ?", ())


def test_a_withdrawn_agreement_stops_the_questions(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.consents.set_consent(ConsentFeature.CLOUD_READING, granted=False)
    _type_question(bench, "Et la marge ?")
    bench.executor.run_all()
    assert bench.ai.asked == []
    assert "Tu as retiré ton accord" in bench.texts()


def test_the_panel_takes_the_keyboard_only_for_questions(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()

    def _refuses_focus() -> bool:
        flags = bench.module.panel.windowHandle().flags()
        return bool(flags & Qt.WindowType.WindowDoesNotAcceptFocus)

    bench.select("Un passage")
    assert _refuses_focus()
    bench.executor.run_all()
    assert not _refuses_focus()
    assert bench.module.panel.isVisible()
    bench.select("Un autre")
    assert _refuses_focus()


# ─── Panneau ───


def test_a_click_shows_one_original_sentence_at_a_time() -> None:
    points = tuple(ReadingPoint(PointKind.FACT, f"P{n}", f"Phrase {n}", n) for n in (1, 2))
    view = ReadingView(Reading("Titre", points))
    first, second = view.rows
    first.toggle()
    assert not first.quote.isHidden()
    second.toggle()
    assert first.quote.isHidden()
    assert "Phrase 2" in second.quote.text()
    assert "(page 2)" in second.quote.text()


def test_formulas_are_drawn_everywhere_and_stay_clickable() -> None:
    formula = r"On a $K_t^{\alpha}$."
    view = ReadingView(Reading(formula, (ReadingPoint(PointKind.FACT, formula, "Phrase."),)))
    view.show()
    drawn = view.findChildren(FormulaText)
    assert len(drawn) == 2
    QTest.mouseClick(drawn[1], Qt.MouseButton.LeftButton)
    assert not view.rows[0].quote.isHidden()
    exchange = ExchangeView("Pourquoi ?")
    exchange.show_answer(Answer(formula))
    assert len(exchange.findChildren(FormulaText)) == 1


@pytest.mark.parametrize("text", ["Un point.", "On a $K_t = 1$ ici."])
@pytest.mark.parametrize("settled", [True, False])
def test_the_panel_leaves_no_gap_when_another_point_is_opened(
    text: str, settled: bool, qt_app: QApplication
) -> None:
    points = tuple(ReadingPoint(PointKind.FACT, text, f"Phrase {n}.") for n in range(3))
    view = ReadingView(Reading("Idée.", points))
    panel = SidePanel("Aide à la lecture")
    panel.set_content(view)
    view.resized.connect(panel.refit)
    panel.open_on()
    heights = []
    for index in (0, 1, 2, 2):
        if settled:
            qt_app.processEvents()
        view.rows[index].toggle()
        heights.append(panel.height())
    assert heights[0] == heights[1] == heights[2] > heights[3]
    panel.hide()


def test_the_scrollbar_never_narrows_the_text(qt_app: QApplication) -> None:
    """Sinon le texte passe à la ligne, dépasse, et la barre inutile reste affichée."""
    sentence = "Une phrase assez longue pour occuper plusieurs lignes dans le panneau. " * 3
    view = ReadingView(Reading("Idée.", (ReadingPoint(PointKind.FACT, sentence, sentence),) * 40))
    panel = SidePanel("Aide à la lecture")
    panel.set_content(view)
    view.resized.connect(panel.refit)
    panel.open_on()
    qt_app.processEvents()
    bar = panel.findChild(QScrollArea).verticalScrollBar()
    assert bar.isVisible()
    assert view.width() == CONTENT_WIDTH_PX
    short = ReadingView(Reading("Idée.", (ReadingPoint(PointKind.FACT, sentence, sentence),) * 2))
    short.resized.connect(panel.refit)
    panel.set_content(short)
    for index in (0, 1, 1):
        short.rows[index].toggle()
        qt_app.processEvents()
        assert not bar.isVisible()
        assert short.width() == CONTENT_WIDTH_PX
    panel.hide()


def test_the_panel_shrinks_to_a_very_short_message(qt_app: QApplication) -> None:
    """Sinon Windows refuse la taille demandée, et laisse un vide sous le message."""
    message = QLabel("Fini.")
    message.setFixedHeight(20)
    panel = SidePanel("Writing Coach")
    panel.set_content(message)
    panel.open_on()
    qt_app.processEvents()
    assert panel.findChild(QScrollArea).height() == 20
    assert panel.layout().minimumSize().height() <= panel.height()
    panel.hide()


def test_the_formula_of_an_original_sentence_is_drawn() -> None:
    point = ReadingPoint(PointKind.FACT, "Une règle.", r"On a $\frac{K}{L} = 2$ ici.", 7)
    view = ReadingView(Reading("Titre", (point,)))
    view.rows[0].toggle()
    assert isinstance(view.rows[0].quote, FormulaText)
    assert not view.rows[0].quote.isHidden()


def test_a_point_without_quote_says_so_on_click() -> None:
    view = ReadingView(Reading("Idée.", (ReadingPoint(PointKind.FACT, "Un point."),)))
    view.show()
    QTest.mouseClick(view.rows[0], Qt.MouseButton.LeftButton)
    assert not view.rows[0].quote.isHidden()
    assert "pas retrouvé la phrase exacte" in view.rows[0].quote.text()


def test_an_open_panel_follows_the_theme(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    _type_question(bench, "Et la marge ?")
    bench.executor.run_all()
    panel = bench.module.panel
    bar: QuestionBar = bench.view(QuestionBar)
    bar.field.setText("Question en cours")
    QTest.qWait(50)
    texts, height = bench.texts(), panel.height()
    light, dark = THEMES["light"], THEMES["dark"]
    try:
        theme_manager.set_theme("dark")
        QTest.qWait(50)
        visible = [w for w in panel.findChildren(QWidget) if w.isVisible()]
        styles = " ".join(widget.styleSheet() for widget in visible)
        assert bench.texts() == texts
        assert panel.height() == height
        assert bar.field.text() == "Question en cours"
        assert panel.shape_color() == dark.bg_card
        light_only = set(vars(light).values()) - set(vars(dark).values())
        assert not [color for color in light_only if str(color).startswith("#") and color in styles]
    finally:
        theme_manager.set_theme("light")


def test_an_open_panel_follows_the_language(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bar: QuestionBar = bench.view(QuestionBar)
    try:
        translator.set_language("en")
        QTest.qWait(50)
        assert "Reading helper" in bench.texts()
        assert "Only the selected text and your questions are sent to the AI." in bench.texts()
        assert bar.field.placeholderText() == "Ask a question about this text…"
    finally:
        translator.set_language("fr")


def test_a_button_survives_its_own_click() -> None:
    panel = SidePanel("Aide à la lecture")
    alive: list[bool] = []

    def _replace_content() -> None:
        panel.set_content(WaitingView())
        alive.append(shiboken6.isValid(button))

    view = MessageView(Problem.OFFLINE, _replace_content)
    panel.set_content(view)
    panel.open_on()
    button = view.findChildren(QPushButton)[0]
    button.click()
    panel.dismiss()
    assert alive == [True]


def test_the_open_sentence_stays_open_when_the_theme_changes() -> None:
    view = ReadingView(Reading("Titre", (ReadingPoint(PointKind.FACT, "Un point", "Phrase"),)))
    view.rows[0].toggle()
    try:
        theme_manager.set_theme("dark")
        assert not view.rows[0].quote.isHidden()
    finally:
        theme_manager.set_theme("light")


def test_an_incomplete_reading_says_so() -> None:
    point = (ReadingPoint(PointKind.FACT, "Un point"),)
    for last_page, expected in ((41, "page 41"), (0, "avant la fin")):
        view = ReadingView(Reading("", point, complete=False, last_page=last_page))
        assert any(expected in label.text() for label in view.findChildren(QLabel))


def test_every_text_of_the_panel_is_translated() -> None:
    translator.set_language("en")
    try:
        for problem in Problem:
            view = MessageView(problem, lambda: None)
            assert "Iris n'" not in view.findChildren(QLabel)[0].text()
            assert "Réessa" not in view.findChildren(QLabel)[0].text()
            assert "affiché" not in view.findChildren(QLabel)[0].text()
            french = reading_view._PROBLEM_MESSAGES.get(problem)
            assert view.findChildren(QLabel)[0].text() != french
    finally:
        translator.set_language("fr")


def test_the_panel_never_takes_the_focus_and_stays_on_screen() -> None:
    panel = SidePanel("Aide à la lecture")
    points = tuple(ReadingPoint(PointKind.FACT, "Un point assez long. " * 6) for _ in range(40))
    panel.set_content(ReadingView(Reading("Titre", points)))
    panel.open_on()
    screen = panel.screen().availableGeometry()
    assert panel.windowFlags() & panel.windowFlags().WindowDoesNotAcceptFocus
    assert panel.height() <= screen.height()
    assert screen.contains(panel.geometry().center() + QPoint(0, 0))
    closed: list[bool] = []
    panel.closed.connect(lambda: closed.append(True))
    panel.dismiss()
    panel.dismiss()
    assert closed == [True]


def test_texts_never_appear_in_a_repr() -> None:
    private = "phrase confidentielle"
    values = (
        SourceText((private,)),
        ReadingPoint(PointKind.FACT, private, private),
        Reading(private, ()),
        Exchange(private, Answer(private, private)),
        OpenPdf(1, Path(f"{private}.pdf"), private),
        ReaderWindow(1, private, (0, 0, 1, 1)),
    )
    assert all(private not in repr(value) for value in values)


# ─── Notes ───


KEEP = "Garder dans mes notes"


def test_a_kept_reading_can_be_opened_again_without_the_ai(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench()
    refreshed: list[None] = []
    bench.module.changed.connect(lambda: refreshed.append(None))
    _open_reading(bench)
    bench.click(KEEP)
    assert refreshed == [None]
    (note,) = bench.module.notes
    assert (note.source, note.title) == ("Rapport.pdf", "Résumé de : Un passage")
    bench.module.panel.dismiss()
    sent = len(bench.ai.received)

    bench.module.open_note(note.id)
    QTest.qWait(20)
    assert bench.module.panel.isVisible()
    assert "Résumé de : Un passage" in bench.texts()
    assert "Gardé le 24 décembre 2026 · Rapport.pdf" in bench.texts()
    assert bench.view(QuestionBar) is None
    assert len(bench.ai.received) == sent


def test_a_kept_reading_receives_the_next_answers(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    for number in (1, 2):
        _type_question(bench, f"Question {number} ?")
        bench.executor.run_all()
        if number == 1:
            bench.click(KEEP)
    (note,) = bench.module.notes
    assert [exchange.question for exchange in note.exchanges] == ["Question 1 ?", "Question 2 ?"]
    bench.module.open_note(note.id)
    assert "Question 2 ?" in bench.texts()


def test_nothing_is_kept_without_a_click(make_bench: Callable[..., Bench], tmp_path: Path) -> None:
    bench = make_bench()
    _open_reading(bench)
    _type_question(bench, "Et la marge ?")
    bench.executor.run_all()
    bench.module.panel.dismiss()
    assert bench.module.notes == ()
    assert not (tmp_path / "notes.db").exists()


def test_a_removed_note_can_be_kept_again(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    _open_reading(bench)
    bench.click(KEEP)
    bench.module.forget_note(bench.module.notes[0].id)
    assert bench.module.notes == ()
    bench.click(KEEP)
    assert len(bench.module.notes) == 1


def test_a_note_that_cannot_be_written_is_said_and_retried(
    make_bench: Callable[..., Bench], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bench = make_bench()
    (tmp_path / "notes.db").mkdir()
    _open_reading(bench)
    bench.click(KEEP)
    assert bench.module.notes == ()
    (tmp_path / "notes.db").rmdir()
    bench.click("Note non gardée. Réessayer ?")
    assert len(bench.module.notes) == 1
    assert "Un passage" not in caplog.text


@pytest.mark.parametrize(
    ("title", "source"),
    [
        ("Rapport - Final.pdf - Adobe Acrobat Reader", "Rapport - Final.pdf"),
        ("ACME recule en Bourse — Mozilla Firefox", "ACME recule en Bourse"),
        ("Bloc-notes", "Bloc-notes"),
        ("A" * 80 + " - Google Chrome", "A" * 49 + "…"),
        ("", ""),
    ],
)
def test_a_note_carries_the_name_of_its_page(
    make_bench: Callable[..., Bench], title: str, source: str
) -> None:
    bench = make_bench()
    bench.windows.window = ReaderWindow(8, title, PDF_WINDOW.area)
    _open_reading(bench)
    bench.click(KEEP)
    assert bench.module.notes[0].source == source


def test_a_page_title_is_never_read_as_html(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.windows.window = ReaderWindow(8, "<img src=x> - Chrome", PDF_WINDOW.area)
    _open_reading(bench)
    bench.click(KEEP)
    bench.module.open_note(bench.module.notes[0].id)
    footer = next(
        label for label in bench.module.panel.findChildren(QLabel) if "<img" in label.text()
    )
    assert footer.textFormat() is Qt.TextFormat.PlainText


# ─── Écoute ───


def test_a_reading_and_a_note_can_be_heard(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.select("Un passage")
    assert bench.view(AudioBar) is None
    bench.executor.run_all()
    assert bench.view(AudioBar) is not None
    bench.click("Garder dans mes notes")
    bench.module.open_note(bench.module.notes[0].id)
    assert bench.view(AudioBar) is not None
    assert len(bench.listened) == 2


def test_closing_or_reading_something_else_stops_the_voice(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench()
    bench.select("Un passage")
    bench.executor.run_all()
    bench.select("Un autre passage")
    assert bench.listened[0]._cancelled.is_set()
    bench.executor.run_all()
    assert not bench.listened[1]._cancelled.is_set()
    bench.module.panel.dismiss()
    assert bench.listened[1]._cancelled.is_set()


def test_quitting_stops_a_note_heard_while_the_module_is_off(
    make_bench: Callable[..., Bench],
) -> None:
    bench = make_bench()
    bench.select("Un passage")
    bench.executor.run_all()
    bench.click("Garder dans mes notes")
    bench.module.set_enabled(False)
    bench.module.open_note(bench.module.notes[0].id)
    bench.module.stop()
    assert bench.listened[-1]._cancelled.is_set()
    assert not bench.module.panel.isVisible()


def test_without_the_voice_there_is_no_audio_bar(make_bench: Callable[..., Bench]) -> None:
    bench = make_bench()
    bench.has_voice = False
    bench.select("Un passage")
    bench.executor.run_all()
    assert "Résumé de : Un passage" in bench.texts()
    assert bench.view(AudioBar) is None


@pytest.mark.parametrize("language", ["fr", "en"])
def test_a_reading_remembers_its_language(language: str) -> None:
    """La voix doit parler la langue de la lecture, pas celle d'Iris au moment d'écouter."""
    client = cast(groq.Groq, FakeGroq(_answer()))
    reading = GroqReader(client).read(
        SourceText((ARTICLE,)),
        ReadingMode.SUMMARY,
        language=language,
        cancelled=NoWait(),
        on_progress=lambda _progress: None,
    )
    assert reading.language == language
