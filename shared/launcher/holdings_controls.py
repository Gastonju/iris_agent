"""Ce que la fenêtre d'Iris peut lire et changer du portefeuille de la personne."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from shared.launcher.fund_controls import OwnershipItem


class PurchaseItem(Protocol):
    """Un achat."""

    @property
    def key(self) -> str:
        """Son numéro sur ce PC."""
        ...

    @property
    def isin(self) -> str:
        """Code du titre."""
        ...

    @property
    def name(self) -> str:
        """Nom du titre."""
        ...

    @property
    def kind(self) -> str:
        """Nature du titre, parmi `securities_page.KIND_LABELS`."""
        ...

    @property
    def quantity(self) -> float:
        """Nombre de titres."""
        ...

    @property
    def price(self) -> float:
        """Prix payé pour un titre."""
        ...

    @property
    def currency(self) -> str:
        """Devise payée."""
        ...

    @property
    def day(self) -> date | None:
        """Jour de l'achat, `None` s'il est inconnu."""
        ...


class GainItem(Protocol):
    """Ce qu'une ligne a gagné ou perdu."""

    @property
    def amount(self) -> float:
        """Gain."""
        ...

    @property
    def share(self) -> float:
        """Le même, en part de ce qui a été payé."""
        ...

    @property
    def currency(self) -> str:
        """Devise du calcul : celle payée si une date d'achat manque."""
        ...

    @property
    def from_price(self) -> float | None:
        """Part du gain venue du titre lui-même."""
        ...

    @property
    def from_exchange(self) -> float | None:
        """Part venue du mouvement de sa monnaie."""
        ...


class ExposureItem(Protocol):
    """De quoi dépend un titre."""

    @property
    def currency(self) -> str | None:
        """Monnaie, `None` s'il y en a plusieurs ou si Iris ne sait pas."""
        ...

    @property
    def is_hedged(self) -> bool:
        """Le fonds annule les mouvements des autres monnaies."""
        ...


class LineItem(Protocol):
    """Tous les achats d'un même titre."""

    @property
    def isin(self) -> str:
        """Code du titre."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def kind(self) -> str:
        """Sa nature."""
        ...

    @property
    def purchases(self) -> Sequence[PurchaseItem]:
        """Ses achats."""
        ...

    @property
    def quantity(self) -> float:
        """Nombre de titres."""
        ...

    @property
    def exposure(self) -> ExposureItem:
        """De quelle monnaie il dépend."""
        ...

    @property
    def value(self) -> float | None:
        """Sa valeur, `None` sans cours récent."""
        ...

    @property
    def price_day(self) -> date | None:
        """Jour de ce cours."""
        ...

    @property
    def weight(self) -> float | None:
        """Sa part de l'argent."""
        ...

    @property
    def gain(self) -> GainItem | None:
        """Gain ou perte depuis l'achat."""
        ...

    @property
    def week_change(self) -> float | None:
        """Évolution cette semaine."""
        ...

    @property
    def split_ratio(self) -> float:
        """Division d'actions sans doute pas comptée dans la quantité, 1 s'il n'y en a pas."""
        ...

    @property
    def broken_on(self) -> date | None:
        """Jour d'un saut de prix inexpliqué depuis l'achat."""
        ...


class WorldItem(Protocol):
    """Les mêmes sommes placées dans un fonds Monde."""

    @property
    def cost(self) -> float:
        """Somme comparée."""
        ...

    @property
    def value(self) -> float:
        """Ce qu'elle vaut aujourd'hui."""
        ...

    @property
    def world_value(self) -> float:
        """Ce que le fonds Monde en aurait fait."""
        ...

    @property
    def since(self) -> date:
        """Premier achat comparé."""
        ...


class SliceItem(Protocol):
    """Une part du portefeuille."""

    @property
    def code(self) -> str:
        """Une devise ou un endroit. Vide : plusieurs monnaies, ou inconnue."""
        ...

    @property
    def share(self) -> float:
        """Ce qu'elle pèse."""
        ...


