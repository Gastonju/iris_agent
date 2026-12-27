"""Ce dont parle la presse : l'attention portée à chaque sujet, et les événements en cours.

Un sujet dont on parle n'est pas un sujet qui rapporte. Un événement est un fait, rapporté par des
titres ; ses effets sur les prix ne sont que des hypothèses, comparées à ce que les prix ont fait.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from urllib.parse import urlsplit

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import Topic


class Stage(StrEnum):
    """Où en est l'attention portée à un sujet. Ne dit rien de ce qu'il vaut."""

    # Encore peu de titres, mais deux fois plus que d'habitude.
    EMERGING = "emerging"
    # Beaucoup de titres, et deux fois plus que d'habitude.
    ACCELERATING = "accelerating"
    # On en parle plus que jamais cette année, et le prix a déjà pris plus de la moitié.
    OVERHEATED = "overheated"
    # Beaucoup de titres, comme d'habitude : tout le monde est déjà au courant.
    MAINSTREAM = "mainstream"
    STEADY = "steady"
    DECLINING = "declining"


class Event(StrEnum):
    """Événements suivis. La liste est fixe, comme les hypothèses qui vont avec."""

    OIL_ROUTE = "oil_route"
    AI_SPENDING = "ai_spending"
    RATE_CUTS = "rate_cuts"
    RATE_HIKES = "rate_hikes"
    TRADE_WAR = "trade_war"
    CHIP_CURBS = "chip_curbs"
    REARMAMENT = "rearmament"


class Verdict(StrEnum):
    """Ce que les prix ont fait d'une hypothèse, depuis le début de l'événement."""

    AS_EXPECTED = "as_expected"
    OPPOSITE = "opposite"
    # Le hasard seul en fait autant une fois sur trois : un signe, pas une conclusion.
    LEANS_EXPECTED = "leans_expected"
    LEANS_OPPOSITE = "leans_opposite"
    # Le mouvement ne dépasse pas ce que ce prix fait d'habitude.
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class Headline:
    """Titre d'un article. Son texte n'est ni lu ni gardé.

    Attributes:
        day: Jour où il a été relevé.
        site: Nom du site, comme `reuters.com`.
        title: Le titre.
        address: Adresse de l'article, sur ce site.
    """

    day: date
    site: str
    title: str
    address: str


@dataclass(frozen=True)
class Attention:
    """Ce que la presse dit d'un sujet.

    Attributes:
        topic: Le sujet.
        stage: Où en est l'attention.
        share: Titres sur ce sujet, pour mille titres, ces quatre dernières semaines.
        usual_share: La même part, le reste de l'année.
        months: La même part, par bloc de quatre semaines, du plus ancien au plus récent.
        sites: Nombre de sites différents qui en ont parlé ces sept derniers jours.
        headlines: Quelques titres de ces sept jours, le plus récent en premier.
    """

    topic: Topic
    stage: Stage
    share: float
    usual_share: float
    months: tuple[float, ...]
    sites: int
    headlines: tuple[Headline, ...]


@dataclass(frozen=True)
class Move:
    """Ce qu'un prix a fait depuis le début d'un événement, dans une devise.

    Attributes:
        gain: Son évolution : 0,1 pour une hausse de 10 %.
        world: Celle du fonds Monde entre les mêmes jours.
        verdict: Ce que cela dit de l'hypothèse, une fois retirés les mouvements de la bourse.
    """

    gain: float
    world: float
    verdict: Verdict


@dataclass(frozen=True)
class Effect:
    """Hypothèse : cet événement devrait faire monter, ou baisser, ce sujet.

    Attributes:
        topic: Le sujet.
        rises: Vrai si la hausse est attendue.
        moves: Ce que son prix a vraiment fait, par devise. Vide si rien n'est mesurable.
    """

    topic: Topic
    rises: bool
    moves: Mapping[Currency, Move]


@dataclass(frozen=True)
class EventReport:
    """Un événement dont la presse parle en ce moment.

    Attributes:
        event: Lequel.
        stage: Où en est l'attention, comme pour un sujet.
        since: Jour où la presse s'est mise à en parler chaque semaine.
        share: Titres sur cet événement, pour mille titres, ces sept derniers jours.
        sites: Nombre de sites différents qui en ont parlé ces sept derniers jours.
        headlines: Quelques titres de ces sept jours, le plus récent en premier. Jamais vide.
        effects: Les hypothèses, et ce que les prix ont fait.
    """

    event: Event
    stage: Stage
    since: date
    share: float
    sites: int
    headlines: tuple[Headline, ...]
    effects: tuple[Effect, ...]


@dataclass(frozen=True)
class NewsBook:
    """Tout ce qui est publié sur la presse.

    Attributes:
        read_until: Dernier jour de presse lu.
        titles: Titres différents lus ces sept derniers jours.
        sites: Nombre de sites différents qui les ont publiés.
        attention: Les sujets suivis dans la presse.
        events: Les événements en cours, celui dont on parle le plus en premier.
        companies: Titres qui citent une société des idées, par numéro ou code de la société.
    """

    read_until: date
    titles: int
    sites: int
    attention: tuple[Attention, ...]
    events: tuple[EventReport, ...]
    companies: Mapping[str, tuple[Headline, ...]]


def is_article_address(address: str, site: str) -> bool:
    """Vrai pour une adresse sûre et ordinaire de ce site, la seule sorte qu'Iris peut ouvrir.

    Args:
        address: Adresse de l'article.
        site: Nom du site annoncé avec lui.
    """
    if not address.isascii() or not address.isprintable() or " " in address:
        return False
    try:
        parts = urlsplit(address)
        host, is_plain = parts.hostname or "", parts.username is None and parts.port is None
    except ValueError:
        return False
    return is_plain and parts.scheme == "https" and f".{host}".endswith(f".{site}")
