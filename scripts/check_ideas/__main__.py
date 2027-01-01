"""Rejoue les « Idées » mois par mois depuis 2012, puis compare à un fonds Monde.

Usage :
    python -m scripts.check_ideas DOSSIER [--workers 6] [--signals]

Le dossier contient ce que la SEC donne gratuitement : `companyfacts.zip`, ses fichiers de prix dans
`ftd/` et ses listes de rapports (`sub.txt` de chaque trimestre) dans `sub/`. Rien n'est téléchargé
ici, et rien n'est publié : le résultat sert à savoir si la recette vaut quelque chose, pas à la
vendre. Ses règles ne sont jamais réglées sur ce résultat.

Avec `--signals`, toutes les sociétés lisibles sont rejouées, et pas seulement celles en chute : les
signaux et les recettes de `hypotheses.py`, puis les tris de `new_search.py` et `walk_forward.py`,
sont alors comparés à des sociétés prises au hasard. Il faut en plus la liste des dépôts,
`submissions.zip`, et les déclarations des dirigeants, un fichier par trimestre dans `form345/`.
"""

from __future__ import annotations

import argparse
import json
import logging
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from scripts.check_ideas.declarations import Declared, read_announcements, read_purchases
from scripts.check_ideas.hypotheses import HYPOTHESES, RECIPES
from scripts.check_ideas.new_search import CHOICES
from scripts.check_ideas.new_trial import try_new_search, without_best_year
from scripts.check_ideas.past_prices import read_past_prices
from scripts.check_ideas.replay import Moment, read_filers
from scripts.check_ideas.trial import Trial, try_all
from scripts.check_ideas.verdict import Result, judge
from scripts.check_ideas.walk_forward import (
    LEARNED,
    after_all_tries,
    learn,
    luck,
    try_walk_forward,
)
from scripts.check_ideas.workers import Task, open_accounts, run

logger = logging.getLogger("check_ideas")

# Avant, trop de sociétés n'étiquetaient pas encore six trimestres de suite.
_FIRST = date(2012, 6, 30)
_WORLD, _AMERICA = "URTH", "SPY"
# Une société sur six suffit pour savoir ce que rapportait n'importe laquelle.
_CONTROL = 6
_WORKERS = 6


