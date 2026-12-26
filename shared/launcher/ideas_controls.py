"""Ce que la fenêtre d'Iris peut lire et changer des idées du Portfolio."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Protocol

from shared.launcher.module_screen import ModuleControls


class ArgumentItem(Protocol):
    """Un argument contre une idée."""

    @property
    def doubt(self) -> str:
        """Lequel, parmi `ideas_page.DOUBT_TEXTS`."""
        ...

    @property
    def value(self) -> float | None:
        """Le chiffre qui le porte, s'il y en a un."""
        ...


class IdeaItem(Protocol):
    """Ce que la page montre d'une idée. Les hausses sont des parts : 0,25 pour 25 %."""

    @property
    def company(self) -> str:
        """Numéro de la société."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def ticker(self) -> str:
        """Son code en bourse."""
        ...

    @property
    def sic(self) -> str:
        """Code de son métier."""
        ...

    @property
    def quarter_end(self) -> date:
        """Dernier jour du trimestre."""
        ...

    @property
    def accounts_day(self) -> date:
        """Jour où ses comptes sont sortis."""
        ...

    @property
    def accounts_source(self) -> str:
        """Adresse de ces comptes."""
        ...

    @property
    def announcement_day(self) -> date:
        """Jour de son annonce de résultats."""
        ...

    @property
    def announcement_source(self) -> str:
        """Adresse de cette annonce."""
        ...

    @property
    def currency(self) -> str:
        """Devise des ventes."""
        ...

    @property
    def revenue(self) -> float:
        """Ventes du trimestre."""
        ...

    @property
    def growth(self) -> float:
        """Leur hausse sur un an."""
        ...

    @property
    def growth_before(self) -> float:
        """La même, un trimestre plus tôt."""
        ...

    @property
    def least_growth(self) -> float:
        """Hausse sous laquelle, au prochain trimestre, l'idée est fausse."""
        ...

    @property
    def margin(self) -> float:
        """Marge opérationnelle du trimestre."""
        ...

    @property
    def margin_before(self) -> float:
        """La même, un an plus tôt."""
        ...

    @property
    def backlog_growth(self) -> float | None:
        """Hausse des commandes à livrer, si la société les publie."""
        ...

    @property
    def guidance_raised(self) -> bool:
        """La direction dit relever ses prévisions."""
        ...

    @property
    def price_day(self) -> date:
        """Jour du dernier cours."""
        ...

    @property
    def price(self) -> float:
        """Ce cours, en euros."""
        ...

    @property
    def high_day(self) -> date:
        """Jour du plus haut des derniers mois."""
        ...

    @property
    def high(self) -> float:
        """Ce plus haut, en euros."""
        ...

    @property
    def fall(self) -> float:
        """Écart entre les deux."""
        ...

    @property
    def arguments(self) -> Sequence[ArgumentItem]:
        """Ce qui contredit l'idée, le plus fort en premier."""
        ...

    @property
    def next_accounts_by(self) -> date:
        """Jour où ses prochains comptes doivent être sortis."""
        ...

    @property
    def moves_with(self) -> Sequence[str]:
        """Autres sociétés du tri dont l'action bouge comme la sienne."""
        ...


class TrackedItem(Protocol):
    """Une idée passée, et ce qu'elle est devenue."""

    @property
    def name(self) -> str:
        """Nom de la société."""
        ...

    @property
    def ticker(self) -> str:
        """Son code en bourse."""
        ...

    @property
    def found_on(self) -> date:
        """Jour où l'idée est sortie."""
        ...

    @property
    def growth(self) -> float:
        """Hausse des ventes ce jour-là."""
        ...

    @property
    def gain(self) -> float:
        """Variation de l'action depuis."""
        ...

    @property
    def fund_gain(self) -> float | None:
        """Variation du fonds Monde sur la même durée."""
        ...

    @property
    def measured_on(self) -> date:
        """Jour du dernier cours qui a servi à la mesurer."""
        ...

    @property
    def is_worst_case(self) -> bool:
        """L'action a sauté sans explication : `gain` est le moins favorable des résultats."""
        ...

    @property
    def is_stale(self) -> bool:
        """Plus aucun cours n'est arrivé depuis `measured_on`."""
        ...

    @property
    def next_quarter_end(self) -> date | None:
        """Trimestre qui a donné la réponse, `None` tant qu'elle n'est pas connue."""
        ...

    @property
    def next_growth(self) -> float | None:
        """Hausse des ventes à ce trimestre, si elle se calcule."""
        ...

    @property
    def held(self) -> bool | None:
        """La croissance a tenu. `None` sans réponse."""
        ...