class ValuationItem(Protocol):
    """Ce que vaut le portefeuille."""

    @property
    def currency(self) -> str:
        """Devise des montants."""
        ...

    @property
    def until(self) -> date:
        """Dernière séance connue."""
        ...

    @property
    def lines(self) -> Sequence[LineItem]:
        """Les titres, le plus gros en premier."""
        ...

    @property
    def value(self) -> float:
        """Valeur totale."""
        ...

    @property
    def cost(self) -> float:
        """Ce qu'ont coûté les lignes dont le gain est connu dans cette devise."""
        ...

    @property
    def gain(self) -> float:
        """Leur gain."""
        ...

    @property
    def world(self) -> WorldItem | None:
        """Comparaison avec un fonds Monde."""
        ...

    @property
    def currencies(self) -> Sequence[SliceItem]:
        """Part de chaque monnaie."""
        ...

    @property
    def places(self) -> Sequence[SliceItem]:
        """Part de chaque endroit."""

    @property
    def week_change(self) -> float | None:
        """Évolution cette semaine, `None` si trop peu de titres ont été échangés."""

    @property
    def week_start(self) -> date | None:
        """Fin de la semaine d'avant, d'où part cette évolution."""


class PathItem(Protocol):
    """Les achats comparés au fonds Monde, semaine après semaine."""

    @property
    def days(self) -> Sequence[date]:
        """Un jour par semaine, le dernier est aujourd'hui."""

    @property
    def paid(self) -> Sequence[float]:
        """Ce qui avait été payé ce jour-là."""

    @property
    def own(self) -> Sequence[float]:
        """Ce que ces titres valaient."""

    @property
    def world(self) -> Sequence[float]:
        """Ce que vaudrait le même argent dans un fonds Monde."""
        ...


class RiskLineItem(Protocol):
    """Ce qu'une ligne apporte au risque."""

    @property
    def isin(self) -> str:
        """Code du titre."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def share(self) -> float:
        """Sa part dans les mouvements."""
        ...


class FallItem(Protocol):
    """Pire baisse."""

    @property
    def share(self) -> float:
        """Sa taille."""
        ...

    @property
    def start(self) -> date:
        """Semaine du plus haut."""
        ...

    @property
    def end(self) -> date:
        """Semaine du plus bas."""
        ...

    @property
    def recovered_on(self) -> date | None:
        """Semaine où le plus haut a été retrouvé."""
        ...


class RewardItem(Protocol):
    """Rendement comparé au risque (ratio de Sharpe)."""

    @property
    def value(self) -> float:
        """Le ratio."""
        ...

    @property
    def low(self) -> float:
        """Bas de sa fourchette."""
        ...

    @property
    def high(self) -> float:
        """Haut de sa fourchette."""
        ...

    @property
    def world(self) -> float:
        """Celui d'un fonds Monde."""
        ...

    @property
    def is_clear(self) -> bool:
        """L'écart entre les deux est trop grand pour n'être que du hasard."""
        ...


class RiskItem(Protocol):
    """Risque du portefeuille."""

    @property
    def since(self) -> date:
        """Début des mesures."""
        ...

    @property
    def until(self) -> date:
        """Fin des mesures."""
        ...

    @property
    def weeks(self) -> int:
        """Nombre de semaines mesurées."""
        ...

    @property
    def covered(self) -> float:
        """Part de l'argent mesurée."""
        ...

    @property
    def left_out(self) -> Sequence[str]:
        """Lignes non mesurées."""
        ...

    @property
    def lines(self) -> Sequence[RiskLineItem]:
        """La plus risquée en premier."""
        ...

    @property
    def bets(self) -> float:
        """Nombre de paris vraiment différents."""
        ...

    @property
    def volatility(self) -> float:
        """Ampleur habituelle des mouvements sur un an."""
        ...

    @property
    def bad_week(self) -> float:
        """Perte dépassée une semaine sur vingt."""
        ...

    @property
    def awful_week(self) -> float:
        """Perte moyenne de ces semaines-là."""
        ...

    @property
    def bad_weeks(self) -> int:
        """Nombre de semaines d'où viennent ces deux pertes."""
        ...

    @property
    def fall(self) -> FallItem | None:
        """Pire baisse."""
        ...

    @property
    def beta(self) -> float:
        """Mouvement quand un fonds Monde bouge de 1."""
        ...

    @property
    def world_share(self) -> float:
        """Part des mouvements expliquée par ce fonds."""
        ...

    @property
    def reward(self) -> RewardItem | None:
        """Rendement comparé au risque."""
        ...

    @property
    def concentration(self) -> str:
        """Voyant, parmi `holdings_page.LIGHT_COLORS`."""
        ...

    @property
    def diversification(self) -> str:
        """Voyant."""
        ...

    @property
    def movement(self) -> str:
        """Voyant."""
        ...


