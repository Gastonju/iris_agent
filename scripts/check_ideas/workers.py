"""Rejoue une société dans un programme à part : il y en a des milliers, et plusieurs cœurs."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from scripts.check_ideas.declarations import Declared
from scripts.check_ideas.past_prices import PackedPrices, unpack
from scripts.check_ideas.replay import Filer, Moment, keep_needed, replay

_archive: zipfile.ZipFile | None = None
_market: Mapping[date, float | None] = {}


@dataclass(frozen=True)
class Task:
    """Une société à rejouer. `is_control` est vrai si elle a été prise au hasard."""

    filer: Filer
    prices: PackedPrices
    days: Sequence[date]
    is_control: bool
    declared: Declared | None = None


def open_accounts(path: Path, market: Mapping[date, float | None]) -> None:
    """Ouvre le grand fichier de la SEC, une fois par programme.

    Args:
        path: `companyfacts.zip`.
        market: Cours du fonds S&P 500 à chaque jour de bourse, `None` s'il manque.
    """
    global _archive, _market
    _archive, _market = zipfile.ZipFile(path), market


def run(task: Task) -> list[Moment]:
    """Rejoue une société, sans rien trouver si la SEC n'a pas sa page.

    Args:
        task: La société, ses cours et les jours voulus.
    """
    if _archive is None:
        raise RuntimeError("fichier des comptes pas ouvert")
    try:
        page = json.loads(_archive.read(f"CIK{task.filer.cik:010d}.json"))
    except KeyError:
        return []
    prices = unpack(task.prices)
    return list(
        replay(
            task.filer,
            keep_needed(page),
            prices,
            task.days,
            task.is_control,
            declared=task.declared,
            market=_market,
        )
    )
