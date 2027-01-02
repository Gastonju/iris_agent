"""Rejoue le tri des « Idées » à une date passée, avec ce qui était publié ce jour-là, sans plus.

Le tri est celui de l'application, pas une copie. Deux choses manquent au passé, et le compte rendu
le dit : les annonces de résultats, donc les prévisions abaissées, et les échanges en Europe.
"""

from __future__ import annotations

import csv
import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from modules.portfolio.entities.accounting_standard import US_GAAP_QUARTERS
from modules.portfolio.entities.business import FINANCIAL, BusinessType
from modules.portfolio.entities.company_accounts import Figure, FiledAccounts, Filing
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.idea import (
    Announcement,
    Candidate,
    IdeaSearch,
    Listing,
    Market,
    Obstacle,
    SearchSteps,
    TradedPrice,
)
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.calculate_metrics import yearly_growth
from modules.portfolio.use_cases.find_ideas import closes, find_ideas, has_fallen, read_decline
from modules.portfolio.use_cases.find_obstacles import find_obstacles
from modules.portfolio.use_cases.find_splits import SplitEvidence, explain_jumps
from modules.portfolio.use_cases.follow_prices import measure_gain
from modules.portfolio.use_cases.identify_business import identify_business
from modules.portfolio.use_cases.prepare_statements import prepare_history
from scripts.check_ideas.declarations import Declared
from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.new_search import TREND_WINDOW
from scripts.check_ideas.signals import HIGH_WINDOW, measure_declared, measure_signals
from scripts.market_data.american_quarters import read_quarters
from scripts.market_data.american_splits import read_split_evidence

_FORMS = re.compile(r"10-[KQ]T?(/A)?")
# Le nom du fichier de chiffres commence presque toujours par le code en bourse.
_CODE = re.compile(r"([a-z]{1,5})[-_\d]")
_FIRST_YEAR = 2009
_SPLIT_RATIO = "StockholdersEquityNoteStockSplitConversionRatio1"
# Jusqu'en 2018, la plupart des sociétés étiquetaient ainsi leurs ventes. Ce nom n'existe plus, et
# l'application, qui ne lit que des comptes récents, ne le connaît pas.
_OLD_SALES, _SALES = "SalesRevenueNet", "Revenues"
_YEAR = timedelta(days=365)
# Six mois pour la chute, et de quoi trouver un cours voisin.
_PRICE_WINDOW = timedelta(days=200)
_SOON = timedelta(days=7)
_NEXT_ACCOUNTS = timedelta(days=200)
# Au-dessus du plus petit volume accepté : le passé ne dit pas ce qui s'échangeait en Europe.
_ENOUGH_TRADED = 1e9
# Métiers que le tri écarte toujours : ni leurs ventes ni leur dette ne se lisent comme les autres.
_NOT_COMPARED = FINANCIAL | {BusinessType.REAL_ESTATE}


@dataclass
class Filer:
    """Une société qui a déposé des comptes, disparue ou non depuis."""

    cik: int
    sic: str = ""
    names: set[str] = field(default_factory=set)
    codes: set[str] = field(default_factory=set)
    first: date = date.max
    last: date = date.min


