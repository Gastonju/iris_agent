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


class RangeItem(Protocol):
    """Évolution connue à peu près : ce qu'elle est au moins, et au plus."""

    @property
    def low(self) -> float:
        """La plus basse, -0,3 pour une baisse de 30 %."""
        ...

    @property
    def high(self) -> float:
        """La plus haute."""
        ...


class ForecastItem(Protocol):
    """Ventes que la direction prévoit pour le prochain trimestre."""

    @property
    def low(self) -> float:
        """Le bas de sa prévision, dans la devise des ventes."""
        ...

    @property
    def least_growth(self) -> float:
        """Hausse sur un an que donnerait ce bas."""
        ...

    @property
    def most_growth(self) -> float:
        """Hausse sur un an que donnerait le haut."""
        ...


class EventItem(Protocol):
    """Un évènement que la société a déclaré officiellement."""

    @property
    def kind(self) -> str:
        """Sa sorte, parmi `ideas_page.EVENT_TEXTS`, ou `leadership`."""
        ...

    @property
    def day(self) -> date:
        """Jour de la déclaration."""
        ...

    @property
    def source(self) -> str:
        """Sa page officielle."""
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
    def market(self) -> str:
        """Où ses comptes sont lus : `american` ou `world`."""
        ...

    @property
    def country(self) -> str:
        """Son pays, en anglais, vide pour une société suivie à la SEC."""
        ...

    @property
    def theme(self) -> str:
        """Son thème, parmi `ideas_page.THEME_LABELS`."""
        ...

    @property
    def period_end(self) -> date:
        """Dernier jour du trimestre, ou du semestre hors des États-Unis."""
        ...

    @property
    def accounts_day(self) -> date | None:
        """Jour où ses comptes sont sortis, s'il est connu."""
        ...

    @property
    def accounts_source(self) -> str:
        """Adresse de ces comptes, vide si le jour est inconnu."""
        ...

    @property
    def announcement_day(self) -> date | None:
        """Jour de sa dernière annonce, si Iris en connaît une."""
        ...

    @property
    def announcement_source(self) -> str:
        """Adresse de cette annonce, vide si Iris n'en connaît aucune."""
        ...

    @property
    def currency(self) -> str:
        """Devise des ventes."""
        ...

    @property
    def revenue(self) -> float:
        """Ventes de la période."""
        ...

    @property
    def growth(self) -> float:
        """Leur hausse sur un an."""
        ...

    @property
    def growth_before(self) -> float:
        """La même, une période plus tôt."""
        ...

    @property
    def least_growth(self) -> float:
        """Hausse sous laquelle, à la prochaine période, l'idée est fausse."""
        ...

    @property
    def margin(self) -> float:
        """Marge opérationnelle. Hors des États-Unis, gains exceptionnels compris."""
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
        """Ce cours, dans la devise `IdeasControls.currency`."""
        ...

    @property
    def high_day(self) -> date:
        """Jour du plus haut des derniers mois."""
        ...

    @property
    def high(self) -> float:
        """Ce plus haut, dans la même devise."""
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

    @property
    def traded_a_day(self) -> float | None:
        """Argent échangé un jour ordinaire en Europe, dans la devise `IdeasControls.currency`."""
        ...

    @property
    def year_change(self) -> float | None:
        """Variation de l'action sur un an, si elle est sûre."""
        ...

    @property
    def next_accounts_expected(self) -> date | None:
        """Jour vers lequel ses prochains comptes sont attendus, s'il est connu."""
        ...

    @property
    def net_margin(self) -> float | None:
        """Marge nette de la période, si elle est connue."""
        ...

    @property
    def free_cash_flow(self) -> float | None:
        """Argent resté sur douze mois une fois payés les équipements, dans la devise des ventes."""
        ...

    @property
    def cash_yield(self) -> float | None:
        """Ce même argent, en part de ce que vaut la société en bourse."""
        ...

    @property
    def twelve_months_end(self) -> date | None:
        """Dernier jour des douze mois dont viennent cet argent et la croissance supposée."""
        ...

    @property
    def needed_growth(self) -> float | None:
        """Croissance annuelle que son prix suppose, dix ans de suite, comme dans sa fiche."""
        ...

    @property
    def is_from_profit(self) -> bool:
        """Elle part de ses bénéfices, faute d'argent libre connu."""
        ...

    @property
    def unusual_cash(self) -> float | None:
        """Son argent libre, en nombre de fois son habitude, si l'année est inhabituelle."""
        ...

    @property
    def actual_growth(self) -> float | None:
        """Croissance annuelle de ses ventes, sur `actual_years` ans."""
        ...

    @property
    def actual_years(self) -> int | None:
        """Nombre d'années de cette croissance, parmi `ideas_page.PAST_PERIODS`."""
        ...

    @property
    def forecast(self) -> ForecastItem | None:
        """Ventes que sa direction prévoit pour le prochain trimestre, si elle le dit."""
        ...

    @property
    def market_change(self) -> float | None:
        """Ce que l'action du milieu, parmi toutes les sociétés lues, a fait depuis `high_day`."""
        ...

    @property
    def neighbours(self) -> RangeItem | None:
        """La même, parmi les quinze actions qui bougeaient le plus comme la sienne avant."""
        ...

    @property
    def fell_like_neighbours(self) -> bool:
        """La baisse de ses voisines suffit à expliquer la sienne."""
        ...

    @property
    def events(self) -> Sequence[EventItem] | None:
        """Évènements déclarés depuis `high_day`, `None` si ces déclarations n'ont pas été lues."""
        ...

    @property
    def can_be_shown(self) -> bool:
        """Elle a un document officiel daté, et un argument précis contre elle."""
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
    def is_too_early(self) -> bool:
        """Aucun cours n'est encore sorti depuis qu'elle a été trouvée."""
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
    def next_period_end(self) -> date | None:
        """Période qui a donné la réponse, `None` tant qu'elle n'est pas connue."""
        ...

    @property
    def next_growth(self) -> float | None:
        """Hausse des ventes à cette période, si elle se calcule."""
        ...

    @property
    def held(self) -> bool | None:
        """La croissance a tenu. `None` sans réponse."""
        ...


