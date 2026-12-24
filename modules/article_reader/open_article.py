"""L'article que l'utilisateur a devant lui, dans son navigateur.

Windows : UI Automation, l'accès prévu pour les lecteurs d'écran. Linux et macOS : pas
encore implémentés. Le texte ne sort d'ici que par la valeur de retour de `read`.
"""

from __future__ import annotations

import platform
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urldefrag

from modules.article_reader.open_pdf import CHROMIUM_BROWSERS, ReaderWindow, process_name
from modules.article_reader.reading import Problem, ReadingError, SourceText
from modules.article_reader.web_article import (
    PageTexts,
    article_text,
    is_cut_short,
    may_be_article,
)
from shared import ui_automation

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_TEXT_PATTERN_ID = 10014
_CONTROL_TYPE_PROPERTY_ID = 30003
_AUTOMATION_ID_PROPERTY_ID = 30011
_ARIA_ROLE_PROPERTY_ID = 30101
_DOCUMENT_CONTROL_TYPE_ID = 50030
_SEARCH_DESCENDANTS = 4

_TRANSACTION_TIMEOUT_MS = 5000
_BROWSERS = CHROMIUM_BROWSERS | {"arc.exe", "firefox.exe", "librewolf.exe", "zen.exe"}
_ARTICLE_ROLE, _MAIN_ROLE = "article", "main"
# Chaque commentaire ou message d'un fil porte parfois ce repère : l'article vient avant.
_MAX_ARTICLES = 100
# Lecteur PDF de Firefox : il ne donne le texte que des pages proches de celle affichée.
_FIREFOX_PDF_VIEWER_ID = "viewerContainer"


@dataclass(frozen=True)
class OpenArticle:
    """Article affiché dans une fenêtre. Son texte est relu au moment du clic, jamais gardé."""

    window_id: int
    title: str = field(repr=False)
    address: str = field(repr=False)


class ArticlePages(Protocol):
    """Accès aux articles affichés par un navigateur (Strategy, une implémentation par OS)."""

    def find(self, window: ReaderWindow) -> OpenArticle | None:
        """Cherche un article dans `window`. Peut être lent : jamais sur le fil Qt."""
        ...

    def read(self, article: OpenArticle) -> SourceText:
        """Lit l'article, s'il est toujours affiché.

        Raises:
            ReadingError: L'utilisateur a changé de page, ou elle n'a plus d'article.
        """
        ...


class _WindowsArticlePages:
    """À n'utiliser que depuis un seul et même fil (règle COM)."""

    def __init__(self) -> None:
        self._automation: Any = None
        self._api: Any = None

    def find(self, window: ReaderWindow) -> OpenArticle | None:
        if process_name(window.window_id) not in _BROWSERS:
            return None
        title, address, texts = self._page(window.window_id)
        if not article_text(address, texts):
            return None
        return OpenArticle(window.window_id, title, address)

    def read(self, article: OpenArticle) -> SourceText:
        title, address, texts = self._page(article.window_id)
        # L'utilisateur a pu changer d'onglet : ne jamais lire une autre page. Beaucoup de
        # sites modifient leur adresse ou leur titre après coup, rarement les deux.
        is_same_address = urldefrag(address).url == urldefrag(article.address).url
        if not is_same_address and title != article.title:
            raise ReadingError(Problem.PAGE_LEFT)
        text = article_text(address, texts)
        if not text:
            raise ReadingError(Problem.UNREADABLE)
        return SourceText((text,), is_excerpt=is_cut_short(texts))

    def _page(self, window_id: int) -> tuple[str, str, PageTexts]:
        """Titre, adresse et textes de la page affichée, vides si ce n'est pas un article."""
        import comtypes

        nothing = "", "", PageTexts((), "", "")
        try:
            if self._automation is None:
                self._automation, self._api = ui_automation.connect(
                    transaction_timeout_ms=_TRANSACTION_TIMEOUT_MS
                )
            page = self._displayed_page(window_id)
            if page is None:
                return nothing
            address = ui_automation.address_of(page)
            if not may_be_article(address) or self._is_firefox_pdf(page):
                return nothing
            return str(page.CurrentName or ""), address, self._texts(page)
        # `ValueError` : comtypes la lève quand l'application répond par un objet vide.
        except (comtypes.COMError, OSError, ValueError):
            return nothing

    def _displayed_page(self, window_id: int) -> Any:
        window = self._automation.ElementFromHandle(window_id)
        documents = self._with(window, _CONTROL_TYPE_PROPERTY_ID, _DOCUMENT_CONTROL_TYPE_ID)
        return next(filter(ui_automation.is_displayed_page, documents), None)

    def _is_firefox_pdf(self, page: Any) -> bool:
        condition = self._automation.CreatePropertyCondition(
            _AUTOMATION_ID_PROPERTY_ID, _FIREFOX_PDF_VIEWER_ID
        )
        return bool(page.FindFirst(_SEARCH_DESCENDANTS, condition))

    def _texts(self, page: Any) -> PageTexts:
        raw = page.GetCurrentPattern(_TEXT_PATTERN_ID)
        pattern = raw.QueryInterface(self._api.IUIAutomationTextPattern)
        articles = self._with(page, _ARIA_ROLE_PROPERTY_ID, _ARTICLE_ROLE)[:_MAX_ARTICLES]
        mains = self._with(page, _ARIA_ROLE_PROPERTY_ID, _MAIN_ROLE)[:1]
        return PageTexts(
            articles=tuple(_text_of(element, pattern) for element in articles),
            main="".join(_text_of(element, pattern) for element in mains),
            whole=str(pattern.DocumentRange.GetText(-1) or ""),
        )

    def _with(self, element: Any, property_id: int, value: object) -> list[Any]:
        """Éléments, sous `element`, dont cette propriété a cette valeur."""
        condition = self._automation.CreatePropertyCondition(property_id, value)
        found = element.FindAll(_SEARCH_DESCENDANTS, condition)
        return [found.GetElement(index) for index in range(found.Length)]


class _UnsupportedArticlePages:
    """Linux et macOS : pas encore implémenté."""

    def find(self, window: ReaderWindow) -> OpenArticle | None:
        del window
        return None

    def read(self, article: OpenArticle) -> SourceText:
        del article
        raise ReadingError(Problem.UNREADABLE)


def article_pages() -> ArticlePages:
    """Choisit l'implémentation selon l'OS courant."""
    if platform.system() == "Windows":
        return _WindowsArticlePages()
    return _UnsupportedArticlePages()


def _text_of(element: Any, pattern: Any) -> str:
    import comtypes

    try:
        return str(pattern.RangeFromChild(element).GetText(-1) or "")
    except (comtypes.COMError, OSError, ValueError):
        # Partie masquée de la page : elle n'a pas de texte.
        return ""
