"""Aide à la lecture : résume ou explique un passage, un PDF, un article web ou une image.

Relie la barre de sélection, la pastille des PDF et des articles, l'IA et le panneau de
droite, où l'utilisateur peut ensuite poser ses questions. Rien n'est envoyé sans un geste
de sa part, ni avant son accord.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from threading import Event
from typing import Protocol

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage
from PySide6.QtWidgets import QWidget

from modules.article_reader.chat import Chat, QuestionAnswerer
from modules.article_reader.chat_view import note_view
from modules.article_reader.document_watcher import DocumentWatcher, OpenDocument
from modules.article_reader.groq_reader import GroqReader, Progress
from modules.article_reader.notebook import Note, Notebook
from modules.article_reader.open_article import ArticlePages, OpenArticle, article_pages
from modules.article_reader.open_pdf import (
    OpenPdf,
    PdfWindows,
    ReaderWindow,
    checked_source,
    pdf_windows,
    read_passage,
    read_pdf_file,
    read_web_pdf,
)
from modules.article_reader.read_aloud import listening_to
from modules.article_reader.reading import (
    Problem,
    Reading,
    ReadingError,
    ReadingMode,
    SourceText,
)
from modules.article_reader.reading_view import MessageView, WaitingView
from modules.article_reader.zone_picker import ZonePicker
from shared.ai_client import connect_to_ai
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.figure_explainer import describe_picture, figure_note
from shared.figure_sheets import fitted, light_jpeg
from shared.i18n.translator import long_date, tr, translator
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.page_corner.corner_card import CardAction
from shared.page_corner.page_corner import PageCorner, PageHelp, Presence, Section
from shared.screen_area import ScreenBox
from shared.side_panel.ai_off_view import AiOffView
from shared.side_panel.side_panel import SidePanel
from shared.text_selection.assistant import SelectionAssistant
from shared.text_selection.clipboard_copy import SelectionCopier, send_select_all_and_copy
from shared.text_selection.selection import Selection, SelectionAction
from shared.voice.audio_bar import AudioBar
from shared.voice.listening import Listening
from shared.web_figures import web_figures

logger = logging.getLogger(__name__)

_TITLE = "Aide à la lecture"
_ENABLED_SETTING = "article_reader_enabled"
_SELECTION_FOOTER = "Seuls le texte sélectionné et tes questions sont envoyés à l'IA."
_PDF_FOOTER = "Le texte et les images du PDF, et tes questions, sont envoyés à l'IA."
# Fichier introuvable : Iris copie le texte, sans les images.
_COPIED_PDF_FOOTER = "Le texte du PDF et tes questions sont envoyés à l'IA."
_ARTICLE_FOOTER = "Le texte et les images de l'article, et tes questions, sont envoyés à l'IA."
_PICTURE_FOOTER = "L'image entourée et tes questions sont envoyées à l'IA."
_AI_OFF_TEXTS = (
    "L'IA est coupée pour Article Reader",
    "Les résumés, les explications et les réponses viennent de l'IA. Rien n'est envoyé tant "
    "que tu ne l'as pas allumée dans les réglages d'Article Reader.",
)
_PDF_READING = "Iris lit le PDF et regarde ses schémas…"
_WEB_PDF_READING = "Iris lit le PDF et regarde ses schémas. Laisse-le affiché."
_ARTICLE_READING = "Iris lit l'article et regarde ses schémas…"
_PICTURE_READING = "Iris regarde l'image…"
_ILLUSTRATION = "C'est une image d'illustration : rien à apprendre dessus."
_SUMMARIZE, _EXPLAIN, _EXPLAIN_PICTURE = "Résumer", "Expliquer", "Expliquer une image"
_PICTURE_PROBLEMS = {
    AiProblem.NO_KEY: Problem.NO_KEY,
    AiProblem.OFFLINE: Problem.OFFLINE,
    AiProblem.LIMIT_REACHED: Problem.LIMIT_REACHED,
}
# Un lecteur PDF met plusieurs secondes à copier un gros document.
_COPY_ALL_TIMEOUT_MS = 15_000
# Un titre plus long sortirait du panneau et de la fenêtre d'Iris.
_MAX_TITLE_CHARS = 50
_AI_TIMEOUT_S = 45
_APP_NAME_RE = re.compile(r"\s[-–—]\s(?:(?!\s[-–—]\s).)*$")


class TextReader(QuestionAnswerer, Protocol):
    """Résume ou explique un texte, puis répond aux questions (implémenté par `GroqReader`)."""

    def read(
        self,
        source: SourceText,
        mode: ReadingMode,
        *,
        language: str,
        cancelled: Event,
        on_progress: Callable[[Progress], None],
    ) -> Reading:
        """Voir `GroqReader.read`."""
        ...


@dataclass(frozen=True)
class _Request:
    """Demande de l'utilisateur. `load` rend le texte, hors du fil Qt.

    `title` est le nom du document ou de la page, vide s'il est inconnu. `copy_from` est la
    fenêtre où tout copier quand le fichier est introuvable.
    """

    mode: ReadingMode
    footer: str
    load: Callable[[Event], SourceText] = field(repr=False)
    title: str = field(default="", repr=False)
    waiting: str = ""
    copy_from: int = 0


class ArticleReader(QObject):
    """Module Aide à la lecture, à garder en vie tant que l'app tourne."""

    # L'état a changé sans passer par la fenêtre d'Iris.
    changed = Signal()
    # L'utilisateur demande les réglages du module, dans la fenêtre d'Iris.
    settings_requested = Signal()

    _progressed = Signal(int, object)
    _done = Signal(int, object, object)
    _failed = Signal(int, object)

    def __init__(
        self,
        settings: SettingsStore,
        selection_assistant: SelectionAssistant,
        consents: ConsentManager,
        corner: PageCorner,
        parent: QObject | None = None,
        *,
        make_reader: Callable[[], TextReader] | None = None,
        windows: PdfWindows | None = None,
        articles: ArticlePages | None = None,
        copier: SelectionCopier | None = None,
        reading_executor: Executor | None = None,
        window_executor: Executor | None = None,
        notebook: Notebook | None = None,
        listen_to: Callable[[Reading], Listening | None] = listening_to,
    ) -> None:
        """Prépare le module, éteint jusqu'à `start`.

        Args:
            settings: Réglages conservés d'un lancement à l'autre.
            selection_assistant: Barre de sélection commune.
            consents: Accord de l'utilisateur pour l'envoi à l'IA.
            corner: Pastille et carte, communes à tous les modules.
            parent: Parent Qt, le cas échéant.
            make_reader: Création du lecteur IA (Groq par défaut).
            windows: Accès aux PDF ouverts (selon l'OS par défaut).
            articles: Accès aux articles affichés par un navigateur (idem).
            copier: Copie de tout un document, en dernier recours.
            reading_executor: Exécution des lectures. Deux fils : une demande
                annulée finit d'attendre l'IA sans bloquer la suivante.
            window_executor: Fil unique pour UI Automation (règle COM).
            notebook: Notes de l'utilisateur (dans le dossier d'Iris par défaut).
            listen_to: Prépare l'écoute d'une lecture, `None` si aucune voix n'est installée.
        """
        super().__init__(parent)
        self._settings, self._consents = settings, consents
        self._selection_assistant = selection_assistant
        self._actions = tuple(
            SelectionAction(label, partial(self._read_selection, mode))
            for label, mode in (
                (_SUMMARIZE, ReadingMode.SUMMARY),
                (_EXPLAIN, ReadingMode.EXPLANATION),
            )
        )
        self._is_on = False
        self._make_reader = make_reader or _groq_reader
        self._windows = windows or pdf_windows()
        self._articles = articles or article_pages()
        self._copier = copier or SelectionCopier(
            self, send_shortcut=send_select_all_and_copy, timeout_ms=_COPY_ALL_TIMEOUT_MS
        )
        self._reading_executor = reading_executor or ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="iris-reading"
        )
        self._window_executor = window_executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="iris-pdf"
        )
        self._notebook = notebook or Notebook()
        self._listen_to = listen_to
        self._listening: Listening | None = None
        self._title = ""
        self._job_id = 0
        self._cancelled = Event()
        self._waiting_view: WaitingView | None = None
        self.panel = SidePanel(_TITLE)
        self.panel.closed.connect(self._cancel)
        self.chat = Chat(
            self.panel,
            self._make_reader,
            self._is_allowed,
            self._reading_executor,
            self._notebook,
            self,
        )
        self.chat.kept.connect(self.changed)
        self._progressed.connect(self._on_progress)
        self._done.connect(self._on_done)
        self._failed.connect(self._on_failed)
        self._document: OpenDocument | None = None
        self._document_window: ReaderWindow | None = None
        self._hidden: set[tuple[int, str]] = set()
        self.corner = corner
        self._zone_picker = ZonePicker(self)
        self._zone_picker.picked.connect(self._on_picture)
        self.watcher = DocumentWatcher(
            self._windows.foreground, self._find_document, self._window_executor, self
        )
        self.watcher.found.connect(self._on_document_found)
        self.watcher.lost.connect(self._on_document_lost)

    # --- Marche, arrêt et accord --------------------------------------------

    def start(self) -> None:
        """Ajoute les boutons et repère les documents, sauf si l'utilisateur a éteint le module."""
        if self._is_on or self._settings.get(_ENABLED_SETTING) is False:
            return
        self._is_on = True
        self._hidden.clear()
        for action in self._actions:
            self._selection_assistant.add_action(action)
        self.watcher.start()

    def stop(self) -> None:
        """Retire tout de l'écran, sans attendre l'IA. Le réglage de l'utilisateur ne change pas."""
        self._zone_picker.stop()
        # Même éteint : une note gardée peut être ouverte, et en train d'être lue.
        self._close_panel()
        if not self._is_on:
            return
        self._is_on = False
        for action in self._actions:
            self._selection_assistant.remove_action(action)
        self.watcher.stop()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        return ModuleStatus.RUNNING if self._is_on else ModuleStatus.PAUSED

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient au prochain lancement."""
        self._settings.set(_ENABLED_SETTING, enabled)
        if enabled:
            self.start()
        else:
            self.stop()

    @property
    def ai_consent_granted(self) -> bool:
        """L'utilisateur accepte que le texte choisi soit envoyé à l'IA quand il clique."""
        return self._is_allowed()

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire l'accord pour l'IA."""
        self._consents.set_consent(ConsentFeature.CLOUD_READING, granted=granted)
        if not granted:
            # Un long PDF part en plusieurs fois : la suite ne doit pas partir.
            self._close_panel()

    def _close_panel(self) -> None:
        self._cancel()
        self.panel.hide()

    # --- Notes --------------------------------------------------------------

    @property
    def notes(self) -> tuple[Note, ...]:
        """Lectures gardées, la plus récente d'abord. Vide si le carnet est illisible."""
        try:
            return self._notebook.all()
        except sqlite3.Error as error:
            logger.warning("Notes illisibles : %s.", type(error).__name__)
            return ()

    def open_note(self, note_id: int) -> None:
        """Rouvre une lecture gardée dans le panneau. Rien n'est envoyé à l'IA."""
        note = next((note for note in self.notes if note.id == note_id), None)
        if note is None:
            return
        self._cancel()
        view, reading_view = note_view(note)
        reading_view.resized.connect(self.panel.refit)
        kept = tr("Gardé le {date}").format(date=long_date(note.kept_at))
        self.panel.set_bottom(self._audio_bar(note.reading))
        self._show(view, footer=f"{kept} · {note.source}" if note.source else kept)

    def forget_note(self, note_id: int) -> None:
        """Supprime une note pour de bon. À n'appeler qu'après confirmation."""
        try:
            self._notebook.remove(note_id)
        except sqlite3.Error as error:
            logger.warning("Note non supprimée : %s.", type(error).__name__)
            return
        self.chat.note_removed(note_id)

    # --- Demandes -----------------------------------------------------------

    def _read_selection(self, mode: ReadingMode, selection: Selection) -> None:
        document = self._document
        path = document.path if isinstance(document, OpenPdf) else None
        load = partial(_load_passage, selection.text, path)
        title = path.name if path is not None else _page_title(self._windows.foreground())
        self._ask(_Request(mode, _SELECTION_FOOTER, load, title))

    def _read_document(self, mode: ReadingMode) -> None:
        document = self._document
        if isinstance(document, OpenPdf):
            self._read_pdf(mode, document)
        elif document is not None:
            load = partial(self._load_article, document)
            title = document.title
            self._ask(_Request(mode, _ARTICLE_FOOTER, load, title, waiting=_ARTICLE_READING))

    def _read_pdf(self, mode: ReadingMode, pdf: OpenPdf) -> None:
        path = pdf.path
        title = path.name if path is not None else _page_title(self._document_window)
        if path is not None:
            load = partial(read_pdf_file, path)
            request = _Request(mode, _PDF_FOOTER, load, title, waiting=_PDF_READING)
        elif pdf.address:
            load = partial(self._load_from_browser, pdf)
            request = _Request(mode, _PDF_FOOTER, load, title, waiting=_WEB_PDF_READING)
        else:
            request = _Request(
                mode, _COPIED_PDF_FOOTER, _nothing_to_load, title, copy_from=pdf.window_id
            )
        self._ask(request)

    def _load_from_browser(self, pdf: OpenPdf, cancelled: Event) -> SourceText:
        source = read_web_pdf(pdf.address, cancelled)
        if source is not None:
            return source
        # Le site ne le donne qu'au navigateur : son texte suffit, sans les images.
        future = self._window_executor.submit(self._windows.read_text, pdf, cancelled)
        source = checked_source(read_passage(future.result(), None))
        return replace(source, figures_missing=True)

    def _load_article(self, article: OpenArticle, cancelled: Event) -> SourceText:
        source = self._window_executor.submit(self._articles.read, article).result()
        figures = web_figures(article.address)
        source = replace(source, figures=figures).with_figures(None, cancelled)
        return replace(source, figures_missing=figures.is_missing)

    def show_picture(self) -> None:
        """Laisse entourer une image à l'écran, puis l'explique. Marche dans toute application."""
        if not (self._is_on and self._is_allowed()):
            self._open_settings()
            return
        self._close_panel()
        self._zone_picker.start()

    def _on_picture(self, image: QImage) -> None:
        load = partial(_load_picture, light_jpeg(fitted(image)), translator.language)
        mode = ReadingMode.EXPLANATION
        self._ask(_Request(mode, _PICTURE_FOOTER, load, waiting=_PICTURE_READING))

    def _ask(self, request: _Request) -> None:
        self._cancel()
        if self._is_allowed():
            self._begin(request)
            return
        self._show(AiOffView(*_AI_OFF_TEXTS, self._open_settings), footer="")

    def _is_allowed(self) -> bool:
        return self._consents.is_granted(ConsentFeature.CLOUD_READING)

    def _open_settings(self) -> None:
        self.panel.dismiss()
        self.settings_requested.emit()

    def _begin(self, request: _Request) -> None:
        self._job_id += 1
        self._cancelled = Event()
        self._title = _shortened(request.title)
        view = WaitingView()
        if request.waiting:
            view.show_text(request.waiting)
        self._show(view, footer=request.footer)
        self._waiting_view = view
        if not request.copy_from:
            self._submit(request, request.load)
            return
        window = self._windows.foreground()
        if window is None or window.window_id != request.copy_from:
            # Les raccourcis partiraient dans une autre application que le lecteur PDF.
            self._show_problem(request, Problem.UNREADABLE)
            return
        self._copier.copy(partial(self._on_copied, request, self._job_id))

    def _on_copied(self, request: _Request, job_id: int, text: str) -> None:
        if job_id != self._job_id or self._cancelled.is_set():
            return
        if not text.strip():
            self._show_problem(request, Problem.UNREADABLE)
            return
        self._submit(request, lambda _cancelled: checked_source(read_passage(text, None)))

    def _submit(self, request: _Request, load: Callable[[Event], SourceText]) -> None:
        self._reading_executor.submit(
            self._work, self._job_id, self._cancelled, request, load, translator.language
        )

    def _cancel(self) -> None:
        self._job_id += 1
        self._cancelled.set()
        self._waiting_view = None
        if self._listening is not None:
            self._listening.stop()
            self._listening = None
        self.chat.close()
        self.panel.set_bottom(None)

    # --- Hors du fil Qt -----------------------------------------------------

    def _work(
        self,
        job_id: int,
        cancelled: Event,
        request: _Request,
        load: Callable[[Event], SourceText],
        language: str,
    ) -> None:
        try:
            # Avant le texte : inutile de lire 100 pages si la clé manque.
            reader = self._make_reader()
            source = load(cancelled)
            if source.illustration:
                # En demander davantage à l'IA donnerait des points sans intérêt.
                headline = f"{source.illustration} {tr(_ILLUSTRATION)}"
                reading = Reading(headline, (), language=language)
            else:
                reading = reader.read(
                    source,
                    request.mode,
                    language=language,
                    cancelled=cancelled,
                    on_progress=partial(self._progressed.emit, job_id),
                )
        except ReadingError as error:
            self._failed.emit(job_id, (request, error.problem))
        except Exception as error:
            # Jamais la trace : elle peut contenir le texte lu.
            logger.error("Lecture en échec : %s.", type(error).__name__)
            self._failed.emit(job_id, (request, Problem.FAILED))
        else:
            self._done.emit(job_id, source, reading)

    # --- Panneau ------------------------------------------------------------

    def _on_progress(self, job_id: int, progress: Progress) -> None:
        if job_id == self._job_id and self._waiting_view is not None:
            self._waiting_view.show_progress(progress)
            self.panel.refit()

    def _on_done(self, job_id: int, source: SourceText, reading: Reading) -> None:
        if job_id == self._job_id:
            self._waiting_view = None
            self.chat.open(source, reading, self._title, self._audio_bar(reading))

    def _audio_bar(self, reading: Reading) -> AudioBar | None:
        self._listening = self._listen_to(reading)
        return None if self._listening is None else AudioBar(self._listening)

    def _on_failed(self, job_id: int, failure: tuple[_Request, Problem]) -> None:
        request, problem = failure
        if job_id == self._job_id and problem is not Problem.CANCELLED:
            self._show_problem(request, problem)

    def _show_problem(self, request: _Request, problem: Problem) -> None:
        self._waiting_view = None
        self._show(MessageView(problem, partial(self._ask, request)), footer="")

    def _show(self, view: QWidget, *, footer: str) -> None:
        self.panel.set_footer(footer)
        self.panel.set_content(view)
        self.panel.open_on(QGuiApplication.screenAt(QCursor.pos()))

    # --- Document affiché ---------------------------------------------------

    def _find_document(self, window: ReaderWindow) -> OpenDocument | None:
        """Hors du fil Qt."""
        return self._windows.find_pdf(window) or self._articles.find(window)

    def _on_document_found(self, document: OpenDocument, window: ReaderWindow) -> None:
        self._document, self._document_window = document, window
        if _key_of(window) in self._hidden:
            return
        text = "Je peux résumer ce PDF, ou te l'expliquer."
        hint = "Iris peut lire ce PDF"
        if isinstance(document, OpenArticle):
            text = "Je peux résumer cet article, ou te l'expliquer."
            hint = "Iris peut lire cet article"
        left, top, right, bottom = window.area
        page_help = PageHelp(
            window=_key_of(window),
            area=ScreenBox(left, top, right - left, bottom - top),
            presence=Presence.PILL,
            actions=(
                CardAction(_SUMMARIZE, partial(self._read_document, ReadingMode.SUMMARY)),
                CardAction(_EXPLAIN, partial(self._read_document, ReadingMode.EXPLANATION)),
            ),
            text=text,
            hint=hint,
            links=(CardAction(_EXPLAIN_PICTURE, self.show_picture),),
            dismiss=CardAction("Masquer", self._hide_document),
        )
        self.corner.show_help(Section.READ, page_help)

    def _on_document_lost(self) -> None:
        self._document = self._document_window = None
        self.corner.show_help(Section.READ, None)

    def _hide_document(self) -> None:
        if self._document_window is not None:
            self._hidden.add(_key_of(self._document_window))
        self.corner.show_help(Section.READ, None)


