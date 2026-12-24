"""Lecture de la page affichée par UI Automation, sous Windows.

Aucun texte ne sort de ce fichier autrement que par ses valeurs de retour :
jamais dans un log (voir `security.md`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import comtypes
import psutil
import win32gui
import win32process

from modules.tutor.page import FIELD_MARK, AnswerField, Page, PageWindow, shows_pdf
from shared import ui_automation
from shared.pdf_text.pdf_file import local_pdf
from shared.screen_area import ScreenBox

_TRANSACTION_TIMEOUT_MS = 2000

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_TEXT_PATTERN = 10014
_CONTROL_TYPE = 30003
_NAME = 30005
_HAS_FOCUS = 30008
_IS_PASSWORD = 30019
_IS_OFFSCREEN = 30022
_VALUE = 30045
_ARIA_ROLE = 30101
_CACHED_PROPERTIES = (
    _CONTROL_TYPE,
    _NAME,
    _HAS_FOCUS,
    _IS_PASSWORD,
    _IS_OFFSCREEN,
    _VALUE,
    _ARIA_ROLE,
)
_EDIT, _TEXT, _DOCUMENT = 50004, 50020, 50030
_DESCENDANTS = 4
_START, _END = 0, 1
_FIREFOX = "Gecko"
_SEARCH_ROLE = "searchbox"
# Ce qu'on demande à un visiteur, pas à un élève : « E-mail * », « Laisser un commentaire », ou
# la page d'un PDF affiché dans un cadre du site.
_VISITOR_LABEL = re.compile(
    r"^(votre |ton |your |first |last |full )?(nom|pr[ée]nom|name|pseudo|username|t[ée]l[ée]phone"
    r"|phone( number)?|site( web)?|website|url|comments?|message"
    r"|page number|zoom level|num[ée]ro de page|niveau de zoom)\W*$"
    r"|\be-?mail\b|\bcourriel\b|\bnewsletter\b|\bcommentaires?\b"
    r"|\b(add|leave|write|post) (a |your )?(public )?(comment|reply)\b",
    re.IGNORECASE,
)

# Là où l'on étudie. Iris ne lit la page d'aucune autre application.
_APPS = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "brave.exe",
        "vivaldi.exe",
        "opera.exe",
        "firefox.exe",
        "arc.exe",
        "librewolf.exe",
        "zen.exe",
        "acrobat.exe",
        "acrord32.exe",
        "foxitpdfreader.exe",
        "foxitreader.exe",
        "okular.exe",
        "pdfxedit.exe",
        "sumatrapdf.exe",
        "winword.exe",
        "powerpnt.exe",
        "onenote.exe",
        "soffice.bin",
        "notion.exe",
        "obsidian.exe",
    }
)

_MAX_CHARS = 100_000
_MAX_FIELDS = 40
_MAX_LABEL_CHARS = 80
# Au-delà, c'est une rédaction ou du code, pas une réponse à vérifier.
_MAX_ANSWER_CHARS = 500

# Entourent la partie visible, le temps du nettoyage du texte.
_VISIBLE_START, _VISIBLE_END = "\ue001", "\ue002"
# Les icônes de beaucoup de sites occupent les mêmes caractères que nos repères.
_PRIVATE_CHARS = re.compile("[\ue000-\uf8ff]")
_LINE_BREAKS = str.maketrans({"\r": "\n", "\x0b": "\n", "\x0c": "\n", "\ufffc": " "})

# `ValueError` : comtypes la lève quand l'application répond par un objet vide.
_APP_ERRORS = (comtypes.COMError, OSError, ValueError)


@dataclass(frozen=True)
class _Document:
    window: PageWindow
    element: Any
    pattern: Any
    is_firefox: bool
    pdf: Path | None
    # Les cases « numéro de page » et « zoom » du lecteur de PDF ne sont pas des réponses.
    has_answers: bool
    # Élément qui porte l'adresse, `None` hors d'un navigateur.
    source: Any


class _PasswordOnPageError(Exception):
    """Page de connexion ou de paiement : ce n'est pas un cours."""