@dataclass(frozen=True, slots=True)
class Moment:
    """Une société un jour donné, ce que le tri en disait, et ce que l'action a fait ensuite.

    Attributes:
        cik: Numéro de la société à la SEC.
        name: Son nom.
        day: Jour du tri.
        fell: L'action avait perdu au moins 30 %.
        grew: Les ventes montaient d'au moins un quart.
        obstacles: Ce qui l'a écartée, si elle avait passé ces deux premiers filtres.
        is_idea: Elle a passé tout le tri.
        bought: Premier jour de cours après le tri : l'achat le plus tôt possible.
        sold: Un an plus tard, ou le dernier cours connu si l'action a disparu avant.
        gain: Évolution entre ces deux jours, sans les dividendes.
        vanished: L'action n'a plus eu aucun cours après cette année.
        growth: Hausse des ventes, pour une idée.
        next_growth: La même au trimestre suivant, `None` si elle n'a pas été publiée.
        signals: Signaux connus ce jour-là. `None` pour une banque, un assureur ou une foncière, qui
            ne se comparent pas aux autres.
        sic: Code de son métier à la SEC.
        half_year: Évolution de l'action sur les six derniers mois, `None` si elle n'est pas sûre.
        is_sound: Aucun obstacle du tri, que l'action ait chuté ou non et quelles que soient ses
            ventes. `None` si ses comptes ne sont pas assez clairs pour le dire.
    """

    cik: int
    name: str
    day: date
    fell: bool
    grew: bool
    obstacles: tuple[Obstacle, ...]
    is_idea: bool
    bought: date
    sold: date
    gain: float
    vanished: bool
    growth: float | None = None
    next_growth: float | None = None
    signals: Mapping[Signal, float] | None = None
    sic: str = ""
    half_year: float | None = None
    is_sound: bool | None = None


def read_filers(files: Iterable[Path]) -> dict[int, Filer]:
    """Lit toutes les sociétés qui ont déposé des comptes, trimestre par trimestre.

    Args:
        files: Listes de rapports de la SEC (`sub.txt`), dans l'ordre du temps.
    """
    filers: dict[int, Filer] = {}
    for path in files:
        with path.open(encoding="utf-8", newline="") as text:
            for row in csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE):
                if not _FORMS.fullmatch(row["form"]):
                    continue
                filed = datetime.strptime(row["filed"], "%Y%m%d").date()
                filer = filers.setdefault(int(row["cik"]), Filer(int(row["cik"])))
                filer.sic = row["sic"] or filer.sic
                filer.names.add(row["name"])
                if code := _CODE.match(row["instance"]):
                    filer.codes.add(code[1].upper())
                filer.first, filer.last = min(filer.first, filed), max(filer.last, filed)
    return filers


def as_known(page: Mapping[str, Any], day: date) -> dict[str, Any]:
    """Page d'une société telle qu'elle était ce jour-là : aucun chiffre publié après.

    Args:
        page: Page du grand fichier de la SEC, avec tous les rapports depuis 2009.
        day: Jour où l'on se place.
    """
    until = day.isoformat()
    return {
        "entityName": page["entityName"],
        "facts": {
            norm: {
                tag: {
                    "units": {
                        unit: [row for row in rows if row["filed"] <= until]
                        for unit, rows in content["units"].items()
                    }
                }
                for tag, content in tags.items()
            }
            for norm, tags in page["facts"].items()
        },
    }


def keep_needed(page: Mapping[str, Any]) -> dict[str, Any]:
    """Page sans les chiffres dont le tri n'a pas besoin : dix fois moins à relire.

    Args:
        page: Page du grand fichier de la SEC.
    """
    facts = page.get("facts", {})
    accounts = facts.get("us-gaap", {})
    wanted = US_GAAP_QUARTERS.tags | {_SPLIT_RATIO}
    needed = {tag: accounts[tag] for tag in wanted & accounts.keys()}
    if _OLD_SALES in accounts:
        needed[_SALES] = _with_old_sales(accounts)
    return {
        "entityName": page.get("entityName", ""),
        "facts": {"us-gaap": needed, "dei": facts.get("dei", {})},
    }


def _with_old_sales(accounts: Mapping[str, Any]) -> dict[str, Any]:
    """Ventes sous leur nom actuel, sans toucher aux rapports qui le portaient déjà."""
    units = {
        unit: list(rows) for unit, rows in accounts.get(_SALES, {"units": {}})["units"].items()
    }
    already = {row["accn"] for rows in units.values() for row in rows}
    for unit, rows in accounts[_OLD_SALES]["units"].items():
        units.setdefault(unit, []).extend(row for row in rows if row["accn"] not in already)
    return {"units": units}