class ShockItem(Protocol):
    """Mauvaise nouvelle imaginée."""

    @property
    def kind(self) -> str:
        """Laquelle, parmi `holdings_page.SHOCK_TEXTS`."""
        ...

    @property
    def fall(self) -> float:
        """Baisse imaginée."""
        ...

    @property
    def about(self) -> str:
        """Devise ou société qui baisse."""
        ...

    @property
    def loss(self) -> float:
        """Ce qu'elle coûterait."""
        ...


class ReviewItem(Protocol):
    """Un portefeuille vu sous tous ses angles."""

    @property
    def valuation(self) -> ValuationItem:
        """Ce qu'il vaut."""
        ...

    @property
    def risk(self) -> RiskItem | None:
        """Son risque, `None` s'il y a trop peu de recul."""
        ...

    @property
    def shocks(self) -> Sequence[ShockItem]:
        """Ce que coûteraient de mauvaises nouvelles."""
        ...

    @property
    def ownership(self) -> OwnershipItem | None:
        """Ce que la personne possède à travers ses fonds, `None` si aucun n'a pu être ouvert."""

    @property
    def path(self) -> PathItem | None:
        """Sa valeur semaine après semaine, `None` si une courbe ne montrerait rien."""

    @property
    def trails(self) -> Mapping[str, Sequence[float]]:
        """Valeur d'un titre chaque semaine depuis un an, par code ISIN."""
        ...


class FoundLineItem(Protocol):
    """Un achat lu dans un relevé."""

    @property
    def isin(self) -> str:
        """Code du titre."""
        ...

    @property
    def name(self) -> str:
        """Son nom dans le relevé, parfois vide."""
        ...

    @property
    def quantity(self) -> float | None:
        """Nombre de titres."""
        ...

    @property
    def price(self) -> float | None:
        """Prix payé."""
        ...

    @property
    def currency(self) -> str | None:
        """Devise payée."""
        ...

    @property
    def day(self) -> date | None:
        """Jour de l'achat."""
        ...

    @property
    def doubts(self) -> Sequence[str]:
        """Ce qui empêche d'en être sûr, parmi `holdings_import.DOUBT_TEXTS`."""
        ...

    @property
    def is_sure(self) -> bool:
        """Vrai si tout est lu, et sans aucun doute."""
        ...


class StatementItem(Protocol):
    """Un relevé."""

    @property
    def lines(self) -> Sequence[FoundLineItem]:
        """Ce qui est encore détenu."""
        ...

    @property
    def sold(self) -> int:
        """Titres entièrement revendus."""
        ...

    @property
    def unclear(self) -> Sequence[str]:
        """Titres vendus sans que l'achat soit dans le relevé."""
        ...

    @property
    def cancelled(self) -> int:
        """Opérations annulées ou pas encore faites."""
        ...


class NoteItem(Protocol):
    """Pourquoi la personne a un titre."""

    @property
    def isin(self) -> str:
        """Code du titre."""
        ...

    @property
    def why(self) -> str:
        """Sa raison, vide si elle n'a écrit que ce qui la ferait changer d'avis."""
        ...

    @property
    def doubt(self) -> str:
        """Ce qui la ferait changer d'avis, vide si elle ne l'a pas dit."""
        ...

    @property
    def written_on(self) -> date:
        """Jour où elle l'a écrite la première fois."""
        ...

    @property
    def checked_on(self) -> date:
        """Dernier jour où elle l'a relue."""
        ...


