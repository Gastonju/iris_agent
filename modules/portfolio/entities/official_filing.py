"""Ce qu'une société américaine a déclaré à la SEC en dehors de ses comptes, sans le texte."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class OfficialFiling:
    """Une déclaration : un évènement (8-K), ou un retard de comptes (NT 10-Q, NT 10-K).

    Attributes:
        day: Jour où la SEC l'a reçue.
        form: Nom du formulaire.
        items: Numéro de ses rubriques, comme « 2.05 ». Vide pour un retard.
        source: Sa page officielle.
    """

    day: date
    form: str
    items: tuple[str, ...]
    source: str


@dataclass(frozen=True)
class FilingList:
    """Déclarations d'une société sur un an, telles qu'elles étaient le jour où Iris les a lues."""

    read_on: date
    filings: tuple[OfficialFiling, ...]
