"""Ce que la personne possède, et ce que cela vaut. Rien de tout cela ne quitte son PC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.security import SecurityKind


@dataclass(frozen=True)
class Purchase:
    """Un achat, tel que la personne l'a entré ou importé.

    Attributes:
        key: Numéro de la ligne sur ce PC, pour la corriger ou la retirer.
        isin: Code du titre.
        name: Son nom.
        kind: Sa nature.
        quantity: Nombre de titres. Un courtier peut en vendre une fraction.
        price: Prix payé pour un titre, sans les frais, dans `currency`.
        currency: Devise payée, en trois lettres.
        day: Jour de l'achat, `None` si la personne ne s'en souvient pas.
        entered_on: Jour où la ligne a été entrée. Une division d'actions plus récente n'est sans
            doute pas comptée dans `quantity`.
    """

    key: str
    isin: str
    name: str
    kind: SecurityKind
    quantity: float
    price: float
    currency: str
    day: date | None
    entered_on: date


class Place(StrEnum):
    """Où se trouve ce que contient un titre."""

    UNITED_STATES = "united_states"
    EURO_AREA = "euro_area"
    # Europe hors zone euro, ou les deux mélangées.
    EUROPE = "europe"
    ASIA = "asia"
    EMERGING = "emerging"
    WORLD = "world"
    ELSEWHERE = "elsewhere"
    RAW_MATERIALS = "raw_materials"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Exposure:
    """De quelle monnaie et de quel endroit dépend la valeur d'un titre.

    La devise dans laquelle il s'achète n'en dit rien : un ETF S&P 500 acheté en euros à Paris
    contient des dollars.

    Attributes:
        place: L'endroit.
        currency: La monnaie, `None` s'il y en a plusieurs ou si Iris ne sait pas.
        is_hedged: Vrai si le fonds annule les mouvements des autres monnaies.
    """

    place: Place
    currency: str | None = None
    is_hedged: bool = False


@dataclass(frozen=True)
class LineGain:
    """Ce qu'une ligne a gagné ou perdu depuis l'achat, sans les dividendes ni les frais.

    Attributes:
        amount: Gain, dans `currency`.
        share: Le même, en part de ce qui a été payé.
        currency: Devise du calcul : celle choisie, ou celle payée si une date d'achat manque.
        from_price: Part du gain qui vient du titre lui-même, dans sa propre monnaie.
        from_exchange: Part qui vient du mouvement de cette monnaie. `None` pour les deux si l'achat
            n'a pas de date, ou si le titre dépend de plusieurs monnaies.
    """

    amount: float
    share: float
    currency: str
    from_price: float | None = None
    from_exchange: float | None = None


@dataclass(frozen=True)
class Line:
    """Tous les achats d'un même titre, à leur valeur du jour, dans la devise choisie.

    Attributes:
        isin: Code du titre.
        name: Son nom.
        kind: Sa nature.
        purchases: Les achats, du premier entré au dernier.
        quantity: Nombre de titres.
        exposure: De quoi dépend sa valeur.
        value: Sa valeur, `None` si Iris n'a pas de cours récent.
        price_day: Jour de ce cours.
        weight: Sa part dans tout ce qui a une valeur.
        cost: Ce qui a été payé, aux taux de change des jours d'achat. `None` si l'un manque.
        gain: Gain ou perte.
        week_change: Évolution depuis la fin de la semaine d'avant.
        split_ratio: Division d'actions arrivée après la saisie : le nombre de titres est à
            vérifier. 1 s'il n'y en a pas eu.
        broken_on: Jour d'un saut de prix que rien n'explique, s'il est arrivé après l'achat.
    """

    isin: str
    name: str
    kind: SecurityKind
    purchases: tuple[Purchase, ...]
    quantity: float
    exposure: Exposure
    value: float | None = None
    price_day: date | None = None
    weight: float | None = None
    cost: float | None = None
    gain: LineGain | None = None
    week_change: float | None = None
    split_ratio: float = 1.0
    broken_on: date | None = None


@dataclass(frozen=True)
class WorldComparison:
    """Les mêmes sommes placées dans un fonds Monde les mêmes jours.

    Attributes:
        cost: Somme comparée. Un achat sans date, ou d'avant les premiers cours connus, n'y est pas.
        value: Ce que ces achats valent aujourd'hui.
        world_value: Ce que le fonds Monde en aurait fait.
        since: Premier achat comparé.
    """

    cost: float
    value: float
    world_value: float
    since: date


@dataclass(frozen=True)
class ValuePath:
    """Les achats comparés au fonds Monde, semaine après semaine. Le dernier jour est aujourd'hui.

    Attributes:
        days: Un jour par semaine.
        paid: Ce qui avait été payé ce jour-là.
        own: Ce que ces titres valaient.
        world: Ce que vaudrait le même argent dans un fonds Monde.
    """

    days: tuple[date, ...]
    paid: tuple[float, ...]
    own: tuple[float, ...]
    world: tuple[float, ...]


@dataclass(frozen=True)
class Slice:
    """Une part du portefeuille : son code, et ce qu'elle pèse."""

    code: str
    share: float


@dataclass(frozen=True)
class Valuation:
    """Tout ce que vaut le portefeuille, dans une devise.

    Attributes:
        currency: Laquelle.
        until: Dernière séance connue.
        lines: Les titres, le plus gros en premier.
        value: Valeur de ceux qui ont un cours.
        cost: Ce qui a été payé pour les lignes dont le gain est connu dans cette devise.
        gain: Leur gain.
        world: Comparaison avec un fonds Monde.
        currencies: Part de chaque monnaie. Le code vide regroupe ce qui en mélange plusieurs, ou
            ce qu'Iris ne sait pas.
        places: Part de chaque endroit.
        week_change: Évolution depuis la fin de la semaine d'avant, `None` si une part sensible du
            portefeuille n'a pas été échangée cette semaine.
        week_start: Ce jour-là, `None` s'il n'y a qu'une semaine de cours.
    """

    currency: str
    until: date
    lines: tuple[Line, ...]
    value: float
    cost: float
    gain: float
    world: WorldComparison | None
    currencies: tuple[Slice, ...]
    places: tuple[Slice, ...]
    week_change: float | None = None
    week_start: date | None = None
