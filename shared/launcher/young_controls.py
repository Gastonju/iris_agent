"""Ce que l'onglet « Jeunes sociétés » lit du Portfolio, sans connaître le module."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol


class ArrivalItem(Protocol):
    """Société entrée en bourse il y a peu."""

    @property
    def company(self) -> str:
        """Son code, pour ouvrir sa fiche."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def field(self) -> str:
        """Son domaine, parmi `young_page.FIELD_LABELS`."""
        ...

    @property
    def day(self) -> date:
        """Jour de son prospectus."""
        ...

    @property
    def page(self) -> str:
        """Page officielle de ce prospectus."""
        ...

    @property
    def currency(self) -> str:
        """Devise de ses comptes."""
        ...

    @property
    def accounts_end(self) -> date:
        """Dernier jour de ses derniers comptes."""
        ...

    @property
    def months(self) -> int:
        """Durée de ces comptes, en mois."""
        ...

    @property
    def sales(self) -> float | None:
        """Ventes sur cette durée, `None` si elles sont introuvables."""
        ...

    @property
    def growth(self) -> float | None:
        """Leur évolution sur un an."""
        ...

    @property
    def profit(self) -> float | None:
        """Bénéfice sur cette durée, négatif pour une perte."""
        ...

    @property
    def cash_months(self) -> float | None:
        """Mois que sa trésorerie peut tenir."""
        ...

    @property
    def price(self) -> float:
        """Dernier cours, en euros."""
        ...

    @property
    def price_day(self) -> date:
        """Son jour."""
        ...

    @property
    def price_to_sales(self) -> float | None:
        """Ce que vaut la société, en années de ventes."""
        ...

    @property
    def change(self) -> float | None:
        """Évolution du cours depuis `change_since`."""
        ...

    @property
    def change_since(self) -> date | None:
        """Semaine du premier cours connu."""
        ...

    @property
    def has_sheet(self) -> bool:
        """Ses comptes sont assez longs pour en faire une fiche."""
        ...

    @property
    def usual_unlock(self) -> date:
        """Jour où les premiers actionnaires peuvent en général commencer à vendre."""
        ...

    @property
    def red_flags(self) -> Sequence[str]:
        """Ce qui doit faire hésiter, parmi `young_page.FLAG_TEXTS`."""
        ...


class PrivateCompanyItem(Protocol):
    """Société qui n'est pas en bourse, et l'argent qu'elle a reçu."""

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def country(self) -> str:
        """Son pays, en anglais. Vide s'il n'est pas connu."""
        ...

    @property
    def field(self) -> str:
        """Son domaine, parmi `young_page.FIELD_LABELS`."""
        ...

    @property
    def founded(self) -> int | None:
        """Année de sa création, `None` si le document ne la donne pas."""
        ...

    @property
    def amount(self) -> float:
        """Argent reçu."""
        ...

    @property
    def currency(self) -> str:
        """Sa devise."""
        ...

    @property
    def day(self) -> date:
        """Jour du document le plus récent."""
        ...

    @property
    def page(self) -> str:
        """Ce document, sur le site officiel."""
        ...


class YoungBookItem(Protocol):
    """Toutes ces sociétés. Une liste est vide si sa source n'a jamais répondu."""

    @property
    def arrivals(self) -> Sequence[ArrivalItem]:
        """Entrées en bourse récentes, la plus récente d'abord."""
        ...

    @property
    def raised(self) -> Sequence[PrivateCompanyItem]:
        """Levées de fonds déclarées aux États-Unis depuis un an, la plus grosse d'abord."""
        ...

    @property
    def raised_until(self) -> date | None:
        """Dernier jour couvert par ces déclarations."""
        ...

    @property
    def aided(self) -> Sequence[PrivateCompanyItem]:
        """Jeunes sociétés choisies par l'Union européenne, la plus récente d'abord."""
        ...
