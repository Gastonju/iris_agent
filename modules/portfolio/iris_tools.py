"""Ce qu'une app reliée peut lire dans Iris : des titres, des fiches, l'origine d'un chiffre.

Elle lit les fichiers publics que ce PC a déjà, et rien d'autre, sauf la répartition du
portefeuille en pourcentages quand la personne l'a accepté à part. L'accord est revérifié à chaque
demande : le retirer dans Iris coupe l'accès tout de suite.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from enum import Enum, auto
from typing import Any, Generic, TypeVar

from modules.portfolio.adapters.company_feed import CompanyFeed, UnreadableCompany
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds, Market
from modules.portfolio.adapters.holdings_file import HoldingsFile, LockedHoldings
from modules.portfolio.adapters.mcp_server import Tool, ToolRefusal
from modules.portfolio.adapters.securities_feed import SecuritiesFeed
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.company_dossier import Dossier, build_dossier
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.insider_trade import InsiderBook
from modules.portfolio.entities.listed_company import CompanyDirectory
from modules.portfolio.entities.risk import Review
from modules.portfolio.holdings import review_in_market
from modules.portfolio.use_cases.search_securities import SecuritySearch
from shared.i18n import tr

_T = TypeVar("_T")

# Textes sources en français, à traduire avec `tr()`.
INSTRUCTIONS = (
    "Iris donne des faits vérifiés sur des sociétés et des ETF : comptes publiés, cours, risque. "
    "Cherche d'abord le titre, puis lis sa fiche. Chaque chiffre cité doit venir d'Iris ou porter "
    "sa propre source. Si un chiffre manque, dis-le, ne l'invente pas. Iris n'est pas un "
    "conseiller financier : ne dis ni d'acheter, ni de vendre."
)
NOT_ALLOWED = (
    "La personne n'a pas autorisé cet accès, ou l'a retiré. Elle peut le donner dans Iris : "
    "Portfolio, puis le bouton « Plug-ins »."
)
_NO_COMPANY = (
    "Iris n'a pas les comptes de ce titre. Utilise « search_securities » pour trouver un titre "
    "dont « comptes » vaut oui."
)
_OFFLINE = "Les données ne sont pas encore sur ce PC, et Iris n'arrive pas à les télécharger."
_UNREADABLE = "Les comptes de cette société ne se lisent pas."
_NO_SHEET = "Aucun exercice complet n'est publié : Iris n'a pas de fiche."


class Permission(Enum):
    """Ce que la personne accepte, ou non, de laisser lire."""

    COMPANIES = auto()
    PORTFOLIO_SHARES = auto()


@dataclass(frozen=True)
class Writers:
    """Ce qui écrit les réponses, avec les mêmes phrases que l'écran.

    Attributes:
        company: Une fiche et ses mentions, en morceaux.
        shares: Un portefeuille, en pourcentages seulement.
    """

    company: Callable[[Mapping[str, Any], Sequence[str]], tuple[str, ...]]
    shares: Callable[[Review], str]


class _Daily(Generic[_T]):
    """Une édition redemandée une fois par jour : l'app garde ce programme ouvert des jours."""

    def __init__(self, fetch: Callable[[date], _T | None]) -> None:
        self._fetch = fetch
        self._day: date | None = None
        self._known: _T | None = None

    def get(self, today: date) -> _T:
        """L'édition du jour, ou la dernière connue.

        Raises:
            ToolRefusal: Il n'y en a jamais eu.
        """
        if self._day != today and (fresh := self._fetch(today)) is not None:
            self._known, self._day = fresh, today
        if self._known is None:
            raise ToolRefusal(tr(_OFFLINE))
        return self._known


@dataclass(frozen=True)
class Sources:
    """Où sont les données.

    Attributes:
        companies: Répertoire et comptes des sociétés.
        securities: Titres échangés en Europe.
        market: Cours et taux de change.
        holdings: Portefeuille de la personne.
    """

    companies: CompanyFeed
    securities: SecuritiesFeed
    market: HoldingsFeeds
    holdings: HoldingsFile


