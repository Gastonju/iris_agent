"""La fiche d'une société : ce qu'il faut pour la faire, et tout ce que le moteur en dit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.anomaly import AnomalyCheck
from modules.portfolio.entities.comparison import (
    ComparableCompany,
    PastComparison,
    PeerComparison,
)
from modules.portfolio.entities.insight import Insight, Trend
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.price_story import Expectation
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.sector import SectorProfile
from modules.portfolio.entities.statement import Statement, StatementHistory


@dataclass(frozen=True)
class CompanyRecord:
    """Ce qui est connu d'une société avant tout calcul.

    Attributes:
        company: Son code : numéro de la SEC, ou code ISIN.
        name: Son nom.
        history: Ses comptes déjà publiés le jour du calcul.
        sic: Son code SIC, vide s'il est inconnu.
        quote: Dernier cours d'un de ses titres.
        rate: Taux de change entre ce cours et ses comptes, si les devises diffèrent.
        tickers: Ses codes en bourse aux États-Unis, vide si la SEC n'en donne pas.
    """

    company: str
    name: str
    history: StatementHistory
    sic: str = ""
    quote: Quote | None = None
    rate: ExchangeRate | None = None
    tickers: tuple[str, ...] = ()


@dataclass(frozen=True)
class FinancialProfile:
    """Tout ce que le moteur dit d'une société, à une date donnée.

    Attributes:
        day: Jour du calcul. Rien de ce qui est sorti après n'est utilisé.
        company: Son identité et ce qui permet de la comparer.
        statement: Douze derniers mois, ou dernier exercice : la période mesurée.
        history: Tous ses relevés connus ce jour-là.
        sector: Ce qu'il faut regarder d'abord dans son métier.
        metrics: Tous les indicateurs de la période, y compris ceux qui n'ont pas de valeur. Ceux
            qui n'ont de sens que sur un exercice portent sur le dernier.
        quarter_metrics: Les mêmes sur le dernier trimestre, vide si aucun n'est connu.
        quote: Cours employé, `None` s'il n'y en a pas.
        trends: Indicateurs connus sur trois exercices au moins.
        past: Indicateurs situés dans leur propre passé.
        insights: Constats rédigés.
        anomalies: Vérifications, y compris celles qui n'ont pas pu être faites.
        peers: Position parmi des sociétés semblables, `None` si on n'en a donné aucune.
        expectation: Ce que son prix suppose de la suite.
        share_growth: Évolution du nombre de ses actions en un an, `None` si elle n'est pas sûre.
        next_report: Jour vers lequel ses prochains comptes devraient sortir, `None` si inconnu.
    """

    day: date
    company: ComparableCompany
    statement: Statement
    history: StatementHistory
    sector: SectorProfile
    metrics: tuple[Metric, ...]
    quarter_metrics: tuple[Metric, ...] = ()
    quote: Quote | None = None
    trends: tuple[Trend, ...] = ()
    past: tuple[PastComparison, ...] = ()
    insights: tuple[Insight, ...] = ()
    anomalies: tuple[AnomalyCheck, ...] = ()
    peers: PeerComparison | None = None
    expectation: Expectation | None = None
    share_growth: float | None = None
    next_report: date | None = None


@dataclass(frozen=True)
class EarlierView:
    """Ce que les comptes d'une société disaient un jour passé.

    Attributes:
        statement: Douze mois les plus récents déjà publiés ce jour-là.
        metrics: Leurs indicateurs, sans ceux qui dépendent d'un cours.
    """

    statement: Statement
    metrics: tuple[Metric, ...]