def replay(
    filer: Filer,
    page: Mapping[str, Any],
    prices: Mapping[date, float],
    days: Sequence[date],
    is_control: bool,
    declared: Declared | None = None,
    market: Mapping[date, float | None] | None = None,
) -> Iterator[Moment]:
    """Refait le tri d'une société à chacune de ces dates.

    Args:
        filer: La société.
        page: Sa page, réduite par `keep_needed`.
        prices: Ses cours bruts, par jour, dans l'ordre.
        days: Jours du tri.
        is_control: Vrai pour la garder même quand son action n'a pas chuté : ces sociétés, prises
            au hasard, disent ce que rapportait n'importe quelle autre.
        declared: Annonces et achats de dirigeants, si leurs fichiers ont été lus.
        market: Cours du fonds S&P 500 à chaque jour de bourse, `None` s'il manque, pour mesurer la
            réaction aux annonces.

    Yields:
        Un moment par jour où ses comptes et son cours étaient récents et lisibles.
    """
    past = _Past(filer, page, prices, declared, market or {})
    for day in days:
        window = past.window(day)
        if window is None:
            continue
        candidate = past.candidate(day, window)
        decline = read_decline(candidate, day)
        if decline is None or not (is_control or has_fallen(decline)):
            continue
        known = past.with_accounts(candidate, day)
        search = find_ideas([known], day)
        steps = search.steps.get(Market.AMERICAN, SearchSteps())
        if steps.examined and (moment := past.follow(day, search, has_fallen(decline))):
            yield replace(
                moment,
                signals=past.signals(known, day),
                sic=filer.sic,
                half_year=_half_year(known.listings[0], day),
                is_sound=_is_sound(known),
            )


def _half_year(listing: Listing, day: date) -> float | None:
    gain = measure_gain(closes(listing), listing.jumps, day - TREND_WINDOW, day)
    return None if gain is None or gain.is_worst_case else gain.value


def _is_sound(candidate: Candidate) -> bool | None:
    quarters = candidate.history.quarters
    found = find_obstacles(quarters, _business(candidate), candidate.announcements)
    return None if Obstacle.UNCLEAR_ACCOUNTS in found else not found


def _business(candidate: Candidate) -> BusinessType:
    """Métier de la société, reconnu sur ses comptes les plus longs, comme dans le tri."""
    history = candidate.history
    return identify_business((*history.trailing_years, *history.quarters)[0], candidate.sic)


