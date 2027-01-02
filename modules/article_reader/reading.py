"""Ce qu'Iris lit et ce qu'elle en retient : texte source, points, problèmes possibles.

Le texte est exclu des `repr` : il vient des documents de l'utilisateur et ne
doit jamais finir dans un log (voir `security.md`).
"""

from __future__ import annotations

import bisect
import logging
import re
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cached_property
from threading import Event
from typing import NamedTuple

from shared.ask_ai import AiError
from shared.figure_explainer import FIGURE_NOTE, Figures
from shared.quotes import QuoteFinder

logger = logging.getLogger(__name__)

_PAGE_SEPARATOR = "\n"


class ReadingMode(StrEnum):
    """Ce que l'utilisateur a demandé."""

    SUMMARY = "summary"
    EXPLANATION = "explanation"


class PointKind(StrEnum):
    """Nature d'un point. Les valeurs sont aussi celles demandées à l'IA."""

    FACT = "fait"
    OPINION = "avis"
    IDEA = "idee"
    WORD = "mot"


class Problem(StrEnum):
    """Raison pour laquelle Iris n'a pas pu répondre."""

    NO_KEY = "no_key"
    OFFLINE = "offline"
    LIMIT_REACHED = "limit_reached"
    FAILED = "failed"
    UNREADABLE = "unreadable"
    PAGE_LEFT = "page_left"
    PROTECTED = "protected"
    SCANNED = "scanned"
    TOO_LONG = "too_long"
    NO_READER = "no_reader"
    NOT_ALLOWED = "not_allowed"
    CANCELLED = "cancelled"


class ReadingError(Exception):
    """Lecture impossible. Ne transporte jamais le texte lu."""

    def __init__(self, problem: Problem) -> None:
        """Retient la raison, traduite en message par le panneau."""
        super().__init__(problem.value)
        self.problem = problem


@dataclass(frozen=True)
class ReadingPoint:
    """Un point du résumé ou de l'explication.

    `quote` est la phrase du texte source qui le justifie, vide si l'IA n'en a
    pas donné une qui existe vraiment. `page` vaut 0 si elle est inconnue.
    `from_figure` : le point vient d'une image, que l'IA a pu mal lire.
    """

    kind: PointKind
    text: str = field(repr=False)
    quote: str = field(default="", repr=False)
    page: int = 0
    from_figure: bool = False


@dataclass(frozen=True)
class Reading:
    """Résultat affiché.

    `complete` est faux si la lecture s'est arrêtée avant la fin ; `last_page`
    est alors la dernière page lue, 0 si les pages sont inconnues. `is_sorted` est faux
    si l'IA n'a pas pu choisir les points les plus importants. `language` est la
    langue dans laquelle il est écrit. `is_excerpt` : voir `SourceText`. `figures`
    et `figures_seen` : schémas du document, et ceux dont il tient compte ;
    `figures_missing` : voir `SourceText`.
    """

    headline: str = field(repr=False)
    points: tuple[ReadingPoint, ...]
    complete: bool = True
    last_page: int = 0
    language: str = "fr"
    is_excerpt: bool = False
    figures: int = 0
    figures_seen: int = 0
    figures_missing: bool = False
    is_sorted: bool = True


@dataclass(frozen=True)
class Answer:
    """Réponse à une question. `in_text` est faux si l'IA a répondu avec ses connaissances.

    `quote`, `page` et `from_figure` : voir `ReadingPoint`.
    """

    text: str = field(repr=False)
    quote: str = field(default="", repr=False)
    page: int = 0
    in_text: bool = True
    from_figure: bool = False


class Origin(NamedTuple):
    """D'où vient une phrase donnée par l'IA (voir `ReadingPoint`)."""

    quote: str
    page: int
    from_figure: bool = False


@dataclass(frozen=True)
class Exchange:
    """Une question de l'utilisateur et la réponse reçue."""

    question: str = field(repr=False)
    answer: Answer


@dataclass(frozen=True)
class SourceText:
    """Texte à lire, page par page. `numbered` si les pages sont celles du document.

    `is_excerpt` si le site ne montre que le début d'un article réservé à ses abonnés.
    `figures` : schémas du document, à faire expliquer par l'IA. `figures_missing` : le site
    ne les a pas donnés. `illustration` : ce que montre une image qui n'apprend rien, vide sinon.
    """

    pages: tuple[str, ...] = field(repr=False)
    numbered: bool = False
    is_excerpt: bool = False
    figures: Figures | None = None
    figures_missing: bool = False
    illustration: str = field(default="", repr=False)

    def with_figures(self, pages: Collection[int] | None, cancelled: Event) -> SourceText:
        """Le même texte, où l'IA a expliqué les schémas de `pages` (tout le document : `None`).

        Bloquant. Sans réponse de l'IA, le texte reste tel quel.
        """
        if self.figures is None:
            return self
        try:
            self.figures.explain(pages, cancelled=cancelled)
        except AiError as error:
            logger.info("Schémas non regardés : %s.", error.problem)
        return replace(self, pages=self.figures.added_to(self.pages))

    @cached_property
    def text(self) -> str:
        """Texte complet."""
        return _PAGE_SEPARATOR.join(self.pages)

    @cached_property
    def _page_starts(self) -> list[int]:
        starts = [0]
        for page in self.pages[:-1]:
            starts.append(starts[-1] + len(page) + len(_PAGE_SEPARATOR))
        return starts

    @cached_property
    def _quotes(self) -> QuoteFinder:
        return QuoteFinder(self.text)

    @cached_property
    def _figure_notes(self) -> list[re.Match[str]]:
        return list(FIGURE_NOTE.finditer(self.text))

    @property
    def figure_counts(self) -> tuple[int, int]:
        """Figures repérées dans le document, et celles que l'IA a regardées."""
        if self.figures is None:
            return 0, 0
        return len(self.figures.pages), len(self.figures.seen)

    def page_at(self, offset: int) -> int:
        """Numéro de la page contenant ce caractère, 0 si les pages sont inconnues."""
        return bisect.bisect_right(self._page_starts, offset) if self.numbered else 0

    def find_quote(self, quote: object) -> Origin:
        """Retrouve une citation, même si la mise en page ou les symboles diffèrent.

        Args:
            quote: Phrase donnée par l'IA.

        Returns:
            La phrase telle qu'elle est écrite dans le texte. Vide si elle n'y est pas,
            ou si elle vient de l'explication d'un schéma.
        """
        span = self._quotes.find(quote) if isinstance(quote, str) else None
        if span is None:
            return Origin("", 0)
        start, end = span
        if any(note.start() < end and start < note.end() for note in self._figure_notes):
            return Origin("", self.page_at(start), from_figure=True)
        return Origin(" ".join(self.text[start:end].split()), self.page_at(start))