class FollowedNoteItem(Protocol):
    """Une raison, et ce que le cours a fait depuis."""

    @property
    def note(self) -> NoteItem:
        """Elle."""
        ...

    @property
    def own(self) -> float | None:
        """Évolution du titre, `None` s'il est trop tôt ou sans cours."""
        ...

    @property
    def world(self) -> float | None:
        """Celle d'un fonds Monde."""
        ...

    @property
    def is_stale(self) -> bool:
        """Vrai s'il est temps de la relire."""
        ...


class NotesControls(Protocol):
    """Toutes ces raisons."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def is_unreadable(self) -> bool:
        """Vrai si leur fichier ne s'ouvre plus."""
        ...

    def open(self) -> None:
        """Essaie de le lire, encore une fois s'il ne s'est pas ouvert."""
        ...

    def find(self, isin: str) -> NoteItem | None:
        """Celle d'un titre."""
        ...

    def write(self, isin: str, why: str, doubt: str) -> bool:
        """En enregistre une, ou l'efface si tout est vide. Faux si le PC a refusé."""
        ...

    def confirm(self, isin: str) -> bool:
        """Retient que la personne l'a relue aujourd'hui."""
        ...


class HoldingsControls(Protocol):
    """Le portefeuille de la personne."""

    def open(self) -> None:
        """Essaie de le lire, encore une fois s'il ne s'est pas ouvert."""
        ...

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def state(self) -> str:
        """Où il en est, parmi `holdings_page.STATE_TEXTS`, ou « empty » ou « ready »."""
        ...

    @property
    def purchases(self) -> Sequence[PurchaseItem]:
        """Tous les achats."""
        ...

    @property
    def currencies(self) -> Sequence[str]:
        """Devises dans lesquelles un achat peut être entré."""
        ...

    @property
    def notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs des données."""
        ...

    @property
    def review(self) -> ReviewItem | None:
        """Le portefeuille chiffré."""
        ...

    @property
    def has_old_prices(self) -> bool:
        """Vrai si ses cours datent trop pour dire ce qu'il vaut aujourd'hui."""
        ...

    @property
    def statement(self) -> StatementItem | None:
        """Relevé lu, à valider."""
        ...

    @property
    def notes(self) -> NotesControls:
        """Pourquoi la personne a chaque titre."""
        ...

    def follow(self, isin: str) -> FollowedNoteItem | None:
        """Ce qu'elle a écrit pour un titre, et ce que son cours a fait depuis."""
        ...

    @property
    def file_problem(self) -> str | None:
        """Pourquoi un fichier ne donne rien, parmi `holdings_import.PROBLEM_TEXTS`."""
        ...

    @property
    def is_reading_file(self) -> bool:
        """Un relevé est en train d'être lu."""
        ...

    def new_purchase(
        self,
        isin: str,
        name: str,
        kind: str,
        quantity: float,
        price: float,
        currency: str,
        day: date | None,
    ) -> Any:
        """Prépare un achat sans l'enregistrer. Lève `ValueError` s'il est impossible."""
        ...

    def simulate(self, purchase: Any) -> ReviewItem | None:
        """Le portefeuille avec un achat de plus. Rien n'est enregistré."""
        ...

    def add(self, purchases: Sequence[Any], replacing: str = "") -> bool:
        """Enregistre des achats. Faux si le PC a refusé."""
        ...

    def remove(self, key: str) -> bool:
        """Retire un achat. Faux si le PC a refusé."""
        ...

    def start_over(self) -> bool:
        """Repart d'un portefeuille vide, sans effacer l'ancien fichier."""
        ...

    def read_file(self, path: Path) -> None:
        """Lit le relevé d'un courtier, sans rien enregistrer."""
        ...

    def forget_file(self) -> None:
        """Oublie le relevé lu."""
        ...
