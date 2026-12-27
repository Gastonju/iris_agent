"""Écriture et relecture du fichier de la presse, préparé une fois par nuit pour tout le monde.

Il ne contient que des comptes, des mesures, et quelques titres avec l'adresse de leur article. Une
seule valeur impossible, ou une adresse douteuse, et il est refusé en entier.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import date, timedelta
from typing import Any

from modules.portfolio.adapters.typed_json import (
    plain,
    require,
    require_different,
    require_version,
    typed,
)
from modules.portfolio.entities.news import (
    Attention,
    EventReport,
    Headline,
    NewsBook,
    is_article_address,
)

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_PER_THOUSAND = 1000
_HEADLINES_WINDOW = timedelta(days=7)
_MOST_HEADLINES = 5
_LONGEST_EVENT = timedelta(days=366)


class UnreadableNews(ValueError):
    """Le fichier de la presse n'a pas la forme attendue."""


def write_news(book: NewsBook) -> dict[str, Any]:
    """Prépare la presse pour un fichier JSON.

    Args:
        book: Ce qui a été mesuré.
    """
    return {"version": VERSION, "book": plain(asdict(book))}


def read_news(content: Any, today: date) -> NewsBook:
    """Relit la presse, et vérifie tout ce que la page va montrer ou ouvrir.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableNews: Le fichier est abîmé, incomplet, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"book"})
        book: NewsBook = typed(NewsBook, content["book"])
        # Toutes ses hypothèses peuvent porter sur des sujets que cet Iris ne connaît pas encore.
        book = replace(book, events=tuple(report for report in book.events if report.effects))
        _check_book(book, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableNews(f"{type(error).__name__} : {error}") from error
    return book


def _check_book(book: NewsBook, today: date) -> None:
    require(book.read_until <= today, "date impossible")
    require(book.titles > 0 and book.sites > 0, "aucun titre lu")
    require(bool(book.attention), "aucun sujet")
    require_different([found.topic for found in book.attention], "sujet en double")
    require_different([report.event for report in book.events], "événement en double")
    for found in book.attention:
        _check_attention(found, book.read_until)
    for report in book.events:
        _check_event(report, book.read_until)
    for headlines in book.companies.values():
        require(bool(headlines), "société sans titre")
        _check_headlines(headlines, book.read_until)


def _check_attention(found: Attention, last: date) -> None:
    require(bool(found.months), "aucun mois mesuré")
    shares = (found.share, found.usual_share, *found.months)
    require(all(0 <= share <= _PER_THOUSAND for share in shares), "part impossible")
    require(found.sites >= 0, "nombre de sites impossible")
    _check_headlines(found.headlines, last)


def _check_event(report: EventReport, last: date) -> None:
    require(last - _LONGEST_EVENT <= report.since <= last, "début impossible")
    require(0 < report.share <= _PER_THOUSAND and report.sites > 0, "part impossible")
    # Un événement est un fait rapporté : sans article à ouvrir, il n'est pas montré.
    require(bool(report.headlines), "événement sans article")
    _check_headlines(report.headlines, last)
    require_different([effect.topic for effect in report.effects], "hypothèse en double")
    moves = [move for effect in report.effects for move in effect.moves.values()]
    require(all(move.gain >= -1 and move.world >= -1 for move in moves), "évolution impossible")


def _check_headlines(headlines: Sequence[Headline], last: date) -> None:
    require(len(headlines) <= _MOST_HEADLINES, "trop de titres")
    for headline in headlines:
        require(last - _HEADLINES_WINDOW < headline.day <= last, "article hors de la semaine")
        require(bool(headline.title.strip()), "titre vide")
        require(is_article_address(headline.address, headline.site), "adresse douteuse")
