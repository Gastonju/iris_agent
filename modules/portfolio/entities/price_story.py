"""Un prix face aux comptes : ce qu'il suppose de la suite, et pourquoi il a bougé."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.price_sheet import PriceSheet

# Gain voulu chaque année quand Iris ne retient qu'une hypothèse : ni modeste, ni exigeant.
USUAL_GAIN = 0.09


class Method(StrEnum):
    """Façon de lire un prix : elle dépend du métier."""

    # L'argent qui reste une fois payés les équipements.
    CASH = "cash"
    # Sans tableau de trésorerie : tout le bénéfice n'est pas de l'argent libre.
    PROFIT = "profit"
    # Pour une banque ou un assureur, l'argent est la marchandise : seul le capital se compare.
    CAPITAL = "capital"


class NoExpectation(StrEnum):
    """Pourquoi un prix ne se lit pas ainsi."""

    NOT_ENOUGH = "not_enough_figures"
    SPENDS_MORE = "spends_more_than_it_earns"
    PROPERTY = "property_purchases_distort_cash"
    OUT_OF_RANGE = "price_too_far_from_cash"


@dataclass(frozen=True)
class Hypothesis:
    """Ce qu'il faudrait pour gagner tant par an.

    Attributes:
        wanted: Gain voulu chaque année, 0,09 pour 9 %. C'est un choix, pas une prévision.
        needed: Croissance annuelle de l'argent libre, ou du bénéfice, pendant dix ans. Avec
            `Method.CAPITAL`, rentabilité durable du capital.
    """

    wanted: float
    needed: float


@dataclass(frozen=True)
class Expectation:
    """Ce que le prix d'aujourd'hui suppose. Ni une prévision, ni un prix juste.

    Attributes:
        method: Lecture employée.
        cases: Une hypothèse par gain voulu, vide si `reason` dit pourquoi.
        actual: Ce que la société a vraiment fait : croissance annuelle de ses ventes, ou
            rentabilité de son capital.
        actual_years: Nombre d'années de cette croissance.
        unusual: Part des ventes devenue de l'argent libre cette année, comparée à son habitude : 2
            si elle est deux fois plus haute. `None` si l'année est ordinaire, ou inconnue.
        is_cyclical: Ses bénéfices suivent le prix d'une matière première.
        reason: Pourquoi il n'y a pas de résultat.
    """

    method: Method
    cases: tuple[Hypothesis, ...] = ()
    actual: float | None = None
    actual_years: int = 1
    unusual: float | None = None
    is_cyclical: bool = False
    reason: NoExpectation | None = None

    @property
    def needed(self) -> float | None:
        """Croissance annuelle à tenir dix ans pour gagner `USUAL_GAIN` par an, si elle se lit."""
        if self.method is Method.CAPITAL:
            return None
        return next((case.needed for case in self.cases if case.wanted == USUAL_GAIN), None)


class Base(StrEnum):
    """À quoi un prix est comparé."""

    PROFIT = "profit"
    # Une société en perte n'a pas de bénéfice à comparer.
    SALES = "sales"


class Cause(StrEnum):
    """Ce qui explique surtout un mouvement."""

    RESULTS = "results"
    MULTIPLE = "multiple"
    BOTH = "both"
    # Trop petit pour chercher une cause.
    NONE = "none"


@dataclass(frozen=True)
class PriceMove:
    """Un mouvement découpé en morceaux qui se multiplient et le redonnent exactement.

    Attributes:
        since: Vendredi de départ.
        until: Jour du dernier cours.
        change: Mouvement du cours, dans la devise des comptes.
        base: Bénéfices, ou ventes.
        results_change: Leur évolution, d'après les comptes déjà sortis à chaque date.
        multiple_before: Prix payé au départ pour un euro de bénéfice, ou de ventes.
        multiple_now: Prix payé aujourd'hui.
        currency_change: Ce que la devise des comptes a gagné face à celle de la personne.
        cause: Ce qui l'explique surtout.
        is_from_peak: Vrai si le départ est le plus haut de l'année, faux si c'est il y a un an.
    """

    since: date
    until: date
    change: float
    base: Base
    results_change: float
    multiple_before: float
    multiple_now: float
    currency_change: float
    cause: Cause
    is_from_peak: bool

    @property
    def multiple_change(self) -> float:
        """Évolution du prix payé pour un euro de bénéfice, ou de ventes."""
        return self.multiple_now / self.multiple_before - 1

    @property
    def total_change(self) -> float:
        """Mouvement dans la devise de la personne."""
        return (1 + self.change) * (1 + self.currency_change) - 1


@dataclass(frozen=True)
class MultipleRange:
    """Où se place le prix d'aujourd'hui parmi ceux d'un an.

    Attributes:
        base: Bénéfices, ou ventes.
        low: Le plus bas.
        middle: Le milieu.
        high: Le plus haut.
        now: Aujourd'hui.
        weeks: Nombre de semaines comparées.
    """

    base: Base
    low: float
    middle: float
    high: float
    now: float
    weeks: int


@dataclass(frozen=True)
class MarketView:
    """La vie en bourse d'une société.

    Attributes:
        sheet: Ce que disent ses seuls cours, `None` si Iris n'en a pas de récent.
        moves: Pourquoi son cours a bougé, vide si les comptes ne permettent pas de le dire.
        usual_multiple: Son prix d'aujourd'hui parmi ceux d'un an.
        reader_currency: Devise de la personne.
    """

    sheet: PriceSheet | None
    moves: tuple[PriceMove, ...]
    usual_multiple: MultipleRange | None
    reader_currency: str
