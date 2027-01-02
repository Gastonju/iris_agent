"""Le PDF que l'utilisateur a devant lui : le reconnaître, retrouver son fichier, lire son texte.

Windows : UI Automation dans Chrome, Edge et les navigateurs de la même
famille ; titre de fenêtre et raccourcis récents de Windows pour les autres
lecteurs. Linux et macOS : pas encore implémentés.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit

from modules.article_reader.reading import Problem, ReadingError, SourceText
from shared import ui_automation
from shared.pdf_figures import figures_of
from shared.pdf_program import PdfQuestion, ask_pdf_program, read_pdf_safely
from shared.pdf_text.pdf_file import PdfError
from shared.pdf_text.pdf_formulas import has_shuffled_formulas, without_shuffled_formulas
from shared.text_selection.pdf_readers import CHROMIUM_PDF_VIEWER_URL, is_pdf_window
from shared.web_file import web_pdf

logger = logging.getLogger(__name__)

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_TEXT_PATTERN_ID = 10014
_CONTROL_TYPE_PROPERTY_ID = 30003
_DOCUMENT_CONTROL_TYPE_ID = 50030
_SEARCH_DESCENDANTS = 4

# Un gros document rend tout son texte en une seule réponse.
_TRANSACTION_TIMEOUT_MS = 5000
CHROMIUM_BROWSERS: frozenset[str] = frozenset(
    {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe"}
)
# Leur titre peut contenir « .pdf » (dossier, recherche) sans qu'un PDF soit affiché.
_NEVER_PDF_READERS: frozenset[str] = frozenset({"explorer.exe"})
# Le document du lecteur est le premier enfant de la page, parfois sous un cadre.
_MAX_VIEWER_DEPTH = 4
_PDF_NAME_RE = re.compile(r'[^\\/:*?"<>|]+?\.pdf', re.IGNORECASE)
_LOCAL_DRIVE_RE = re.compile(r"^/[A-Za-z]:/")
# Sans page contenant au moins ce nombre de caractères, c'est un scan.
_MIN_TEXT_CHARS = 20

# Le navigateur prépare un PDF page après page : le texte est complet quand il
# ne grandit plus pendant plusieurs lectures de suite.
_LOADING_INTERVAL_S = 1.0
_STABLE_READS = 3
_LOADING_DEADLINE_S = 240.0


@dataclass(frozen=True)
class ReaderWindow:
    """Fenêtre au premier plan. `area` : gauche, haut, droite, bas, en pixels physiques."""

    window_id: int
    title: str = field(repr=False)
    area: tuple[int, int, int, int]


@dataclass(frozen=True)
class OpenPdf:
    """PDF affiché dans une fenêtre.

    `path` si le fichier a été retrouvé sur l'ordinateur ; `address` si le PDF
    est affiché par un navigateur, qui peut alors donner son texte.
    """

    window_id: int
    path: Path | None = field(default=None, repr=False)
    address: str = field(default="", repr=False)


class PdfWindows(Protocol):
    """Accès aux fenêtres qui affichent un PDF (Strategy, une implémentation par OS)."""

    def foreground(self) -> ReaderWindow | None:
        """Fenêtre au premier plan. Immédiat."""
        ...

    def find_pdf(self, window: ReaderWindow) -> OpenPdf | None:
        """Cherche le PDF affiché dans `window`. Peut être lent : jamais sur le fil Qt."""
        ...

    def read_text(self, pdf: OpenPdf, cancelled: Event) -> str:
        """Lit tout le texte d'un PDF affiché par un navigateur, une fois chargé."""
        ...