class WindowsPageReader:
    """Lit la page de la fenêtre active. À n'utiliser que depuis le fil qui l'a créé."""

    def __init__(self) -> None:
        """Ouvre l'accès."""
        self._automation, self._api = ui_automation.connect(
            transaction_timeout_ms=_TRANSACTION_TIMEOUT_MS
        )
        self._request = self._automation.CreateCacheRequest()
        for property_id in _CACHED_PROPERTIES:
            self._request.AddProperty(property_id)
        self._is_edit = self._of_type(_EDIT)
        self._is_text_or_edit = self._automation.CreateOrCondition(
            self._of_type(_TEXT), self._is_edit
        )
        self._document: _Document | None = None

    def active(self) -> PageWindow | None:
        """Fenêtre au premier plan, si c'est une application où l'on étudie."""
        try:
            window = win32gui.GetForegroundWindow()
            if not window or win32gui.IsIconic(window) or _process_name(window) not in _APPS:
                return None
            title = win32gui.GetWindowText(window)
            left, top, right, bottom = win32gui.GetWindowRect(window)
        except win32gui.error:
            return None
        return PageWindow((window, title), title, ScreenBox(left, top, right - left, bottom - top))

    def read(self, window: PageWindow) -> Page | None:
        """Contenu de la page, `None` si elle charge encore ou demande un mot de passe."""
        try:
            document = self._document
            if document is None or document.window.key != window.key:
                document = self._document = self._find_document(window)
            if document is None:
                return None
            read = self._read_elements if document.is_firefox else self._read_range
            # Relue à chaque fois : beaucoup de sites changent de page sans changer de titre.
            address = ui_automation.address_of(document.source) if document.source else ""
            return replace(read(document), pdf=document.pdf, address=address)
        except _PasswordOnPageError:
            return None
        except _APP_ERRORS:
            self._document = None
            return None

    def _of_type(self, control_type: int) -> Any:
        return self._automation.CreatePropertyCondition(_CONTROL_TYPE, control_type)

    def _find_document(self, window: PageWindow) -> _Document | None:
        """Document affiché qui contient le plus de texte : un PDF est un document dans un autre."""
        # Chrome n'ouvre ses pages qu'après cette première demande : la suivante aboutira.
        found = self._automation.ElementFromHandle(window.key[0]).FindAll(
            _DESCENDANTS, self._of_type(_DOCUMENT)
        )
        best: _Document | None = None
        longest = 0
        source: Any = None
        address = ""
        for index in range(found.Length):
            element = found.GetElement(index)
            raw = element.GetCurrentPattern(_TEXT_PATTERN)
            # L'adresse est celle de la page, pas celle du lecteur de PDF ou d'un cadre dedans.
            if source is None and ui_automation.is_displayed_page(element):
                source = element
                address = ui_automation.address_of(element)
            if element.CurrentIsOffscreen or not raw:
                continue
            pattern = raw.QueryInterface(self._api.IUIAutomationTextPattern)
            length = len(pattern.DocumentRange.GetText(_MAX_CHARS) or "")
            if length > longest:
                longest = length
                is_firefox = element.CurrentFrameworkId == _FIREFOX
                pdf, has_answers = local_pdf(address), not shows_pdf(window.title, address)
                best = _Document(window, element, pattern, is_firefox, pdf, has_answers, source)
        return best

    def _read_range(self, document: _Document) -> Page:
        """Chrome, Edge, Word… : le texte vient d'un bloc, avec ses retours à la ligne."""
        pattern = document.pattern
        text = pattern.DocumentRange.GetText(_MAX_CHARS) or ""
        cuts: list[tuple[int, int, str]] = []
        fields = []
        found = document.element.FindAllBuildCache(_DESCENDANTS, self._is_edit, self._request)
        for index in range(min(found.Length, _MAX_FIELDS)) if document.has_answers else ():
            element = found.GetElement(index)
            try:
                content = pattern.RangeFromChild(element)
                value = content.GetText(_MAX_CHARS) or ""
                start = self._length_before(pattern, content, _START)
            except _APP_ERRORS:
                # Champ dessiné hors du texte de la page.
                continue
            if _is_for_visitors(element):
                cuts.append((start, min(start + len(value), len(text)), ""))
                continue
            field = _answer_field(element, _clean(value))
            if field is not None and start + len(value) <= len(text):
                cuts.append((start, start + len(value), FIELD_MARK))
                fields.append((start, field))
        visible = pattern.GetVisibleRanges()
        if visible and visible.Length:
            first, last = visible.GetElement(0), visible.GetElement(visible.Length - 1)
            start = self._length_before(pattern, first, _START)
            end = self._length_before(pattern, last, _END)
            cuts += [(start, start, _VISIBLE_START), (end, end, _VISIBLE_END)]
        ordered = tuple(field for _, field in sorted(fields, key=lambda pair: pair[0]))
        return _page(document.window.title, _with_marks(text, cuts), ordered)

    @staticmethod
    def _length_before(pattern: Any, text_range: Any, side: int) -> int:
        before = pattern.DocumentRange
        before.MoveEndpointByRange(_END, text_range, side)
        return len(before.GetText(_MAX_CHARS) or "")

    def _read_elements(self, document: _Document) -> Page:
        """Firefox colle toutes les lignes : on reprend la page morceau par morceau."""
        found = document.element.FindAllBuildCache(
            _DESCENDANTS, self._is_text_or_edit, self._request
        )
        lines: list[str] = []
        fields: list[AnswerField] = []
        seen: list[int] = []
        previous = ""
        for index in range(found.Length):
            element = found.GetElement(index)
            get = element.GetCachedPropertyValue
            if get(_CONTROL_TYPE) == _EDIT:
                value = str(get(_VALUE) or "")
                if _is_for_visitors(element):
                    # Firefox répète ensuite ce qui y est écrit.
                    previous = value
                    continue
                field = _answer_field(element, value)
                # Firefox répète ensuite le contenu du champ comme un texte ordinaire.
                line, previous = (value, value) if field is None else (FIELD_MARK, value)
                if field is not None:
                    fields.append(field)
            else:
                line = _PRIVATE_CHARS.sub(" ", str(get(_NAME) or "")).strip()
                # Un titre contient un texte du même nom.
                if not line or line == previous:
                    continue
                previous = line
            if not get(_IS_OFFSCREEN):
                seen.append(len(lines))
            lines.append(line)
        if seen:
            lines[seen[0]] = _VISIBLE_START + lines[seen[0]]
            lines[seen[-1]] += _VISIBLE_END
        return _page(document.window.title, "\n".join(lines)[:_MAX_CHARS], tuple(fields))


