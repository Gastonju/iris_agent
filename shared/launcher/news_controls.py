"""Ce que l'onglet « Actualité » lit du Portfolio, sans connaître le module."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Protocol


class HeadlineItem(Protocol):
    """Titre d'un article, avec son adresse déjà vérifiée."""

    @property
    def day(self) -> date:
        """Jour où il a été relevé."""
        ...

    @property
    def site(self) -> str:
        """Nom du site."""
        ...

    @property
    def title(self) -> str:
        """Le titre."""
        ...

    @property
    def address(self) -> str:
        """Adresse de l'article."""
        ...


class AttentionItem(Protocol):
    """Ce que la presse dit d'un sujet. Les parts sont des titres pour mille titres."""

    @property
    def topic(self) -> str:
        """Lequel, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def stage(self) -> str:
        """Où en est l'attention, parmi `news_page.STAGE_LABELS`."""
        ...

    @property
    def share(self) -> float:
        """Sa part ces quatre dernières semaines."""
        ...

    @property
    def usual_share(self) -> float:
        """Sa part le reste de l'année."""
        ...

    @property
    def months(self) -> Sequence[float]:
        """Sa part par bloc de quatre semaines, du plus ancien au plus récent."""
        ...

    @property
    def sites(self) -> int:
        """Sites qui en ont parlé cette semaine."""
        ...

    @property
    def headlines(self) -> Sequence[HeadlineItem]:
        """Quelques titres de la semaine."""
        ...


class MoveItem(Protocol):
    """Ce qu'un prix a fait depuis le début d'un événement."""

    @property
    def gain(self) -> float:
        """Son évolution : 0,1 pour une hausse de 10 %."""
        ...

    @property
    def world(self) -> float:
        """Celle du fonds Monde entre les mêmes jours."""
        ...

    @property
    def verdict(self) -> str:
        """Ce que cela dit de l'hypothèse, parmi `news_page.VERDICT_LABELS`."""
        ...


class EffectItem(Protocol):
    """Une hypothèse sur un sujet."""

    @property
    def topic(self) -> str:
        """Lequel, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def rises(self) -> bool:
        """La hausse est attendue."""
        ...

    @property
    def moves(self) -> Mapping[Any, MoveItem]:
        """Ce que son prix a fait, par devise. Vide si rien n'est mesurable."""
        ...


class EventItem(Protocol):
    """Un événement dont la presse parle."""

    @property
    def event(self) -> str:
        """Lequel, parmi `news_page.EVENT_TEXTS`."""
        ...

    @property
    def stage(self) -> str:
        """Où en est l'attention, parmi `news_page.STAGE_LABELS`."""
        ...

    @property
    def since(self) -> date:
        """Jour où la presse s'est mise à en parler chaque semaine."""
        ...

    @property
    def sites(self) -> int:
        """Sites qui en ont parlé cette semaine."""
        ...

    @property
    def headlines(self) -> Sequence[HeadlineItem]:
        """Quelques titres de la semaine. Jamais vide."""
        ...

    @property
    def effects(self) -> Sequence[EffectItem]:
        """Les hypothèses."""
        ...


class NewsBookItem(Protocol):
    """Tout ce qu'Iris sait de la presse."""

    @property
    def read_until(self) -> date:
        """Dernier jour lu."""
        ...

    @property
    def titles(self) -> int:
        """Titres différents lus cette semaine."""
        ...

    @property
    def sites(self) -> int:
        """Sites qui les ont publiés."""
        ...

    @property
    def attention(self) -> Sequence[AttentionItem]:
        """Les sujets suivis."""
        ...

    @property
    def events(self) -> Sequence[EventItem]:
        """Les événements en cours."""
        ...

    @property
    def companies(self) -> Mapping[str, Sequence[HeadlineItem]]:
        """Titres qui citent une société des idées, par `IdeaItem.company`."""
        ...