class _WindowsPdfWindows:
    """À n'utiliser que depuis un seul et même fil, sauf `foreground` (règle COM)."""

    def __init__(self) -> None:
        self._automation: Any = None
        self._api: Any = None

    def foreground(self) -> ReaderWindow | None:
        import pywintypes
        import win32gui

        window_id = win32gui.GetForegroundWindow()
        if not window_id:
            return None
        try:
            return ReaderWindow(
                window_id, win32gui.GetWindowText(window_id), win32gui.GetWindowRect(window_id)
            )
        except pywintypes.error:
            return None

    def find_pdf(self, window: ReaderWindow) -> OpenPdf | None:
        import comtypes

        program = process_name(window.window_id)
        if program in _NEVER_PDF_READERS:
            return None
        try:
            if program in CHROMIUM_BROWSERS:
                return self._find_in_browser(window.window_id)
        except (comtypes.COMError, OSError):
            return None
        if not is_pdf_window(program, window.title):
            return None
        return OpenPdf(window.window_id, path=_recent_file(_pdf_name(window.title)))

    def read_text(self, pdf: OpenPdf, cancelled: Event) -> str:
        import comtypes

        deadline = time.monotonic() + _LOADING_DEADLINE_S
        previous = ""
        stable_reads = 0
        while time.monotonic() < deadline:
            try:
                text = self._viewer_text(pdf)
            except (comtypes.COMError, OSError):
                text = ""
            stable_reads = stable_reads + 1 if text and text == previous else 0
            if stable_reads >= _STABLE_READS:
                return text
            previous = text
            if cancelled.wait(_LOADING_INTERVAL_S):
                raise ReadingError(Problem.CANCELLED)
        # Jamais un texte incomplet présenté comme complet.
        raise ReadingError(Problem.UNREADABLE)

    def _find_in_browser(self, window_id: int) -> OpenPdf | None:
        page = self._page(window_id)
        if page is None or self._viewer(page) is None:
            return None
        address = ui_automation.address_of(page)
        return OpenPdf(window_id, path=_local_path(address), address=address)

    def _viewer_text(self, pdf: OpenPdf) -> str:
        page = self._page(pdf.window_id)
        # L'utilisateur a pu changer d'onglet : ne jamais lire un autre document.
        if page is None or ui_automation.address_of(page) != pdf.address:
            return ""
        viewer = self._viewer(page)
        if viewer is None:
            return ""
        inner = viewer.FindFirst(_SEARCH_DESCENDANTS, self._document_condition())
        pattern = inner.GetCurrentPattern(_TEXT_PATTERN_ID) if inner else None
        if not pattern:
            return ""
        text_pattern = pattern.QueryInterface(self._api.IUIAutomationTextPattern)
        return str(text_pattern.DocumentRange.GetText(-1) or "")

    def _page(self, window_id: int) -> Any:
        """Document principal de l'onglet affiché, `None` si le navigateur se réveille encore."""
        if self._automation is None:
            self._automation, self._api = ui_automation.connect(
                transaction_timeout_ms=_TRANSACTION_TIMEOUT_MS
            )
        window = self._automation.ElementFromHandle(window_id)
        return window.FindFirst(_SEARCH_DESCENDANTS, self._document_condition()) or None

    def _viewer(self, page: Any) -> Any:
        """Lecteur PDF intégré au navigateur, `None` si la page n'est pas un PDF."""
        walker = self._automation.ControlViewWalker
        element = page
        for _ in range(_MAX_VIEWER_DEPTH):
            element = walker.GetFirstChildElement(element)
            if not element:
                return None
            if ui_automation.address_of(element).startswith(CHROMIUM_PDF_VIEWER_URL):
                return element
        return None

    def _document_condition(self) -> Any:
        return self._automation.CreatePropertyCondition(
            _CONTROL_TYPE_PROPERTY_ID, _DOCUMENT_CONTROL_TYPE_ID
        )


class _UnsupportedPdfWindows:
    """Linux et macOS : pas encore implémenté."""

    def foreground(self) -> ReaderWindow | None:
        return None

    def find_pdf(self, window: ReaderWindow) -> OpenPdf | None:
        del window
        return None

    def read_text(self, pdf: OpenPdf, cancelled: Event) -> str:
        del pdf, cancelled
        raise ReadingError(Problem.UNREADABLE)


def pdf_windows() -> PdfWindows:
    """Choisit l'implémentation selon l'OS courant."""
    if platform.system() == "Windows":
        return _WindowsPdfWindows()
    return _UnsupportedPdfWindows()


def read_pdf_file(pdf: Path | bytes, cancelled: Event) -> SourceText:
    """Lit un PDF page par page : texte, formules remises dans l'ordre, schémas expliqués par l'IA.

    Args:
        pdf: Fichier, ou son contenu.
        cancelled: Arrête la lecture.

    Raises:
        ReadingError: Fichier protégé, abîmé, trop long, piégé ou sans texte lisible, petit
            programme absent, ou lecture abandonnée.
    """
    try:
        pages = read_pdf_safely(pdf, every_page=True, cancelled=cancelled)
        source = SourceText(pages, numbered=True, figures=figures_of(pdf))
    except PdfError as error:
        problem = Problem.CANCELLED if cancelled.is_set() else Problem(error.problem.value)
        raise ReadingError(problem) from None
    except OSError:
        raise ReadingError(Problem.UNREADABLE) from None
    return source.with_figures(None, cancelled)