class _Past:
    """Comptes et cours d'une société, rendus à la date demandée."""

    def __init__(
        self,
        filer: Filer,
        page: Mapping[str, Any],
        prices: Mapping[date, float],
        declared: Declared | None,
        market: Mapping[date, float | None],
    ) -> None:
        self._filer, self._page, self._prices = filer, page, prices
        self._declared, self._market = declared, market
        self._days = list(prices)
        self._filed = sorted(
            {
                date.fromisoformat(row["filed"])
                for content in page["facts"]["us-gaap"].values()
                for rows in content["units"].values()
                for row in rows
                if _FORMS.fullmatch(row["form"])
            }
        )
        self._jumps = explain_jumps(prices, read_split_evidence(page, _FIRST_YEAR))
        self._histories: dict[date, StatementHistory] = {}
        self._evidence: dict[date, SplitEvidence] = {}

    def window(self, day: date) -> dict[date, float] | None:
        """Cours des derniers mois, `None` sans cours ou sans comptes récents."""
        last = bisect_right(self._days, day)
        if not last or day - self._days[last - 1] > _SOON or self._report_before(day) is None:
            return None
        return self._prices_until(day, _PRICE_WINDOW)

    def _prices_until(self, day: date, window: timedelta) -> dict[date, float]:
        first, last = (bisect_right(self._days, end) for end in (day - window, day))
        return {known: self._prices[known] for known in self._days[first:last]}

    def candidate(self, day: date, window: Mapping[date, float]) -> Candidate:
        """La société et son action, sans ses comptes : une division pas encore déclarée reste
        inexpliquée, comme ce jour-là."""
        report = self._report_before(day) or day
        if report not in self._evidence:
            self._evidence[report] = read_split_evidence(as_known(self._page, report), _FIRST_YEAR)
        jumps = explain_jumps(window, self._evidence[report])
        listing = Listing(
            "",
            "",
            {known: TradedPrice(price, _ENOUGH_TRADED) for known, price in window.items()},
            tuple(jumps),
        )
        company = str(self._filer.cik)
        name = str(self._page["entityName"])
        return Candidate(company, name, self._filer.sic, StatementHistory((), (), ()), (listing,))

    def with_accounts(self, candidate: Candidate, day: date) -> Candidate:
        """La même, avec les comptes connus ce jour-là."""
        report = self._report_before(day) or day
        if report not in self._histories:
            self._histories[report] = self._history(report)
        history = self._histories[report]
        said = tuple(
            # Le passé ne dit pas ce que la société a annoncé : une annonce muette, le jour de ses
            # comptes, ne l'écarte pas et ne l'appuie pas.
            Announcement(quarter.filing.published, "", "")
            for quarter in history.quarters[:1]
        )
        return Candidate(
            candidate.company,
            candidate.name,
            candidate.sic,
            history,
            candidate.listings,
            said,
        )

    def signals(self, candidate: Candidate, day: date) -> dict[Signal, float] | None:
        """Signaux de la société, `None` si son métier ne se compare pas aux autres."""
        if _business(candidate) in _NOT_COMPARED:
            return None
        prices = self._prices_until(day, HIGH_WINDOW)
        jumps = explain_jumps(prices, self._evidence[self._report_before(day) or day])
        found = measure_signals(candidate.history, prices, jumps, day)
        if self._declared is not None:
            found |= measure_declared(self._declared, prices, jumps, self._market, day)
        return found

    def follow(self, day: date, search: IdeaSearch, fell: bool) -> Moment | None:
        """Ce que l'action a fait en un an, `None` si aucun cours ne permettait de l'acheter."""
        first = bisect_right(self._days, day)
        if first == len(self._days) or self._days[first] - day > _SOON:
            return None
        bought = self._days[first]
        # Sans cours ce jour-là, le dernier d'avant : une action qui a fait faillite compte aussi.
        sold = self._days[bisect_right(self._days, bought + _YEAR) - 1]
        followed = {
            known: self._prices[known]
            for known in self._days[first : bisect_right(self._days, sold)]
        }
        gain = measure_gain(followed, self._jumps_between(bought, sold), bought, sold)
        if gain is None:
            return None
        steps = search.steps[Market.AMERICAN]
        idea = search.ideas[0] if search.ideas else None
        return Moment(
            self._filer.cik,
            str(self._page["entityName"]),
            day,
            fell,
            bool(steps.growing),
            tuple(steps.obstacles),
            idea is not None,
            bought,
            gain.day,
            gain.value,
            self._days[-1] < bought + _YEAR - _SOON,
            idea.growth if idea else None,
            self._next_growth(idea.period_end) if idea else None,
        )

    def _report_before(self, day: date) -> date | None:
        index = bisect_right(self._filed, day)
        return self._filed[index - 1] if index else None

    def _history(self, day: date) -> StatementHistory:
        report = read_quarters(self._filer.cik, as_known(self._page, day), (), day)
        if report is None:
            return StatementHistory((), (), ())
        filed = FiledAccounts(report.accounts, Filing(report.published, report.source))
        return prepare_history(None, filed, day)

    def _next_growth(self, period_end: date) -> float | None:
        """Hausse des ventes du trimestre suivant, dès le premier rapport qui en parle."""
        until = period_end + _NEXT_ACCOUNTS
        for day in self._filed[
            bisect_right(self._filed, period_end) : bisect_right(self._filed, until)
        ]:
            quarters = self._history(day).quarters
            later = [quarter for quarter in quarters if quarter.end > period_end]
            if later:
                growth = yearly_growth(Figure.REVENUE, later[-1], quarters)
                return None if growth is None else float(growth)
        return None

    def _jumps_between(self, first: date, last: date) -> list[PriceJump]:
        return [jump for jump in self._jumps if first <= jump.last_old_day < last]