class StepsItem(Protocol):
    """Sociétés restantes après chaque étape du tri d'un marché."""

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
        """Celles dont l'action a beaucoup baissé. Voir `ideas_page.STEP_LABELS`."""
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
    def steps(self) -> Mapping[Any, StepsItem]:
        """Compte des étapes de ce tri, pour chaque marché cherché."""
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
        """Celles dont les comptes suivants sont connus."""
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
        """Idées à montrer, dix au plus, par ordre alphabétique."""
        ...

    @property
    def bets(self) -> float | None:
        """Paris vraiment différents qu'elles font, `None` si Iris l'ignore."""
        ...

    @property
    def record(self) -> RecordItem:
        """Bilan de toutes les idées."""
        ...

    @property
    def stopped_on(self) -> date | None:
        """Jour où Iris a cessé d'en montrer, parce qu'elles ne valaient pas le fonds Monde."""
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

    @property
    def regions(self) -> Sequence[str]:
        """Parties du monde proposées, parmi `ideas_page.REGION_LABELS`."""
        ...

    @property
    def chosen_regions(self) -> frozenset[Any]:
        """Parties du monde choisies. Aucune : toutes."""
        ...

    def choose_region(self, region: str, is_chosen: bool) -> None:
        """Ajoute ou retire une partie du monde."""
        ...

    @property
    def currencies(self) -> Sequence[str]:
        """Devises proposées, parmi `ideas_page.CURRENCY_LABELS`."""
        ...

    @property
    def chosen_currency(self) -> str:
        """Devise choisie."""
        ...

    @property
    def currency(self) -> str:
        """Devise de `book` : l'euro tant qu'il n'y a pas de liste dans la devise choisie."""
        ...

    def choose_currency(self, currency: str) -> None:
        """Passe à la liste et au bilan d'une autre devise."""
        ...

    @property
    def new_ideas(self) -> int:
        """Nombre d'idées pas encore vues."""
        ...

    def mark_seen(self) -> None:
        """Retient que les idées montrées ont été vues."""
        ...