def read_web_pdf(address: str, cancelled: Event) -> SourceText | None:
    """Va chercher un PDF sur son site, et le lit comme un fichier.

    Returns:
        `None` si le site ne le donne pas, souvent parce qu'il demande un compte.

    Raises:
        ReadingError: Lecture abandonnée.
    """
    pdf = web_pdf(address, cancelled)
    if pdf is None:
        return None
    try:
        return read_pdf_file(pdf, cancelled)
    except ReadingError as error:
        if error.problem is Problem.CANCELLED:
            raise
        logger.info("PDF du site illisible : %s.", error.problem)
        return None


def read_passage(
    passage: str, path: Path | None = None, cancelled: Event | None = None
) -> SourceText:
    """Texte sélectionné, formules lisibles. Bloquant avec un fichier : jamais sur le fil Qt.

    Args:
        passage: Texte tel que l'application l'a copié.
        path: PDF affiché, d'où le passage vient peut-être.
        cancelled: Arrête la recherche du passage dans ce PDF.

    Raises:
        ReadingError: Lecture abandonnée.
    """
    ordered = None
    if path is not None and has_shuffled_formulas(passage):
        try:
            ordered = ask_pdf_program(
                PdfQuestion.PASSAGE, path, _text_of_answer, cancelled=cancelled, passage=passage
            )
        except PdfError:
            if cancelled is not None and cancelled.is_set():
                raise ReadingError(Problem.CANCELLED) from None
            logger.info("PDF affiché illisible : le passage est lu tel quel.")
    return SourceText((ordered or without_shuffled_formulas(passage),))


def _text_of_answer(found: Any) -> str:
    return str(found["text"] or "")


def checked_source(source: SourceText) -> SourceText:
    """Refuse un document sans texte : l'IA inventerait.

    Raises:
        ReadingError: Aucune page ne contient de texte.
    """
    if all(len(page.strip()) < _MIN_TEXT_CHARS for page in source.pages):
        raise ReadingError(Problem.SCANNED)
    return source


def process_name(window_id: int) -> str:
    """Nom du programme qui affiche la fenêtre, en minuscules (ex. `chrome.exe`)."""
    import psutil
    import win32process

    try:
        _, process_id = win32process.GetWindowThreadProcessId(window_id)
        return str(psutil.Process(process_id).name()).lower()
    except (psutil.Error, ValueError):
        return ""


def _local_path(address: str) -> Path | None:
    """Fichier désigné par une adresse `file:///C:/...`, `None` pour un site ou un réseau."""
    parts = urlsplit(address)
    path = unquote(parts.path)
    if parts.scheme != "file" or parts.netloc or not _LOCAL_DRIVE_RE.match(path):
        return None
    return _existing_pdf(Path(path[1:]))


def _existing_pdf(path: Path) -> Path | None:
    return path if path.suffix.lower() == ".pdf" and path.is_file() else None


def _pdf_name(title: str) -> str:
    match = _PDF_NAME_RE.search(title)
    return match.group().strip() if match else ""


def _recent_file(name: str) -> Path | None:
    """Retrouve un fichier par son nom dans les raccourcis récents de Windows.

    Seuls les raccourcis qui portent ce nom sont ouverts, jamais toute la liste.
    """
    if not name:
        return None
    folder = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent"
    stem = name[: -len(".pdf")].lower()
    try:
        links = [
            entry
            for entry in os.scandir(folder)
            if entry.name.lower().startswith(stem) and entry.name.lower().endswith(".lnk")
        ]
        links.sort(key=lambda entry: entry.stat().st_mtime, reverse=True)
    except OSError:
        return None
    for link in links:
        target = _existing_pdf(_link_target(link.path))
        if target is not None and target.name.lower() == name.lower():
            return target
    return None


def _link_target(link: str) -> Path:
    import pythoncom
    import pywintypes
    from win32com.shell import shell

    pythoncom.CoInitialize()
    try:
        shortcut = pythoncom.CoCreateInstance(
            shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
        )
        shortcut.QueryInterface(pythoncom.IID_IPersistFile).Load(link)
        return Path(shortcut.GetPath(0)[0])
    except pywintypes.com_error:
        return Path()
    finally:
        pythoncom.CoUninitialize()
