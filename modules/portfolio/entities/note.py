"""Pourquoi la personne a un titre, écrit par elle, et ce que son cours a fait depuis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Une phrase, pas un journal : une raison courte se vérifie.
LONGEST_NOTE = 200


@dataclass(frozen=True)
class Note:
    """Une raison. Son contenu ne sort jamais du PC, et ne va dans aucun journal.

    Attributes:
        isin: Code du titre.
        why: Pourquoi la personne l'a.
        doubt: Ce qui la ferait changer d'avis. Peut être vide, comme `why`, mais pas les deux.
        written_on: Jour où elle l'a écrit la première fois. Une correction ne le change pas :
            sinon, ce qui s'est passé depuis repartirait de zéro.
        checked_on: Dernier jour où elle l'a corrigé, ou relu et confirmé.
    """

    isin: str
    why: str = field(repr=False)
    doubt: str = field(repr=False)
    written_on: date
    checked_on: date


@dataclass(frozen=True)
class FollowedNote:
    """Une raison, et ce qui s'est passé depuis.

    Attributes:
        note: Elle.
        own: Évolution du cours du titre depuis, dans la devise de la personne. `None` s'il est trop
            tôt, ou sans cours comparable.
        world: Celle d'un fonds Monde.
        is_stale: Vrai s'il est temps de la relire.
    """

    note: Note
    own: float | None
    world: float | None
    is_stale: bool