def _is_for_visitors(element: Any) -> bool:
    """Recherche, adresse e-mail, commentaire : ni un exercice, ni un texte à garder."""
    get = element.GetCachedPropertyValue
    if get(_IS_PASSWORD):
        raise _PasswordOnPageError
    label = str(get(_NAME) or "").strip()
    return get(_ARIA_ROLE) == _SEARCH_ROLE or _VISITOR_LABEL.search(label) is not None


def _answer_field(element: Any, value: str) -> AnswerField | None:
    """Champ de réponse, `None` pour un long texte."""
    get = element.GetCachedPropertyValue
    value = value.strip()
    if len(value) > _MAX_ANSWER_CHARS:
        return None
    label = str(get(_NAME) or "").strip()[:_MAX_LABEL_CHARS]
    return AnswerField(label, value, has_focus=bool(get(_HAS_FOCUS)))


def _with_marks(text: str, cuts: list[tuple[int, int, str]]) -> str:
    """Remplace chaque morceau `(début, fin)` par son repère."""
    # Même longueur : les positions restent justes.
    text = _PRIVATE_CHARS.sub(" ", text)
    for start, end, mark in sorted(cuts, reverse=True):
        text = text[:start] + mark + text[end:]
    return text


def _page(title: str, marked: str, fields: tuple[AnswerField, ...]) -> Page:
    text = _clean(marked)
    start = max(0, text.find(_VISIBLE_START))
    text = text.replace(_VISIBLE_START, "")
    end = text.find(_VISIBLE_END)
    text = text.replace(_VISIBLE_END, "")
    return Page(title, text, fields, (start, len(text) if end < 0 else end))


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").translate(_LINE_BREAKS)
    return re.sub(r"[ \t\u00a0]*\n\s*", "\n", text)


def _process_name(window: int) -> str:
    _thread_id, process_id = win32process.GetWindowThreadProcessId(window)
    return _name_of(process_id)


@lru_cache(maxsize=64)
def _name_of(process_id: int) -> str:
    try:
        return str(psutil.Process(process_id).name()).lower()
    except psutil.Error:
        return ""
