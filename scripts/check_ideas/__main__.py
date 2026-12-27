"""Rejoue les « Idées » mois par mois depuis 2012, puis compare à un fonds Monde.

Usage :
    python -m scripts.check_ideas DOSSIER [--workers 6]

Le dossier contient ce que la SEC donne gratuitement : `companyfacts.zip`, ses fichiers de prix dans
`ftd/` et ses listes de rapports (`sub.txt` de chaque trimestre) dans `sub/`. Rien n'est téléchargé
ici, et rien n'est publié : le résultat sert à savoir si la recette vaut quelque chose, pas à la
vendre. Ses règles ne sont jamais réglées sur ce résultat.
"""

from __future__ import annotations

import argparse
import json
import logging
import pickle
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from scripts.check_ideas.past_prices import read_past_prices
from scripts.check_ideas.replay import Moment, read_filers
from scripts.check_ideas.verdict import Result, judge
from scripts.check_ideas.workers import Task, open_accounts, run

logger = logging.getLogger("check_ideas")

# Avant, trop de sociétés n'étiquetaient pas encore six trimestres de suite.
_FIRST = date(2012, 6, 30)
_WORLD, _AMERICA = "URTH", "SPY"
# Une société sur six suffit pour savoir ce que rapportait n'importe laquelle.
_CONTROL = 6
_WORKERS = 6


def main() -> None:
    """Lit les fichiers, rejoue le tri et écrit le résultat."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=_WORKERS)
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    folder: Path = options.folder
    filers = read_filers(sorted((folder / "sub").glob("*.txt")))
    prices = read_past_prices(sorted((folder / "ftd").glob("*.zip")), options.workers)
    world, america = prices.of_code(_WORLD), prices.of_code(_AMERICA)
    days = list(_month_ends(_FIRST, max(world) - timedelta(days=372)))
    tasks = [
        Task(filer, found, days, filer.cik % _CONTROL == 0)
        for filer in filers.values()
        if (found := prices.of_company(filer.codes, filer.names, filer.first, filer.last))
    ]
    logger.info("%d sociétés ont des comptes, %d ont aussi des prix", len(filers), len(tasks))
    del prices
    moments: list[Moment] = []
    with ProcessPoolExecutor(
        options.workers, initializer=open_accounts, initargs=(folder / "companyfacts.zip",)
    ) as pool:
        for found_moments in pool.map(run, tasks, chunksize=8):
            moments += found_moments
    (folder / "moments.pkl").write_bytes(pickle.dumps((moments, world, america)))
    control = {moment.cik for moment in moments if moment.cik % _CONTROL == 0}
    groups = {
        "idées": lambda m: m.is_idea,
        "ventes en hausse et action en chute, avant les contrôles": lambda m: m.fell and m.grew,
        "action en chute": lambda m: m.fell,
        "ventes en hausse (au hasard)": lambda m: m.grew and m.cik in control,
        "toutes (au hasard)": lambda m: m.cik in control,
    }
    for name, fund in ((_WORLD, world), (_AMERICA, america)):
        logger.info("\nComparé à %s", name)
        for title, keep in groups.items():
            if result := judge(moments, fund, keep):
                logger.info("%-58s %s", title, _summary(result))
    if ideas := judge(moments, world, groups["idées"]):
        logger.info("\nPar année : %s", json.dumps(ideas.by_year))


def _month_ends(first: date, last: date) -> Iterator[date]:
    day = first
    while day <= last:
        yield day
        day = (day + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _summary(result: Result) -> str:
    return (
        f"{result.count:6d} achats  gain {result.gain:+.1%}  milieu {result.median:+.1%}  "
        f"avance {result.lead:+.1%} ({result.low:+.1%} à {result.high:+.1%})  "
        f"devant {result.ahead:.0%}  moitié perdue {result.halved:.0%}  "
        f"disparues {result.vanished:.0%}"
    )


if __name__ == "__main__":
    main()
