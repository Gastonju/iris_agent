"""Prix passés de toutes les actions américaines, sociétés disparues comprises.

Source : les « fails to deliver » de la SEC, un prix par titre et par jour où une livraison a
manqué. Une société rachetée ou en faillite y garde ses prix jusqu'au bout, même sortie de la grande
bourse : l'oublier rendrait n'importe quelle recette bien meilleure qu'elle ne l'était.
"""

from __future__ import annotations

import logging
from array import array
from collections.abc import Collection, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby
from pathlib import Path
from typing import TypeAlias

from modules.portfolio.use_cases.find_names import short_name
from scripts.market_data.american_prices import find_closing_days, read_rows

logger = logging.getLogger(__name__)

# Jours, comptés comme `date.toordinal`, et prix : vingt millions de cours tiennent en mémoire.
# Entre guillemets : Python 3.11 ne sait pas encore évaluer `array[int]`.
PackedPrices: TypeAlias = "tuple[array[int], array[float]]"

# Une société dépose parfois ses comptes un peu avant ou un peu après la vie de son titre.
_MARGIN_DAYS = 120
# Quand une société change de numéro, l'ancien traîne quelques semaines dans les livraisons en
# retard. Au-delà, ce sont deux sortes d'actions : leurs prix ne se suivent pas.
_LONGEST_HANDOVER_DAYS = 45
# Ce que la SEC écrit parfois quand elle n'a pas le prix : 0,01 entre deux jours à 77 et 70 dollars.
# Lu comme un cours, il ruinait la société, ou multipliait par mille l'achat de ce jour-là.
_FILLERS = (0.01, 1.0)
_FAR = 10


@dataclass
class PastTitle:
    """Un titre, reconnu par son numéro américain. Ce numéro ne sort jamais de ce programme.

    Les jours sont comptés comme `date.toordinal`. `lives` donne, pour chaque code en bourse porté,
    le premier et le dernier jour où il a été vu.
    """

    lives: dict[str, tuple[int, int]] = field(default_factory=dict)
    names: set[str] = field(default_factory=set)
    days: array[int] = field(default_factory=lambda: array("i"))
    prices: array[float] = field(default_factory=lambda: array("d"))

    def see(self, code: str, first: int, last: int) -> None:
        """Note que ce titre portait ce code entre ces deux jours."""
        before = self.lives.get(code, (first, last))
        self.lives[code] = min(before[0], first), max(before[1], last)


@dataclass(frozen=True)
class PastPrices:
    """Tous les titres vus, et à quels titres mène chaque code en bourse.

    `sessions` donne tous les jours de bourse, dans l'ordre : aucun titre, pas même le plus gros
    fonds, n'a de prix chaque jour.
    """

    titles: Mapping[str, PastTitle]
    by_code: Mapping[str, tuple[str, ...]]
    sessions: tuple[date, ...]

    def of_company(
        self, codes: Iterable[str], names: Collection[str], first: date, last: date
    ) -> PackedPrices | None:
        """Prix d'une société, d'un titre à l'autre quand son numéro a changé.

        Un code en bourse resservi plus tard à une autre société ne compte pas : le titre doit
        avoir vécu en même temps que les comptes, et porter le nom de la société. Quand elle a
        plusieurs sortes d'actions en même temps, seule la plus suivie est gardée : un achat
        commencé sur l'une ne se termine pas sur l'autre.

        Args:
            codes: Codes en bourse que ses rapports ont portés.
            names: Noms qu'elle a portés.
            first: Jour de son premier rapport.
            last: Jour de son dernier rapport.

        Returns:
            Ses prix par jour, `None` si elle n'en a pas. Un jour qui en a deux différents n'en a
            aucun.
        """
        begins = {word for name in names if (word := _first_word(name))}
        found: set[str] = set()
        for code in codes:
            for number in self.by_code.get(code, ()):
                title = self.titles[number]
                seen_first, seen_last = title.lives[code]
                if (
                    seen_first <= last.toordinal() + _MARGIN_DAYS
                    and seen_last >= first.toordinal() - _MARGIN_DAYS
                    and begins & {_first_word(name) for name in title.names}
                ):
                    found.add(number)
        prices: dict[int, set[float]] = {}
        for title in _one_after_the_other([self.titles[number] for number in found]):
            for day, price in zip(title.days, title.prices, strict=True):
                prices.setdefault(day, set()).add(price)
        sure = _without_fillers(
            [(day, seen.pop()) for day, seen in sorted(prices.items()) if len(seen) == 1]
        )
        if not sure:
            return None
        return array("i", (day for day, _ in sure)), array("d", (price for _, price in sure))

    def of_code(self, code: str) -> dict[date, float]:
        """Prix d'un fonds qui n'a jamais changé de code."""
        prices: dict[date, float] = {}
        for number in self.by_code.get(code, ()):
            title = self.titles[number]
            prices |= unpack((title.days, title.prices))
        return dict(sorted(prices.items()))