class StepsItem(Protocol):
    """Sociétés restantes après chaque étape du tri."""

    @property
    def examined(self) -> int:
        """Celles que le tri a pu lire."""
        ...

    @property
    def growing(self) -> int:
        """Celles dont les ventes montent fort."""
        ...

    @property
    def fallen(self) -> int:
        """Parmi elles, celles dont l'action a beaucoup baissé."""
        ...

    @property
    def obstacles(self) -> Mapping[Any, int]:
        """Ce qui a écarté les autres, parmi `ideas_page.OBSTACLE_LABELS`."""
        ...


class BookItem(Protocol):
    """Tout ce qui est publié sur les idées."""

    @property
    def searched_on(self) -> date:
        """Jour du dernier tri."""
        ...

    @property
    def prices_until(self) -> date:
        """Dernier jour de cours connu."""
        ...

    @property
    def steps(self) -> StepsItem:
        """Compte des étapes de ce tri."""
        ...

    @property
    def ideas(self) -> Sequence[IdeaItem]:
        """Toutes les idées de ce tri."""
        ...

    @property
    def tracked(self) -> Sequence[TrackedItem]:
        """Toutes les idées depuis le début, de la plus ancienne à la plus récente."""
        ...


class RecordItem(Protocol):
    """Résultat de toutes les idées sorties."""

    @property
    def issued(self) -> int:
        """Idées sorties depuis le début."""
        ...

    @property
    def answered(self) -> int:
        """Celles dont le trimestre suivant est connu."""
        ...

    @property
    def held(self) -> int:
        """Parmi elles, celles dont la croissance a tenu."""
        ...

    @property
    def judged(self) -> int:
        """Celles suivies un an entier."""
        ...

    @property
    def ahead(self) -> int:
        """Parmi elles, celles qui ont fait mieux que le fonds Monde."""
        ...

    @property
    def lead(self) -> float | None:
        """Leur avance moyenne sur ce fonds."""
        ...

    @property
    def uncertain(self) -> int:
        """Celles, parmi les idées suivies un an, dont le résultat est incertain."""
        ...

    @property
    def is_conclusive(self) -> bool:
        """Assez d'idées ont un an pour en tirer quelque chose."""
        ...

    @property
    def failed(self) -> bool:
        """Elles ne valent pas mieux que le fonds Monde."""
        ...


class IdeasControls(ModuleControls, Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer du Portfolio."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def book(self) -> BookItem | None:
        """Ce qui est publié, `None` si rien n'est encore arrivé."""
        ...

    @property
    def ideas(self) -> Sequence[IdeaItem]:
        """Idées à montrer, trois au plus."""
        ...

    @property
    def record(self) -> RecordItem:
        """Bilan de toutes les idées."""
        ...

    @property
    def is_outdated(self) -> bool:
        """Les cours reçus sont trop vieux pour montrer des idées."""
        ...

    @property
    def notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs des données."""
        ...

    @property
    def themes(self) -> Sequence[str]:
        """Thèmes proposés, parmi `ideas_page.THEME_LABELS`."""
        ...

    @property
    def chosen_themes(self) -> frozenset[Any]:
        """Thèmes choisis. Aucun : tous."""
        ...

    def choose_theme(self, theme: str, is_chosen: bool) -> None:
        """Ajoute ou retire un thème."""
        ...

    def theme_of(self, sic: str) -> str:
        """Thème d'une société, d'après le code de son métier."""
        ...

    @property
    def new_ideas(self) -> int:
        """Nombre d'idées pas encore vues."""
        ...

    def mark_seen(self) -> None:
        """Retient que les idées montrées ont été vues."""
        ...
