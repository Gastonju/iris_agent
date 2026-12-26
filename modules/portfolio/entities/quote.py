"""Dernier cours connu d'un titre, et taux de change pour le comparer à des comptes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.daily_price import PriceKind


@dataclass(frozen=True)
class Quote:
    """Cours d'un titre, avec ce qu'il faut savoir pour le multiplier par un nombre d'actions.

    Attributes:
        price: Prix d'un titre, dans `currency`.
        currency: Devise, en trois lettres.
        day: Séance à laquelle il se rapporte.
        kind: Ce que ce prix représente vraiment.
        source: Fournisseur du cours.
        jumps: Sauts de prix expliqués ou non, `None` si personne ne les a cherchés.
        one_share: Vrai si un titre vaut une action. Un certificat étranger en représente souvent
            plusieurs, ou une fraction, et ce nombre n'est publié nulle part.
    """

    price: Decimal
    currency: str
    day: date
    kind: PriceKind
    source: str
    jumps: tuple[PriceJump, ...] | None = None
    one_share: bool = True


@dataclass(frozen=True)
class ExchangeRate:
    """Taux de change d'un jour : une unité de `base` vaut `rate` unités de `target`."""

    base: str
    target: str
    rate: Decimal
    day: date
    source: str