def _without_fillers(prices: Iterable[tuple[int, float]]) -> list[tuple[int, float]]:
    """Enlève les prix de remplissage : un vrai cours n'est pas dix fois sous tous ses voisins."""
    runs = [(price, list(same)) for price, same in groupby(prices, key=lambda dated: dated[1])]
    kept = []
    for index, (price, same) in enumerate(runs):
        around = [runs[near][0] for near in (index - 1, index + 1) if 0 <= near < len(runs)]
        if price in _FILLERS and around and min(around) >= _FAR * price:
            continue
        kept += same
    return kept


def _one_after_the_other(titles: Iterable[PastTitle]) -> list[PastTitle]:
    """Garde les titres qui se succèdent, le plus suivi d'abord."""
    kept: list[PastTitle] = []
    for title in sorted(titles, key=lambda title: (-len(title.days), min(title.lives))):
        if title.days and all(
            min(title.days[-1], other.days[-1]) - max(title.days[0], other.days[0])
            <= _LONGEST_HANDOVER_DAYS
            for other in kept
        ):
            kept.append(title)
    return kept


def unpack(prices: PackedPrices) -> dict[date, float]:
    """Prix par jour, du plus ancien au plus récent.

    Args:
        prices: Prix rangés par `PastPrices.of_company`.
    """
    return dict(zip(map(date.fromordinal, prices[0]), prices[1], strict=True))


def read_past_prices(files: Sequence[Path], workers: int) -> PastPrices:
    """Lit tous les fichiers de prix, une moitié de mois chacun.

    Args:
        files: Fichiers de la SEC, dans l'ordre du temps.
        workers: Programmes lancés en même temps.
    """
    titles: dict[str, PastTitle] = {}
    settled: set[int] = set()
    with ProcessPoolExecutor(workers) as pool:
        for found in pool.map(_read_file, files):
            for number, seen in found.items():
                title = titles.setdefault(number, PastTitle())
                for code, (first, last) in seen.lives.items():
                    title.see(code, first, last)
                title.names |= seen.names
                title.days.extend(seen.days)
                title.prices.extend(seen.prices)
                settled.update(seen.days)
    # Le fichier donne le prix de la veille du jour écrit.
    closing = {
        settling.toordinal(): closed.toordinal()
        for settling, closed in find_closing_days(
            [date.fromordinal(day) for day in sorted(settled)]
        ).items()
    }
    by_code: dict[str, list[str]] = {}
    for number, title in titles.items():
        # Le tout premier jour n'a pas de veille connue : son prix n'est pas gardé.
        dated = [
            (closing[day], price)
            for day, price in zip(title.days, title.prices, strict=True)
            if day in closing
        ]
        title.days = array("i", (day for day, _ in dated))
        title.prices = array("d", (price for _, price in dated))
        for code in title.lives:
            by_code.setdefault(code, []).append(number)
    logger.info("%d titres, %d jours de bourse", len(titles), len(settled))
    return PastPrices(
        titles,
        {code: tuple(numbers) for code, numbers in by_code.items()},
        tuple(map(date.fromordinal, sorted(settled | set(closing.values())))),
    )


def _read_file(path: Path) -> dict[str, PastTitle]:
    titles: dict[str, PastTitle] = {}
    with path.open("rb") as archive:
        rows = read_rows(archive)
    for row in rows:
        title = titles.setdefault(row.national_code, PastTitle())
        day = row.day.toordinal()
        title.see(row.code, day, day)
        title.names.add(row.description)
        title.days.append(day)
        title.prices.append(row.price)
    return titles


def _first_word(name: str) -> str:
    """Premier mot qui distingue une société, vide s'il n'y en a pas."""
    words = short_name(name)
    return words[0] if words else ""
