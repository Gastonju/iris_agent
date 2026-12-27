"""Actions qu'un dirigeant achète ou vend dans sa propre société.

Aucun nom de personne n'est gardé : seul compte ce que font les dirigeants, pas qui ils sont.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class TradeKind(StrEnum):
    """Sens de l'opération, en bourse et à un prix payé."""

    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True)
class InsiderTrade:
    """Opérations d'un dirigeant ou d'un administrateur, le même jour et dans le même sens.

    Ce qu'il détient lui-même et ce qu'il détient à travers un fonds sont deux opérations.

    Attributes:
        day: Jour de l'opération.
        kind: Achat ou vente.
        who: Marque de la personne, pour compter les gens sans les nommer. Elle vient de son numéro
            public à la SEC, où son nom figure de toute façon.
        value: Montant approché, en dollars.
        is_planned: Vrai si un calendrier la prévoyait à l'avance.
        is_indirect: Vrai si les titres sont à un fonds, une société ou un proche. Plusieurs
            dirigeants déclarent alors parfois la même opération.
    """

    day: date
    kind: TradeKind
    who: str
    value: int
    is_planned: bool
    is_indirect: bool = False


@dataclass(frozen=True)
class FollowedInsiders:
    """Une société suivie.

    Attributes:
        since: Premier jour dont toutes les déclarations ont été lues.
        has_filed: Vrai si l'un de ses dirigeants a déjà fait une déclaration, même sans achat ni
            vente. Ceux des groupes d'Europe, du Canada ou de Corée en sont dispensés : leur silence
            ne veut rien dire.
        trades: Ses opérations, de la plus ancienne à la plus récente. Certaines, déclarées très en
            retard, sont d'avant `since`.
    """

    since: date
    has_filed: bool
    trades: tuple[InsiderTrade, ...]


@dataclass(frozen=True)
class InsiderBook:
    """Toutes ces sociétés.

    Attributes:
        until: Dernier jour dont les déclarations ont été lues.
        companies: Chacune par son numéro à la SEC.
    """

    until: date
    companies: Mapping[str, FollowedInsiders]


@dataclass(frozen=True)
class InsiderSide:
    """Ceux qui ont acheté, ou ceux qui ont vendu.

    Attributes:
        people: Leur nombre.
        value: Montant approché, en dollars.
        planned: Part de ce montant prévue à l'avance, 0,8 pour 80 %.
    """

    people: int
    value: int
    planned: float


@dataclass(frozen=True)
class InsiderSummary:
    """Ce que les dirigeants d'une société ont fait depuis un jour donné.

    Attributes:
        since: Premier jour compté.
        until: Dernier jour compté.
        buyers: Ceux qui ont acheté, `None` si personne ne l'a fait.
        sellers: Ceux qui ont vendu, `None` si personne ne l'a fait.
    """

    since: date
    until: date
    buyers: InsiderSide | None
    sellers: InsiderSide | None