class IrisTools:
    """Les outils offerts. Tous lisent, aucun n'écrit."""

    def __init__(
        self,
        sources: Sources,
        writers: Writers,
        may: Callable[[Permission], bool],
        currency: Callable[[], Currency],
        today: Callable[[], date],
    ) -> None:
        """Ne lit rien encore.

        Args:
            sources: Où sont les données.
            writers: Ce qui écrit les réponses.
            may: Dit si la personne accepte, à chaque demande.
            currency: Devise choisie dans Iris.
            today: Date du jour, à l'heure universelle.
        """
        self._sources, self._writers = sources, writers
        self._may, self._currency, self._today = may, currency, today
        directory, market = sources.companies.directory, sources.market
        insiders = sources.companies.insiders
        self._directory: _Daily[Edition[CompanyDirectory]] = _Daily(
            lambda day: directory.refresh(day) or directory.saved(day)
        )
        self._market: _Daily[Market] = _Daily(lambda day: market.refresh(day) or market.saved(day))
        self._insiders: _Daily[Edition[InsiderBook]] = _Daily(
            lambda day: insiders.refresh(day) or insiders.saved(day)
        )
        self._search: _Daily[SecuritySearch] = _Daily(lambda _: self._read_securities())

    def all(self) -> tuple[Tool, ...]:
        """Les outils, toujours dans le même ordre."""
        isin = tr("Code ISIN du titre, donné par « search_securities ».")
        return (
            Tool(
                "search_securities",
                tr("Chercher une action ou un ETF"),
                tr(
                    "Trouve un titre par son nom ou son code ISIN, et dit si Iris a les comptes de "
                    "la société."
                ),
                {"query": tr("Nom ou code ISIN.")},
                lambda given: self._find(given["query"]),
            ),
            Tool(
                "company_dossier",
                tr("Lire la fiche d'une société"),
                tr(
                    "Comptes publiés, indicateurs comparés au passé et aux semblables, points à "
                    "vérifier, vie en bourse, achats et ventes des dirigeants, limites et sources."
                ),
                {"isin": isin},
                lambda given: "\n\n".join(self._write(self._dossier(given["isin"]))),
            ),
            Tool(
                "figure_proof",
                tr("Voir d'où vient un chiffre"),
                tr(
                    "Pour un indicateur de la fiche : sa formule, les montants publiés qui le "
                    "composent, et le rapport officiel de chacun."
                ),
                {"isin": isin, "figure": tr("Nom de l'indicateur, tel que la fiche l'écrit.")},
                lambda given: self._prove(given["isin"], given["figure"]),
            ),
            Tool(
                "portfolio_shares",
                tr("Lire la répartition du portefeuille"),
                tr(
                    "Part de chaque titre, monnaies, régions et risque du portefeuille de la "
                    "personne, en pourcentages. Demande un accord à part, donné dans Iris."
                ),
                {},
                lambda _: self._shares(),
            ),
        )

    def _find(self, query: str) -> str:
        self._require(Permission.COMPANIES)
        today = self._today()
        found = self._search.get(today).find(query)
        directory = self._directory.get(today).content
        rows = [
            {
                "isin": known.isin,
                tr("nom"): known.name,
                tr("nature"): known.kind.value,
                tr("comptes"): tr("oui") if directory.find(known.isin) else tr("non"),
            }
            for known in found.securities
        ]
        if not rows:
            return tr("Aucun titre trouvé.")
        text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
        guess = tr("Rien ne correspond exactement. Titres dont le nom ressemble :")
        return f"{guess}\n{text}" if found.is_guess else text

    def _dossier(self, isin: str) -> Dossier:
        self._require(Permission.COMPANIES)
        today = self._today()
        known = self._directory.get(today)
        company = known.content.find(isin.strip().upper())
        if company is None:
            raise ToolRefusal(tr(_NO_COMPANY))
        market: Market | None = None
        insiders: Edition[InsiderBook] | None = None
        # Sans les cours, ou sans les achats des dirigeants, la fiche garde tous ses comptes.
        with suppress(ToolRefusal):
            market = self._market.get(today)
        with suppress(ToolRefusal):
            insiders = self._insiders.get(today)
        try:
            dossier = build_dossier(
                self._sources.companies,
                company,
                isin.strip().upper(),
                known,
                today,
                market,
                insiders,
                (self._currency(), None),
            )
        except UnreadableCompany as error:
            raise ToolRefusal(tr(_UNREADABLE)) from error
        if dossier is None:
            raise ToolRefusal(tr(_NO_SHEET))
        return dossier

    def _write(self, dossier: Dossier) -> tuple[str, ...]:
        return self._writers.company(dossier.document, dossier.notices)

    def _prove(self, isin: str, figure: str) -> str:
        dossier = self._dossier(isin)
        metrics = {
            tr(metric["name"]): metric
            for part in dossier.document.values()
            if isinstance(part, Mapping) and "metrics" in part
            for metric in part["metrics"]
        }
        wanted = figure.strip().casefold()
        found = next((row for name, row in metrics.items() if name.casefold() == wanted), None)
        if found is None:
            names = ", ".join(sorted(metrics))
            raise ToolRefusal(
                tr("Indicateur inconnu. Ceux de cette fiche : {names}").format(names=names)
            )
        return "\n".join((json.dumps(found, ensure_ascii=False), *dossier.notices))

    def _shares(self) -> str:
        self._require(Permission.PORTFOLIO_SHARES)
        try:
            purchases = self._sources.holdings.load()
        except LockedHoldings as error:
            raise ToolRefusal(tr("Iris n'arrive pas à ouvrir le portefeuille.")) from error
        if not purchases:
            raise ToolRefusal(tr("La personne n'a rien entré dans son portefeuille."))
        market = self._market.get(self._today())
        text = self._writers.shares(review_in_market(purchases, market, self._currency(), None))
        return "\n".join((text, *market.notices))

    def _read_securities(self) -> SecuritySearch | None:
        found = self._sources.securities.refresh() or self._sources.securities.saved()
        return SecuritySearch(found.securities) if found else None

    def _require(self, permission: Permission) -> None:
        if not self._may(permission):
            raise ToolRefusal(tr(NOT_ALLOWED))