def main() -> None:
    """Lit les fichiers, rejoue le tri et journalise le résultat."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=_WORKERS)
    parser.add_argument("--signals", action="store_true")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    folder: Path = options.folder
    filers = read_filers(sorted((folder / "sub").glob("*.txt")))
    prices = read_past_prices(sorted((folder / "ftd").glob("*.zip")), options.workers)
    world, america = prices.of_code(_WORLD), prices.of_code(_AMERICA)
    days = list(_month_ends(_FIRST, max(world) - timedelta(days=372)))
    tasks = [
        Task(filer, found, days, options.signals or filer.cik % _CONTROL == 0)
        for filer in filers.values()
        if (found := prices.of_company(filer.codes, filer.names, filer.first, filer.last))
    ]
    logger.info("%d sociétés ont des comptes, %d ont aussi des prix", len(filers), len(tasks))
    market = {day: america.get(day) for day in prices.sessions}
    del prices
    if options.signals:
        tasks = _with_declarations(tasks, folder, options.workers)
    moments: list[Moment] = []
    with ProcessPoolExecutor(
        options.workers, initializer=open_accounts, initargs=(folder / "companyfacts.zip", market)
    ) as pool:
        for found_moments in pool.map(run, tasks, chunksize=8):
            moments += found_moments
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
    if options.signals:
        titles = {hypothesis.signal.value: hypothesis.title for hypothesis in HYPOTHESES}
        titles |= {recipe.value: title.split(" :")[0] for recipe, title in RECIPES.items()}
        trials = try_all(moments, america)
        _show_trials(trials, titles, moments)
        logger.info("\nNouveau tri")
        new = try_new_search(moments, america)
        _show_recipes(new, CHOICES, moments)
        logger.info("\nTri qui apprend du passé")
        for year, criteria in learn(moments).items():
            logger.info("%d : %s", year, ", ".join(criteria) or "aucun critère")
        learned = try_walk_forward(moments, america)
        _show_recipes(learned, LEARNED, moments)
        logger.info("\nChance de paraître aussi bon sans aucun effet")
        logger.info("| | Un seul essai | En comptant tous les essais | Cinquième condition |")
        logger.info("|---|---|---|---|")
        for trial in (*trials, *new, *learned):
            if trial.judged:
                alone, draws = luck(trial.judged), trial.judged.chance
                shares = (alone, *(after_all_tries(trial.name, share) for share in (alone, draws)))
                cells = " | ".join(f"{share:.1%}" for share in shares)
                logger.info("| %s | %s |", trial.name, cells)


def _with_declarations(tasks: Iterable[Task], folder: Path, workers: int) -> list[Task]:
    """Ajoute à chaque société ses annonces de résultats et les achats de ses dirigeants."""
    purchases = read_purchases(sorted((folder / "form345").glob("*.zip")), workers)
    # Un million de fichiers dedans : l'ouvrir dans chaque programme prendrait trop de mémoire.
    with zipfile.ZipFile(folder / "submissions.zip") as archive:
        return [
            replace(
                task,
                declared=Declared(
                    read_announcements(archive, task.filer.cik), purchases.get(task.filer.cik, ())
                ),
            )
            for task in tasks
        ]


def _month_ends(first: date, last: date) -> Iterator[date]:
    day = first
    while day <= last:
        yield day
        day = (day + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _show_trials(
    trials: Iterable[Trial], titles: Mapping[str, str], moments: Iterable[Moment]
) -> None:
    """Journalise les tableaux de `docs/ideas-replay.md`, sans oublier ce qui a échoué."""
    found = {trial.name: trial for trial in trials}
    logger.info("\nAvance en points, un an après, sur des sociétés prises au hasard le même mois")
    logger.info(
        "| | | Achats | Avance (marge) | 2012-2018 | 2019-2025 | Devant | S&P 500 | Connu "
        "| Entre sociétés jugées (marge) | 2012-2018 | 2019-2025 |"
    )
    logger.info("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, title in titles.items():
        cells = _cells(found[name]) if name in found else ["pas mesuré"]
        logger.info("| %s |", " | ".join([name, title, *cells]))
    # Une avance qui tient à une seule année se voit ici, pas dans la moyenne.
    years = sorted({year for trial in found.values() for year in trial.whole.by_year})
    logger.info("\n| | %s |", " | ".join(map(str, years)))
    logger.info("|---%s|", "|---" * len(years))
    for name, trial in found.items():
        by_year = trial.whole.by_year
        leads = [_points(by_year[year][0]) if year in by_year else "aucun" for year in years]
        logger.info("| %s | %s |", name, " | ".join(leads))
    # Peu de sociétés comparées, c'est aussi peu de certitude.
    compared = {(moment.day.year, moment.cik) for moment in moments if moment.signals is not None}
    counts = Counter(year for year, _ in compared)
    logger.info("| Sociétés comparées | %s |", " | ".join(str(counts[year]) for year in years))
    kept = [trial.name for trial in found.values() if trial.is_kept]
    logger.info("Gardés : %s", ", ".join(kept) or "aucun")


def _show_recipes(
    trials: Sequence[Trial], titles: Mapping[Any, str], moments: Iterable[Moment]
) -> None:
    """Journalise des recettes, puis ce que chacune aurait rapporté."""
    _show_trials(
        trials, {code.value: title.split(" :")[0] for code, title in titles.items()}, moments
    )
    for trial in trials:
        rest = without_best_year(trial.judged) if trial.judged else None
        logger.info("%s %s", trial.name, _summary(trial.whole))
        logger.info("   sans la meilleure année : %s", "inconnu" if rest is None else _points(rest))


def _cells(trial: Trial) -> list[str]:
    return [
        str(trial.whole.count),
        _with_margin(trial.whole),
        *(f"{_points(part.lead)} ({part.count})" if part else "aucun" for part in trial.periods),
        f"{trial.whole.ahead:.0%}",
        _points(trial.fund.lead) if trial.fund else "inconnu",
        f"{trial.known:.0%}",
        _with_margin(trial.judged) if trial.judged else "inconnu",
        *(_points(part.lead) if part else "aucun" for part in trial.judged_periods),
    ]


def _with_margin(result: Result) -> str:
    return f"{_points(result.lead)} ({_points(result.low)} à {_points(result.high)})"


def _points(share: float) -> str:
    return f"{share * 100:+.1f}"


def _summary(result: Result) -> str:
    return (
        f"{result.count:6d} achats  gain {result.gain:+.1%}  milieu {result.median:+.1%}  "
        f"avance {result.lead:+.1%} ({result.low:+.1%} à {result.high:+.1%})  "
        f"devant {result.ahead:.0%}  moitié perdue {result.halved:.0%}  "
        f"disparues {result.vanished:.0%}"
    )


if __name__ == "__main__":
    main()
