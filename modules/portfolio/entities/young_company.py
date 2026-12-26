"""Jeunes sociétés à surveiller : les unes viennent d'entrer en bourse, les autres n'y sont pas.

Les deux ne se mélangent jamais : les premières s'achètent, les secondes non. Rien n'est deviné. Une
société qui n'est pas en bourse ne publie ni ses ventes, ni ce qu'elle vaut.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

# Délai habituel avant que les salariés et les premiers actionnaires puissent vendre. Le vrai est
# écrit dans le prospectus.
_USUAL_LOCK_UP = timedelta(days=180)
_SHORT_CASH_MONTHS = 12
# Au-delà, les entrées en bourse américaines de 1980 à 2024 ont fait nettement moins bien que le
# marché dans les trois ans (Jay Ritter, université de Floride, tableau 18d).
_VERY_EXPENSIVE = 40


class Field(StrEnum):
    """Domaine d'une jeune société, dans l'ordre où ils sont proposés."""

    TECHNOLOGY = "technology"
    HEALTH = "health"
    ENERGY = "energy"
    INDUSTRY = "industry"
    AGRICULTURE = "agriculture"
    CONSUMER = "consumer"
    OTHER = "other"


class RedFlag(StrEnum):
    """Ce qui doit faire hésiter devant une société fraîchement cotée, d'après ses chiffres."""

    NO_SALES = "no_sales"
    FALLING_SALES = "falling_sales"
    LOSES_MONEY = "loses_money"
    SHORT_CASH = "short_cash"
    VERY_EXPENSIVE = "very_expensive"


@dataclass(frozen=True)
class Arrival:
    """Société entrée en bourse aux États-Unis il y a peu, et achetable en Europe.

    Attributes:
        company: Son numéro à la SEC.
        name: Son nom.
        isin: Le titre dont vient le cours.
        field: Son domaine.
        day: Jour de son prospectus, la veille ou le jour de son entrée en bourse.
        page: Page officielle de ce prospectus.
        currency: Devise de ses comptes.
        accounts_end: Dernier jour de ses derniers comptes.
        months: Durée de ces comptes, en mois.
        sales: Ventes sur cette durée, `None` si Iris ne les trouve pas dans ses comptes : ce n'est
            pas zéro.
        growth: Leur évolution sur un an, 0,3 pour +30 %.
        profit: Bénéfice sur cette durée, négatif pour une perte.
        cash_months: Mois que sa trésorerie peut tenir au rythme des douze derniers mois. `None`
            si l'activité ne consomme pas d'argent, ou si on ne le sait pas.
        price: Dernier cours connu, en euros.
        price_day: Son jour.
        price_to_sales: Ce que vaut la société, en années de ventes.
        change: Évolution du cours depuis `change_since`.
        change_since: Semaine du premier cours connu.
        has_sheet: Ses comptes couvrent douze mois : Iris sait en faire une fiche.
    """

    company: str
    name: str
    isin: str
    field: Field
    day: date
    page: str
    currency: str
    accounts_end: date
    months: int
    sales: float | None
    growth: float | None
    profit: float | None
    cash_months: float | None
    price: float
    price_day: date
    price_to_sales: float | None
    change: float | None
    change_since: date | None
    has_sheet: bool

    @property
    def usual_unlock(self) -> date:
        """Jour où les premiers actionnaires peuvent en général commencer à vendre."""
        return self.day + _USUAL_LOCK_UP

    @property
    def red_flags(self) -> tuple[RedFlag, ...]:
        """Ce qui doit faire hésiter, dans l'ordre d'affichage."""
        found = {
            RedFlag.NO_SALES: self.sales == 0,
            # Déjà dit par « aucune vente ».
            RedFlag.FALLING_SALES: self.sales != 0 and self.growth is not None and self.growth < 0,
            RedFlag.LOSES_MONEY: self.profit is not None and self.profit < 0,
            RedFlag.SHORT_CASH: self.cash_months is not None
            and self.cash_months < _SHORT_CASH_MONTHS,
            RedFlag.VERY_EXPENSIVE: self.price_to_sales is not None
            and self.price_to_sales > _VERY_EXPENSIVE,
        }
        return tuple(flag for flag, is_true in found.items() if is_true)


@dataclass(frozen=True)
class PrivateCompany:
    """Société qui n'est pas en bourse, et l'argent qu'elle a reçu d'après un document officiel.

    Attributes:
        name: Son nom.
        country: Son pays, en anglais. Vide s'il n'est pas reconnu.
        field: Son domaine, tel que le document le range.
        founded: Année de sa création, `None` si le document dit seulement « plus de cinq ans », ou
            rien.
        amount: Argent reçu, dans `currency`.
        currency: Sa devise.
        day: Jour du document le plus récent.
        page: Ce document, sur le site officiel.
    """

    name: str
    country: str
    field: Field
    founded: int | None
    amount: float
    currency: str
    day: date
    page: str


@dataclass(frozen=True)
class YoungBook:
    """Toutes ces sociétés. Une liste est vide si sa source n'a jamais répondu.

    Attributes:
        arrivals: Entrées en bourse récentes, la plus récente d'abord.
        raised: Levées de fonds déclarées aux États-Unis depuis un an, la plus grosse d'abord.
        raised_until: Dernier jour couvert par ces déclarations.
        aided: Jeunes sociétés choisies par l'Union européenne, la plus récente d'abord.
        aided_read_on: Jour où leur liste a été lue. Elle ne change qu'une fois par mois.
    """

    arrivals: tuple[Arrival, ...] = ()
    raised: tuple[PrivateCompany, ...] = ()
    raised_until: date | None = None
    aided: tuple[PrivateCompany, ...] = ()
    aided_read_on: date | None = None

    @property
    def is_empty(self) -> bool:
        """Vrai si rien n'est connu."""
        return not (self.arrivals or self.raised or self.aided)
