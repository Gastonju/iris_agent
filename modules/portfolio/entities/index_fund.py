"""ETF qui suivent un grand indice : ce qui les sépare, et le prix de ce qu'ils contiennent."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.security import Income


class Likeness(StrEnum):
    """Ce que disent les cours d'un ETF, comparés à ceux du même indice."""

    # Il a fait comme les autres, à ses frais près.
    ALIKE = "alike"
    # Il annule les mouvements du dollar, et son nom ne le dit pas.
    HEDGED = "hedged"
    # L'écart est trop grand pour venir de frais.
    APART = "apart"
    # Pas assez de cours, ou pas assez d'ETF pour savoir ce qui est normal.
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class IndexFund:
    """Un ETF dont le nom dit clairement quel indice il suit.

    Attributes:
        isin: Son code.
        name: Son nom.
        index: Nom de l'indice.
        hedge: Monnaie vers laquelle il annule les mouvements des autres, d'après son nom. Vide s'il
            ne le fait pas, « ? » si son nom ne dit pas laquelle.
        income: Ce qu'il fait des dividendes.
        places: Nombre de lieux d'Europe où il s'échange.
        likeness: Ce que ses cours montrent.
        gap: Ce qu'il fait de plus que le milieu des autres, par an : -0,002 pour 0,2 % de moins.
            `None` s'il n'est pas mesuré.
        margin: Erreur possible sur cet écart, dans un sens ou dans l'autre.
    """

    isin: str
    name: str
    index: str
    hedge: str
    income: Income
    places: int
    likeness: Likeness = Likeness.UNKNOWN
    gap: float | None = None
    margin: float | None = None


@dataclass(frozen=True)
class IndexPrice:
    """Prix de toutes les sociétés d'un indice, face à leurs bénéfices.

    Attributes:
        earnings_multiple: Années de bénéfices déjà faits que ce prix représente.
        covered: Part du fonds dont Iris connaît le prix et les bénéfices.
    """

    earnings_multiple: float
    covered: float


@dataclass(frozen=True)
class Peers:
    """Un ETF parmi ceux qui font la même promesse : même indice, même monnaie.

    Attributes:
        own: Lui.
        others: Les autres, les plus échangés d'abord.
    """

    own: IndexFund
    others: tuple[IndexFund, ...]


@dataclass(frozen=True)
class IndexFundBook:
    """Tous ces ETF, comparés une fois par nuit pour tout le monde.

    Attributes:
        until: Dernière séance des cours utilisés.
        funds: Chacun par son code.
        prices: Prix de chaque indice assez connu, par code (voir `ContentsBook`).
    """

    until: date
    funds: Mapping[str, IndexFund]
    prices: Mapping[str, IndexPrice]

    @property
    def hidden_hedges(self) -> frozenset[str]:
        """Codes des ETF qui annulent les mouvements du dollar sans le dire."""
        return frozenset(i for i, f in self.funds.items() if f.likeness is Likeness.HEDGED)

    def peers_of(self, isin: str) -> Peers | None:
        """Les ETF qui font la même promesse, `None` s'il n'est pas de cette liste.

        Args:
            isin: Code d'un ETF.
        """
        own = self.funds.get(isin)
        if own is None:
            return None
        others = (
            fund
            for fund in self.funds.values()
            if fund.isin != isin and (fund.index, fund.hedge) == (own.index, own.hedge)
        )
        return Peers(own, tuple(sorted(others, key=lambda fund: (-fund.places, fund.name))))
