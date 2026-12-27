"""Module Portfolio : idées, tendances, actualité, économie, jeunes sociétés.

Tout est le même pour tout le monde. Rien n'est demandé et rien n'est envoyé : Iris va chercher des
fichiers publics plusieurs fois par jour. La personne choisit la devise des listes, et les parties
du monde et les thèmes qui l'intéressent. Ces choix cachent des idées, sans en changer aucune. Son
portefeuille, si elle en entre un, reste sur son PC et ne change rien aux idées non plus.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from PySide6.QtCore import QObject, QTimer, Signal

from modules.portfolio.adapters.ideas_feed import Edition as IdeasEdition
from modules.portfolio.adapters.ideas_feed import IdeasFeed
from modules.portfolio.adapters.shared_feeds import Edition, SharedFeeds
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import EconomyBook, Zone
from modules.portfolio.entities.idea import Idea, IdeaBook, Region, Theme
from modules.portfolio.entities.news import NewsBook
from modules.portfolio.entities.trend import TrendBook
from modules.portfolio.entities.young_company import YoungBook
from modules.portfolio.holdings import Holdings
from modules.portfolio.price_sheets import PriceSheets
from modules.portfolio.security_catalog import SecurityCatalog
from modules.portfolio.use_cases.find_ideas import choose_ideas
from modules.portfolio.use_cases.track_ideas import TrackRecord, judge
from shared.app_settings import SettingsStore
from shared.module_status import ModuleStatus

_ENABLED_SETTING = "portfolio_enabled"
_THEMES_SETTING = "portfolio_themes"
_REGIONS_SETTING = "portfolio_regions"
_CURRENCY_SETTING = "portfolio_currency"
_SEEN_SETTING = "portfolio_seen_ideas"
# Le fichier change une fois par jour de bourse ; un PC est souvent rallumé entre-temps.
_EVERY_MS = 4 * 60 * 60 * 1000
# Le démarrage d'Iris passe d'abord.
_FIRST_MS = 10_000
# Au démarrage du PC, le Wi-Fi n'est souvent pas encore prêt.
_RETRY_MS = 10 * 60 * 1000
# Les bourses ferment quatre jours de suite au plus. Au-delà, un cours ne dit plus rien.
_OLDEST_PRICES = timedelta(days=10)
_MOST_REMEMBERED = 200
# Zones dont Iris suit les taux : ailleurs, elle ne sait pas ce que rapporte l'argent sans risque.
_ZONES = {Currency.EURO: Zone.EURO_AREA, Currency.DOLLAR: Zone.UNITED_STATES}

Run = Callable[[Callable[[], None]], None]


def _today() -> date:
    """Date du jour à l'heure universelle, celle des fichiers publiés.

    Quand ils sortent, vers 5 h à Paris, il est encore la veille à New York : avec la date locale,
    Iris y refuserait une édition qui semble venir du lendemain.
    """
    return datetime.now(UTC).date()


@dataclass(frozen=True)
class _Received:
    """Dernière édition de chaque fichier, `None` pour ce qui n'est jamais arrivé."""

    ideas: IdeasEdition | None = None
    trends: Edition[Mapping[Currency, TrendBook]] | None = None
    news: Edition[NewsBook] | None = None
    economy: Edition[EconomyBook] | None = None
    young: Edition[YoungBook] | None = None

    def updated(self, fresh: _Received) -> _Received:
        """Garde l'ancienne édition de ce qui a manqué cette fois."""
        return _Received(
            fresh.ideas or self.ideas,
            fresh.trends or self.trends,
            fresh.news or self.news,
            fresh.economy or self.economy,
            fresh.young or self.young,
        )


class Portfolio(QObject):
    """Tout ce que le module montre, pour la fenêtre d'Iris. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Un `_Received`, émis par un autre fil.
    _received = Signal(object)

    def __init__(
        self,
        settings: SettingsStore,
        feed: IdeasFeed | None = None,
        run: Run | None = None,
        today: Callable[[], date] = _today,
        securities: SecurityCatalog | None = None,
        shared_feeds: SharedFeeds | None = None,
        holdings: Holdings | None = None,
        companies: CompanySheets | None = None,
    ) -> None:
        """Prépare le module, éteint (voir `start`).

        Args:
            settings: Réglages de l'utilisateur.
            feed: Où lire les idées.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour, à l'heure universelle.
            securities: Recherche d'une action ou d'un ETF.
            shared_feeds: Où lire les tendances, l'actualité, l'économie et les jeunes sociétés.
            holdings: Portefeuille de la personne.
            companies: Fiche d'une société.
        """
        super().__init__()
        self._settings, self._today = settings, today
        self._feed, self._shared = feed or IdeasFeed(), shared_feeds or SharedFeeds()
        self._run = run or _in_thread
        self._securities = securities or SecurityCatalog()
        self._companies = companies or CompanySheets(today=today)
        self._holdings = holdings or Holdings(run=self._run, today=today)
        self._holdings.use_basis(self._basis)
        self._price_sheets = PriceSheets(self._holdings.prices, self._basis)
        self._known = _Received()
        self._is_on = self._is_asking = self._has_asked = False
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

    def _basis(self) -> tuple[Currency, float | None]:
        """Devise choisie, et ce que l'argent sans risque y a rapporté depuis un an."""
        currency = self.chosen_currency
        zone = _ZONES.get(currency)
        rates = self.economy.rates if self.economy else ()
        short = next((known.short for known in rates if known.zone is zone), None)
        if short is None:
            return currency, None
        start = short.value if short.year_ago is None else short.year_ago
        return currency, (start + short.value) / 2

    @property
    def trends(self) -> TrendBook | None:
        """Tendances mesurées dans la devise choisie, `None` si Iris n'en a encore reçu aucune."""
        known = self._known.trends
        return None if known is None else known.content[self.chosen_currency]

    @property
    def are_trends_outdated(self) -> bool:
        """Vrai si leurs cours sont trop vieux pour dire quoi que ce soit."""
        return self.trends is not None and self._is_too_old(self.trends.prices_until)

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
        """Devise choisie. Sans choix : l'euro, celle des bourses où les cours sont lus."""
        saved = self._settings.get(_CURRENCY_SETTING)
        return next((known for known in Currency if known == saved), Currency.EURO)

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
        self._settings.set(_CURRENCY_SETTING, Currency(currency).value)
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
    def is_outdated(self) -> bool:
        """Vrai si les derniers cours reçus sont trop vieux pour montrer des idées."""
        return self.book is not None and self._is_too_old(self.book.prices_until)

    def _is_too_old(self, last_prices: date) -> bool:
        return self._today() - last_prices > _OLDEST_PRICES

    @property
    def ideas(self) -> tuple[Idea, ...]:
        """Idées à montrer : trois au plus, parmi ce qui est choisi, et jamais le même pari.

        Aucune si les cours sont trop vieux, ou si un an de suivi a montré qu'elles ne valent rien.
        """
        if not self._is_on or self.book is None or self.is_outdated or self.record.failed:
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
        saved = _Received(
            self._feed.saved(today),
            self._shared.trends.saved(today),
            self._shared.news.saved(today),
            self._shared.economy.saved(today),
            self._shared.young.saved(today),
        )
        # Ce qui est déjà en mémoire est au moins aussi récent que la copie.
        self._known = saved.updated(self._known)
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
        found = _Received()
        try:
            found = _Received(
                self._feed.refresh(today),
                self._shared.trends.refresh(today),
                self._shared.news.refresh(today),
                self._shared.economy.refresh(today),
                self._shared.young.refresh(today),
            )
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._received.emit(found)

    def _on_received(self, found: _Received) -> None:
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