def _key_of(window: ReaderWindow) -> tuple[int, str]:
    """Changer d'onglet ou de fichier change le titre, donc le document."""
    return window.window_id, window.title


def _page_title(window: ReaderWindow | None) -> str:
    """Titre d'une fenêtre sans le nom de l'application, écrit après le dernier tiret."""
    if window is None:
        return ""
    title = window.title.strip()
    return _APP_NAME_RE.sub("", title) or title


def _shortened(title: str) -> str:
    if len(title) <= _MAX_TITLE_CHARS:
        return title
    return f"{title[: _MAX_TITLE_CHARS - 1].rstrip()}…"


def _load_passage(passage: str, path: Path | None, _cancelled: Event) -> SourceText:
    return read_passage(passage, path)


def _load_picture(jpeg: bytes, language: str, cancelled: Event) -> SourceText:
    if cancelled.is_set():
        # Demande abandonnée, ou accord retiré, avant que son tour vienne.
        raise ReadingError(Problem.CANCELLED)
    try:
        description = describe_picture(jpeg, language, cancelled)
    except AiError as error:
        raise ReadingError(_PICTURE_PROBLEMS.get(error.problem, Problem.FAILED)) from None
    if not description.text:
        raise ReadingError(Problem.FAILED)
    pages = (figure_note(description.text),)
    return SourceText(pages, illustration=description.text if description.is_decor else "")


def _nothing_to_load(_cancelled: Event) -> SourceText:
    """Texte obtenu par copie : voir `ArticleReader._on_copied`."""
    raise ReadingError(Problem.UNREADABLE)


def _groq_reader() -> TextReader:
    client = connect_to_ai(_AI_TIMEOUT_S)
    if client is None:
        raise ReadingError(Problem.NO_KEY)
    return GroqReader(client)
