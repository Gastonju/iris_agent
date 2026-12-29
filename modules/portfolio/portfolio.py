"""Module Portfolio : idées, tendances, actualité, économie, jeunes sociétés.

Tout est le même pour tout le monde. Rien n'est demandé et rien n'est envoyé : Iris va chercher des
fichiers publics plusieurs fois par jour. La personne choisit la devise des listes, et les parties
du monde et les thèmes qui l'intéressent. Ces choix cachent des idées, sans en changer aucune. Son
portefeuille, si elle en entre un, reste sur son PC et ne change rien aux idées non plus.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date
from enum import StrEnum

from PySide6.QtCore import QObject, QTimer, Signal

from modules.portfolio.adapters.published_file import universal_today
from modules.portfolio.adapters.shared_feeds import Received, SharedFeeds
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.entities.contract_study import ContractStudy
from modules.portfolio.entities.currency import Currency, saved_currency
from modules.portfolio.entities.economy import EconomyBook, Level, Zone
from modules.portfolio.entities.idea import Doubt, Idea, IdeaBook, Region, Theme
from modules.portfolio.entities.news import NewsBook
from modules.portfolio.entities.trend import Caveat, Topic, TrendBook
from modules.portfolio.entities.young_company import YoungBook
from modules.portfolio.holdings import Holdings
from modules.portfolio.market_prices import OLDEST_PRICES
from modules.portfolio.plugins import Plugins
from modules.portfolio.price_sheets import PriceSheets
from modules.portfolio.security_catalog import SecurityCatalog
from modules.portfolio.use_cases.find_ideas import choose_ideas
from modules.portfolio.use_cases.imagine_contracts import imagine_contracts
from modules.portfolio.use_cases.track_ideas import TrackRecord, judge
from shared.app_settings import SettingsStore
from shared.module_status import ModuleStatus

_ENABLED_SETTING = "portfolio_enabled"
_THEMES_SETTING = "portfolio_themes"
_REGIONS_SETTING = "portfolio_regions"
CURRENCY_SETTING = "portfolio_currency"
_SEEN_SETTING = "portfolio_seen_ideas"
# Le fichier change une fois par jour de bourse ; un PC est souvent rallumé entre-temps.
_EVERY_MS = 4 * 60 * 60 * 1000
# Le démarrage d'Iris passe d'abord.
_FIRST_MS = 10_000
# Au démarrage du PC, le Wi-Fi n'est souvent pas encore prêt.
_RETRY_MS = 10 * 60 * 1000
_MOST_REMEMBERED = 200
# Zones dont Iris suit les taux : ailleurs, elle ne sait pas ce que rapporte l'argent sans risque.
_ZONES = {Currency.EURO: Zone.EURO_AREA, Currency.DOLLAR: Zone.UNITED_STATES}

Run = Callable[[Callable[[], None]], None]


class Portfolio(QObject):
    """Tout ce que le module montre, pour la fenêtre d'Iris. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Des `Received`, émis par un autre fil : les copies de ce PC, puis ce qui vient d'Internet.
    _opened = Signal(object)
    _received = Signal(object)

    def __init__(
        self,
        settings: SettingsStore,
        feeds: SharedFeeds | None = None,
        run: Run | None = None,
        today: Callable[[], date] = universal_today,
        securities: SecurityCatalog | None = None,
        holdings: Holdings | None = None,
        companies: CompanySheets | None = None,
        plugins: Plugins | None = None,
    ) -> None:
        """Prépare le module, éteint (voir `start`).

        Args:
            settings: Réglages de l'utilisateur.
            feeds: Où lire les sociétés à étudier, les tendances, l'actualité, l'économie et les
                jeunes sociétés.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour, à l'heure universelle.
            securities: Recherche d'une action ou d'un ETF.
            holdings: Portefeuille de la personne.
            companies: Fiche d'une société.
            plugins: Ce que la personne a branché.
        """
        super().__init__()
        self._settings, self._today = settings, today
        self._feeds = feeds or SharedFeeds()
        self._run = run or _in_thread
        self._securities = securities or SecurityCatalog()
        self._companies = companies or CompanySheets(today=today)
        self._plugins = plugins or Plugins()
        self._holdings = holdings or Holdings(run=self._run, today=today)
        self._holdings.use_basis(self._basis)
        self._price_sheets = PriceSheets(self._holdings.prices, self._basis)
        self._companies.use_market(self._holdings.prices, self._basis)
        self._companies.own_reports.use_issuers(self._securities.issuer_of)
        self._known = Received()
        self._is_on = self._is_asking = self._has_asked = False
        self._opened.connect(self._on_opened)
        self._received.connect(self._on_received)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._ask)
        # Première demande, et nouvel essai après un échec.
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self._ask)

    def start(self) -> None:
        """Montre la dernière copie, puis va chercher la suivante, sauf si le module est éteint."""
        if self._settings.get(_ENABLED_SETTING) is not False:
            self._switch_on(_FIRST_MS)

    def stop(self) -> None:
        """Ne va plus rien chercher."""
        self._is_on = False
        self._timer.stop()
        self._soon.stop()

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient."""
        self._settings.set(_ENABLED_SETTING, enabled)
        if enabled:
            self._switch_on(0)
        else:
            self.stop()
        self.changed.emit()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        if not self._is_on:
            return ModuleStatus.PAUSED
        if self._known.ideas is not None:
            return ModuleStatus.RUNNING
        return ModuleStatus.UNAVAILABLE if self._has_asked else ModuleStatus.STARTING

    @property
    def needs_update(self) -> bool:
        """Vrai si les données en ligne sont écrites pour un Iris plus récent que celui-ci."""
        return self._is_on and self._known.needs_update

    @property
    def securities(self) -> SecurityCatalog:
        """Recherche d'une action ou d'un ETF."""
        return self._securities

    @property
    def companies(self) -> CompanySheets:
        """Fiche d'une société."""
        return self._companies

    @property
    def price_sheets(self) -> PriceSheets:
        """Fiche d'un titre d'après ses cours."""
        return self._price_sheets

    @property
    def holdings(self) -> Holdings:
        """Portefeuille de la personne."""
        return self._holdings

    @property
    def plugins(self) -> Plugins:
        """Ce que la personne a branché : Claude, des méthodes, des sources de données."""
        return self._plugins

    def _basis(self) -> tuple[Currency, float | None]:
        """Devise choisie, et ce que l'argent sans risque y a rapporté depuis un an."""
        currency = self.chosen_currency
        short = self._short_rate(_ZONES.get(currency))
        if short is None:
            return currency, None
        start = short.value if short.year_ago is None else short.year_ago
        return currency, (start + short.value) / 2

    def _short_rate(self, zone: Zone | None) -> Level | None:
        """Ce que rapporte l'argent sans risque dans une zone, `None` si Iris ne le sait pas."""
        rates = self.economy.rates if self.economy else ()
        return next((known.short for known in rates if known.zone is zone), None)

    @property
    def trends(self) -> TrendBook | None:
        """Tendances mesurées dans la devise choisie, `None` si Iris n'en a encore reçu aucune."""
        known = self._known.trends
        return None if known is None else known.content[self.chosen_currency]

    @property
    def are_trends_outdated(self) -> bool:
        """Vrai si leurs cours sont trop vieux pour dire quoi que ce soit."""
        return self.trends is not None and self._is_too_old(self.trends.prices_until)

    def contract_study(self, topic: str) -> ContractStudy | None:
        """Cas imaginés pour les produits d'un sujet qui suivent des contrats à terme.

        Args:
            topic: Le sujet.

        Returns:
            `None` si ses produits n'en suivent pas.
        """
        trends = self.trends.trends if self.trends else ()
        trend = next((known for known in trends if known.topic == topic), None)
        if trend is None or Caveat.CONTRACTS not in trend.caveats:
            return None
        # Seul le gaz européen se négocie en euros : les autres contrats sont en dollars.
        is_in_euros = trend.topic is Topic.EUROPEAN_GAS
        rate = self._short_rate(Zone.EURO_AREA if is_in_euros else Zone.UNITED_STATES)
        fee = next((p.fee for p in trend.products if p.isin == trend.measured_with), None)
        return imagine_contracts(None if rate is None else rate.value, fee)

    @property
    def trend_notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs de ces données."""
        return () if self._known.trends is None else self._known.trends.notices

    @property
    def news(self) -> NewsBook | None:
        """Ce dont parle la presse, `None` si Iris n'a encore rien reçu ou si c'est trop vieux."""
        known = self._known.news
        return (
            None if known is None or self._is_too_old(known.content.read_until) else known.content
        )

    @property
    def news_notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs de ces données."""
        return () if self._known.news is None else self._known.news.notices

    @property
    def economy(self) -> EconomyBook | None:
        """Chiffres officiels, chacun avec sa date, `None` si Iris n'en a encore reçu aucun."""
        return None if self._known.economy is None else self._known.economy.content

    @property
    def economy_notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs de ces données."""
        return () if self._known.economy is None else self._known.economy.notices

    @property
    def young(self) -> YoungBook | None:
        """Jeunes sociétés à surveiller, `None` si Iris n'en a encore reçu aucune."""
        return None if self._known.young is None else self._known.young.content

    @property
    def young_notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs de ces données."""
        return () if self._known.young is None else self._known.young.notices

    @property
    def book(self) -> IdeaBook | None:
        """Tout ce qui est publié sur les idées, `None` si Iris n'a encore rien reçu.

        Chaque devise a sa liste et son bilan, les mêmes pour tous ceux qui la choisissent.
        """
        return None if self._known.ideas is None else self._known.ideas.books[self.currency]

    @property
    def currencies(self) -> tuple[Currency, ...]:
        """Devises proposées."""
        return tuple(Currency)

    @property
    def chosen_currency(self) -> Currency:
        """Devise choisie, l'euro sans choix."""
        return saved_currency(self._settings.get(CURRENCY_SETTING))

    @property
    def currency(self) -> Currency:
        """Devise de `book` : l'euro tant qu'il n'y a pas de liste dans la devise choisie."""
        books = {} if self._known.ideas is None else self._known.ideas.books
        return self.chosen_currency if self.chosen_currency in books else Currency.EURO

    def choose_currency(self, currency: str) -> None:
        """Passe à la liste et au bilan d'une autre devise.

        Args:
            currency: L'une de `currencies`.
        """
        self._settings.set(CURRENCY_SETTING, Currency(currency).value)
        self._companies.refresh()
        self.changed.emit()

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs des données."""
        return () if self._known.ideas is None else self._known.ideas.notices

    @property
    def record(self) -> TrackRecord:
        """Bilan de toutes les idées sorties, ratés compris."""
        return judge(self.book.tracked if self.book else (), self._today())

    @property
    def stopped_on(self) -> date | None:
        """Jour où Iris a cessé de montrer des sociétés, le même dans toutes les devises."""
        return None if self._known.ideas is None else self._known.ideas.stopped_on

    @property
    def is_outdated(self) -> bool:
        """Vrai si les derniers cours reçus sont trop vieux pour montrer des idées."""
        return self.book is not None and self._is_too_old(self.book.prices_until)

    def _is_too_old(self, last_prices: date) -> bool:
        return self._today() - last_prices > OLDEST_PRICES

    @property
    def ideas(self) -> tuple[Idea, ...]:
        """Idées à montrer : dix au plus, parmi ce qui est choisi, toutes avec leurs preuves.

        Aucune si les cours sont trop vieux, ou si un an de suivi a montré qu'elles ne valent rien.
        """
        if not self._is_on or self.book is None or self.is_outdated or self.stopped_on:
            return ()
        themes, regions = self.chosen_themes, self.chosen_regions
        return choose_ideas(
            [
                idea
                for idea in self.book.ideas
                if (not themes or idea.theme in themes) and (not regions or idea.region in regions)
            ]
        )

    @property
    def bets(self) -> float | None:
        """Paris vraiment différents que font les idées montrées, `None` si Iris l'ignore.

        Le robot les compte pour sa propre liste. Un choix de la personne peut en montrer une autre,
        comme un argument que cet Iris ne connaît pas encore.
        """
        if self.book is None:
            return None
        found, shown = self.book.ideas, self.ideas
        hidden = [idea for idea in found if idea not in shown]
        unknown = any(a.doubt is Doubt.NEEDS_UPDATE for idea in hidden for a in idea.arguments)
        return None if unknown or shown != choose_ideas(found) else self.book.bets

    @property
    def regions(self) -> tuple[Region, ...]:
        """Parties du monde proposées, dans l'ordre où elles sont affichées."""
        return tuple(Region)

    @property
    def chosen_regions(self) -> frozenset[Region]:
        """Parties du monde qui intéressent la personne. Aucune : toutes."""
        saved = self._settings.get(_REGIONS_SETTING)
        return frozenset(r for r in Region if isinstance(saved, list) and r in saved)

    def choose_region(self, region: str, is_chosen: bool) -> None:
        """Ajoute ou retire une partie du monde.

        Args:
            region: L'une de `regions`.
            is_chosen: Faux pour la retirer.
        """
        self._choose(_REGIONS_SETTING, self.chosen_regions, Region(region), is_chosen)

    @property
    def themes(self) -> tuple[Theme, ...]:
        """Thèmes proposés, dans l'ordre où ils sont affichés."""
        return tuple(Theme)

    @property
    def chosen_themes(self) -> frozenset[Theme]:
        """Thèmes qui intéressent la personne. Aucun : tous."""
        saved = self._settings.get(_THEMES_SETTING)
        return frozenset(t for t in Theme if isinstance(saved, list) and t in saved)

    def choose_theme(self, theme: str, is_chosen: bool) -> None:
        """Ajoute ou retire un thème.

        Args:
            theme: L'un de `themes`.
            is_chosen: Faux pour le retirer.
        """
        self._choose(_THEMES_SETTING, self.chosen_themes, Theme(theme), is_chosen)

    def _choose(
        self, setting: str, chosen: frozenset[StrEnum], choice: StrEnum, is_chosen: bool
    ) -> None:
        kept = chosen | {choice} if is_chosen else chosen - {choice}
        self._settings.set(setting, sorted(kept))
        self.changed.emit()

    @property
    def new_ideas(self) -> int:
        """Nombre d'idées montrées que la personne n'a pas encore vues."""
        seen = self._seen()
        return sum(_key(idea) not in seen for idea in self.ideas)

    def mark_seen(self) -> None:
        """Retient que les idées montrées ont été vues."""
        seen = self._seen()
        fresh = [key for idea in self.ideas if (key := _key(idea)) not in seen]
        if fresh:
            self._settings.set(_SEEN_SETTING, [*seen, *fresh][-_MOST_REMEMBERED:])

    def _seen(self) -> list[str]:
        saved = self._settings.get(_SEEN_SETTING)
        return [key for key in saved if isinstance(key, str)] if isinstance(saved, list) else []

    def _switch_on(self, delay_ms: int) -> None:
        self._is_on = True
        today = self._today()
        # Relire toutes les copies prend une demi-seconde : la fenêtre ne doit pas l'attendre.
        self._run(lambda: self._opened.emit(self._feeds.saved(today)))
        self._holdings.open()
        self._timer.start(_EVERY_MS)
        self._soon.start(delay_ms)

    def _ask(self) -> None:
        """Va chercher les dernières éditions, une demande à la fois."""
        self._holdings.open()
        if self._is_asking:
            return
        self._is_asking = True
        today = self._today()
        self._run(lambda: self._fetch(today))

    def _fetch(self, today: date) -> None:
        found = Received()
        try:
            found = self._feeds.refresh(today)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._received.emit(found)

    def _on_opened(self, saved: Received) -> None:
        # Ce qui est déjà en mémoire est au moins aussi récent que la copie.
        known = saved.updated(self._known)
        if known != self._known:
            self._known = known
            self.changed.emit()

    def _on_received(self, found: Received) -> None:
        self._is_asking, self._has_asked = False, True
        self._known = self._known.updated(found)
        if found.ideas is None and self._is_on:
            self._soon.start(_RETRY_MS)
        self.changed.emit()


def _key(idea: Idea) -> str:
    """Une société revient avec de nouveaux comptes : c'est une nouvelle idée."""
    return f"{idea.company}:{idea.period_end}"


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-idees", daemon=True).start()
