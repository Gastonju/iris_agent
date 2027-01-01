"""Fabrique le guide des commerces du Finance Tracker (`modules/finance_tracker/shops.bin`).

Deux sources publiques, lues à distance sans tout télécharger : Overture Places, pour le monde
entier (CDLA Permissive 2.0), et le registre SIRENE, pour la France (Insee, Licence Ouverte 2.0).
Voir `DATA_LICENSES.md`. Seuls les noms de commerces, leur métier et leur ville sont lus : ni
adresse, ni téléphone, ni dirigeant, ni entrepreneur individuel par sa raison sociale. Le guide n'en
garde que des numéros : aucun nom ne s'y lit, mais on peut vérifier si un nom donné y est.

En France, tous les commerces y sont. Ailleurs, seulement les noms que deux lieux au moins portent :
les autres rendraient le fichier bien plus gros pour peu de réponses en plus.

La table des métiers (`shop_kinds.py`) suit la NAF 2008 : la revoir avant de lire un registre SIRENE
postérieur au 5 janvier 2027, qui suit la NAF 2025.

Demande `duckdb` et `scikit-learn`, dont Iris ne se sert pas : les installer dans un environnement
à part, avec `numpy` et `httpx`. Compter deux heures, 2 Go de mémoire et 5 Go de disque.

Usage :
    python scripts/build_shop_guide.py --work C:/dossier/de/travail
    python scripts/measure_shop_guide.py --work C:/dossier/de/travail
"""

from __future__ import annotations

import argparse
import json
import logging
import lzma
import sys
from array import array
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from itertools import islice
from multiprocessing import Pool
from pathlib import Path
from threading import Semaphore
from typing import Any

import duckdb
import httpx
import numpy as np
from scipy.sparse import csr_matrix
from sklearn.linear_model import SGDClassifier

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from modules.finance_tracker.adapters.shop_guide import GUIDE_FILE, HEADER_BYTES  # noqa: E402
from modules.finance_tracker.use_cases.category_rules import recognise  # noqa: E402
from modules.finance_tracker.use_cases.guess_shops import name_key, name_pieces  # noqa: E402
from modules.finance_tracker.use_cases.name_merchant import read_label  # noqa: E402
from scripts.shop_kinds import (  # noqa: E402
    CATEGORIES,
    NOT_A_SHOP,
    SHOP_FAMILIES,
    SHOP_KINDS,
    of_naf,
    of_overture,
)

logger = logging.getLogger("build_shop_guide")

_OVERTURE = "2026-12-16.0"
_SHOPS_URL = "https://www.data.gouv.fr/api/1/datasets/r/a29c1297-1f92-4e2a-8f6b-8c902ce96c5f"
_COMPANIES_URL = "https://www.data.gouv.fr/api/1/datasets/r/350182c9-148a-46e0-8389-76c2ec1374a3"
_PLACES_URL = f"s3://overturemaps-us-west-2/release/{_OVERTURE}/theme=places/type=place/*"
# Les bornes, en degrés, sont celles de la France métropolitaine : elles évitent de lire le reste.
_FRANCE_QUERY = """
    select names.primary as name, taxonomy.primary as kind, basic_category as family,
        confidence as weight, addresses[1].locality as town, 1 as places
    from read_parquet($file)
    where bbox.xmin between -5.3 and 9.7 and bbox.ymin between 41.2 and 51.2
        and addresses[1].country = 'FR'
        and names.primary is not null and taxonomy.primary is not null
"""
# Une banque française écrit en lettres latines : un nom écrit autrement ne serait jamais cherché.
_ABROAD_QUERY = """
    select upper(strip_accents(names.primary)) as name, taxonomy.primary as kind,
        basic_category as family, confidence::float as weight, addresses[1].locality as town
    from read_parquet($file)
    where addresses[1].country != 'FR'
        and (list_contains($kinds, taxonomy.primary) or list_contains($families, basic_category))
        and regexp_matches(strip_accents(names.primary), '^[ -~’–]*[A-Za-z]{2}[ -~’–]*$')
"""
# Avec un nom sur huit de ceux qu'un seul lieu porte : le modèle apprend aussi de ceux-là.
_REPEATED_QUERY = """
    select name, kind, family, avg(weight) as weight, any_value(town) as town, count(*) as places
    from read_parquet($file)
    where hash(name) % 8 = 0
        or name in (select name from read_parquet($file) group by name having count(*) > 1)
    group by name, kind, family
"""
_SHOPS_QUERY = """
    select
        unnest(list_distinct([enseigne1Etablissement, denominationUsuelleEtablissement])) as name,
        activitePrincipaleEtablissement as kind, '' as family, 1.0 as weight, '' as town,
        1 as places
    from read_parquet($file)
    where statutDiffusionEtablissement = 'O' and activitePrincipaleEtablissement is not null
"""
# De 3000 à 6999 : des sociétés. Le nom d'un entrepreneur individuel est celui d'une personne.
_COMPANIES_QUERY = """
    select
        unnest(list_distinct([denominationUniteLegale, denominationUsuelle1UniteLegale])) as name,
        activitePrincipaleUniteLegale as kind, '' as family, 1.0 as weight, '' as town,
        1 as places
    from read_parquet($file)
    where statutDiffusionUniteLegale = 'O' and etatAdministratifUniteLegale = 'A'
        and activitePrincipaleUniteLegale is not null
        and categorieJuridiqueUniteLegale::int between 3000 and 6999
"""
# Un nom par ligne et par genre. Une part à la fois, chacune sur un cœur du processeur.
_NAMES_QUERY = """
    select upper(strip_accents(name)), kind, family, avg(weight), any_value(town), sum(places)
    from read_parquet($file)
    where name is not null and hash(name) % $parts = $part
    group by all
"""


@dataclass(frozen=True)
class _Source:
    """D'où viennent des noms.

    Attributes:
        name: Le nom de son fichier.
        trust: Ce que vaut son avis : une société ne porte pas toujours le nom de son magasin.
        category_of: Donne la catégorie d'un genre et d'une famille.
    """

    name: str
    trust: float
    category_of: Callable[[str, str | None], str]


def _naf(kind: str, _family: str | None) -> str:
    return of_naf(kind)


_FRANCE, _ABROAD = "france", "abroad"
_SHOPS, _COMPANIES = "shops", "companies"
_SOURCES = (
    _Source(_FRANCE, 1.0, of_overture),
    _Source(_SHOPS, 0.8, _naf),
    _Source(_COMPANIES, 0.5, _naf),
    _Source(_ABROAD, 1.0, of_overture),
)

_RANKS = {category: rank for rank, category in enumerate(CATEGORIES)}
_WORKERS = 5
_BATCH = 40_000
_LONGEST_NAME = 60
_PIECES = 1 << 18
_ROUNDS = 2
_ALPHA = 5e-8
# Ce que pèse « je ne sais pas » face aux avis : seul, un avis peu sûr n'emporte pas tout.
_DOUBT = 0.25
# Dix magasins du même nom ne valent pas dix fois un seul.
_REPEATED = 0.8
_MOST_PLACES = 30
# Personne n'achète souvent dans une usine : le modèle apprend d'elles, mais moins.
_WEIGHT_OF_NO_SHOP = 0.35
# Les noms d'ailleurs sont les plus nombreux : à poids égal, le modèle oublierait le français.
_WEIGHT_OF_ABROAD = 0.5
_TOWN_SHOPS = 20
_NUMBERS, _SLICES = 1 << 32, 8

# Part des avis à partir de laquelle une catégorie est dite, pour un nom vu en France, puis pour un
# autre ; et certitude du modèle. Réglées sur quelques villes, et vérifiées sur d'autres
# (`measure_shop_guide.py`). Une catégorie absente n'est jamais dite : trop peu d'exemples pour
# savoir si elle serait juste.
SHARES = {
    "groceries": 0.716,
    "health": 0.303,
    "other": 0.378,
    "outings": 0.542,
    "shopping": 0.536,
    "transport": 0.342,
    "travel": 0.77,
    "education": 0.334,
}
SHARES_ABROAD = {
    "groceries": 0.853,
    "health": 0.604,
    "other": 0.689,
    "outings": 0.561,
    "shopping": 0.8,
    "transport": 0.865,
    "travel": 0.901,
    "education": 0.449,
    "subscriptions": 0.616,
}
FLOORS = {
    "groceries": 0.895,
    "health": 0.964,
    "other": 0.899,
    "outings": 0.979,
    "shopping": 0.944,
    "transport": 0.973,
    "travel": 0.739,
    "education": 0.959,
    "subscriptions": 0.856,
}
# Au-dessus de 1 : jamais.
_NEVER = 2.0


def fetch(work: Path) -> None:
    """Lit les colonnes utiles des fichiers publics, et reprend où la lecture s'était arrêtée."""
    base = _database(work)
    base.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET threads=8")
    base.execute("SET http_timeout=60; SET http_retries=3; SET http_retry_wait_ms=2000")
    base.execute("SET memory_limit='1300MB'; SET preserve_insertion_order=false")

    def keep(name: str, query: str, find: Callable[[], str], **asked: Any) -> None:
        if (target := work / f"{name}.parquet").exists():
            return
        logger.info("Lecture de %s...", name)
        unfinished = target.with_suffix(".part")
        base.sql(query, params={"file": find(), **asked}).write_parquet(str(unfinished))
        unfinished.replace(target)

    keep(_FRANCE, _FRANCE_QUERY, lambda: _PLACES_URL)
    keep(_SHOPS, _SHOPS_QUERY, lambda: _real_address(_SHOPS_URL))
    keep(_COMPANIES, _COMPANIES_QUERY, lambda: _real_address(_COMPANIES_URL))
    # Le monde entier est long à lire : un fichier à la fois.
    files = base.execute("select file from glob($file) order by file", {"file": _PLACES_URL})
    for number, (address,) in enumerate(files.fetchall()):
        kinds = {"kinds": SHOP_KINDS, "families": SHOP_FAMILIES}
        keep(f"world_{number:03}", _ABROAD_QUERY, partial(str, address), **kinds)
    keep(_ABROAD, _REPEATED_QUERY, lambda: str(work / "world_*.parquet"))
    base.close()


def _database(work: Path) -> Any:
    """Une base en mémoire, qui déborde dans le dossier de travail et non dans celui du projet."""
    return duckdb.connect(config={"temp_directory": str(work / "spill")})


def read_names(work: Path) -> None:
    """Écrit chaque nom comme le module lit un libellé, avec sa catégorie et son poids."""
    logger.info("Mise en forme des noms...")
    with Pool(_WORKERS) as pool:
        asked = [(work, source.name, part) for source in _SOURCES for part in range(_WORKERS)]
        pool.starmap(_read_part, asked, chunksize=1)


def _read_part(work: Path, name: str, part: int) -> None:
    source = next(source for source in _SOURCES if source.name == name)
    base = _database(work)
    base.execute("SET enable_progress_bar=false; SET memory_limit='600MB'; SET threads=1")
    base.execute("SET preserve_insertion_order=false")
    asked = {"file": str(work / f"{name}.parquet"), "parts": _WORKERS, "part": part}
    found = base.execute(_NAMES_QUERY, asked)
    with (work / f"names_{name}_{part}.tsv").open("w", encoding="utf-8", newline="\n") as file:
        while rows := found.fetchmany(_BATCH):
            for said, kind, family, weight, town, places in rows:
                category = source.category_of(kind, family)
                # Une société qui n'est pas un commerce n'apprend rien : il y en a des millions.
                if name == _COMPANIES and category == NOT_A_SHOP:
                    continue
                if line := _as_read(said):
                    votes = source.trust * places * _belief(weight)
                    town = " ".join((town or "").split())
                    file.write(f"{line}\t{category}\t{votes:.3f}\t{town}\t{places}\n")


def _belief(confidence: float) -> float:
    """Ce que vaut l'avis d'Overture, selon ce qu'il en dit lui-même."""
    return 1.0 if confidence >= 0.75 else 0.8 if confidence >= 0.5 else 0.5


def _as_read(name: str) -> str:
    """Le nom tel que le module le lira, et « 1 » si ses mots suffisent déjà à le classer."""
    name = " ".join(name.replace("’", "'").split())[:_LONGEST_NAME]
    label = read_label.__wrapped__(f"CARTE 12/12/26 {name} CB*1234")
    is_known = recognise(label, Decimal(-20)) is not None
    return f"{label.merchant}\t{int(is_known)}" if label.merchant else ""


@dataclass(frozen=True, slots=True)
class _Line:
    """Un nom, et ce qu'une source en dit."""

    name: str
    is_known: bool
    rank: int
    votes: float
    town: str
    places: int


def _read_line(row: str) -> _Line:
    name, is_known, category, votes, town, places = row.rstrip("\n").split("\t")
    return _Line(name, is_known == "1", _RANKS[category], float(votes), town, int(places))


def _rows(work: Path) -> Iterator[tuple[str, bool]]:
    """Toutes les lignes, et si elles viennent d'ailleurs que de France.

    Un peu de chaque source à la fois : le modèle apprend mal l'une après l'autre.
    """
    paths = [
        work / f"names_{source.name}_{part}.tsv" for source in _SOURCES for part in range(_WORKERS)
    ]
    files = [
        (path.open(encoding="utf-8"), path.stat().st_size // 500 + 1, _ABROAD in path.name)
        for path in paths
    ]
    while files:
        for each in list(files):
            file, letters, is_abroad = each
            rows = file.readlines(letters)
            if not rows:
                file.close()
                files.remove(each)
            for row in rows:
                yield row, is_abroad


def pieces_matrix(names: list[str]) -> csr_matrix:
    """Les morceaux de chaque nom, comme le guide les lira."""
    places: list[int] = []
    ends, values = [0], []
    for name in names:
        found = sorted({piece % _PIECES for piece in name_pieces(tuple(name.split()))})
        places += found
        ends.append(len(places))
        values += [len(found) ** -0.5] * len(found)
    parts = (np.array(values, np.float32), np.array(places, np.int32), np.array(ends, np.int64))
    return csr_matrix(parts, shape=(len(names), _PIECES))


def _prepare(rows: list[tuple[str, bool]]) -> tuple[csr_matrix, Any, Any]:
    """Ce que le modèle apprend de ces lignes. Le plus long, donc réparti entre les cœurs."""
    order = np.random.default_rng(0).permutation(len(rows))
    lines = [_read_line(rows[place][0]) for place in order]
    ranks = np.array([line.rank for line in lines])
    # Une chaîne de mille magasins n'apprend qu'un nom au modèle.
    votes = [line.votes * min(line.places, _MOST_PLACES) / line.places for line in lines]
    weights = np.array(votes, np.float32) ** 0.5
    weights[ranks == _RANKS[NOT_A_SHOP]] *= _WEIGHT_OF_NO_SHOP
    weights[[rows[place][1] for place in order]] *= _WEIGHT_OF_ABROAD
    return pieces_matrix([line.name for line in lines]), ranks, weights


def train(work: Path) -> None:
    """Apprend à reconnaître un genre de commerce aux morceaux de son nom."""
    model = SGDClassifier(loss="log_loss", alpha=_ALPHA, average=True, random_state=0)
    # Sans cette limite, tout serait lu d'avance et attendrait son tour en mémoire.
    room = Semaphore(2 * _WORKERS)

    def batches() -> Iterator[list[tuple[str, bool]]]:
        rows = _rows(work)
        while batch := list(islice(rows, _BATCH)):
            room.acquire()
            yield batch

    with Pool(_WORKERS) as pool:
        for turn in range(_ROUNDS):
            logger.info("Apprentissage, tour %d...", turn + 1)
            for pieces, ranks, weights in pool.imap(_prepare, batches()):
                model.partial_fit(pieces, ranks, range(len(CATEGORIES)), sample_weight=weights)
                room.release()
    scale = float(np.abs(model.coef_).max() / 127)
    weights = np.round(model.coef_ / scale).astype(np.int8)
    np.savez(work / "model.npz", weights=weights, scale=scale, biases=model.intercept_)


def count_votes(work: Path) -> None:
    """Réunit les avis : pour chaque nom, sa catégorie la plus dite, et la part qu'elle a."""
    logger.info("Annuaire...")
    keys, ranks, votes = array("I"), array("B"), array("f")
    places, french = array("I"), array("B")
    towns: Counter[str] = Counter()
    for row, is_abroad in _rows(work):
        line = _read_line(row)
        towns[line.town] += 1
        if not line.is_known:
            keys.append(name_key(tuple(line.name.split())))
            ranks.append(line.rank)
            votes.append(line.votes)
            places.append(line.places)
            french.append(not is_abroad)
    lines = [
        np.frombuffer(kept, kind)
        for kept, kind in (
            (keys, "u4"),
            (ranks, "u1"),
            (votes, "f4"),
            (places, "u4"),
            (french, "?"),
        )
    ]
    # Une tranche de numéros à la fois : tout d'un coup demanderait trop de mémoire.
    slices = lines[0] // (_NUMBERS // _SLICES)
    counted = [_count(*(line[slices == each] for line in lines)) for each in range(_SLICES)]
    shops, best, shares, is_french = (np.concatenate(parts) for parts in zip(*counted, strict=True))
    named = (town for town, count in towns.items() if town and count >= _TOWN_SHOPS)
    numbers = {name_key(read_label.__wrapped__(town).words) for town in named}
    np.savez(
        work / "votes.npz",
        shops=shops,
        ranks=best,
        shares=shares,
        is_french=is_french,
        towns=np.array(sorted(numbers), np.uint32),
    )


def _count(
    keys: Any, ranks: Any, votes: Any, places: Any, french: Any
) -> tuple[Any, Any, Any, Any]:
    """Ces commerces, la catégorie la plus dite de chacun, la part qu'elle a, et s'il est vu en
    France."""
    shops, rows = np.unique(keys, return_inverse=True)
    table = np.zeros((len(shops), len(CATEGORIES)), np.float32)
    np.add.at(table, (rows, ranks), votes)
    table **= _REPEATED
    is_french = np.bincount(rows, french) > 0
    is_kept = is_french | (np.bincount(rows, places) > 1)
    shares = table.max(axis=1) / (table.sum(axis=1) + _DOUBT)
    best = table.argmax(axis=1).astype(np.uint8)
    return shops[is_kept], best[is_kept], shares[is_kept], is_french[is_kept]


def write(work: Path, target: Path) -> None:
    """Écrit le guide : ce qui est assez sûr, et rien d'autre."""
    votes, model = np.load(work / "votes.npz"), np.load(work / "model.npz")
    not_a_shop = _RANKS[NOT_A_SHOP]
    is_shop = votes["ranks"] != not_a_shop
    shops, ranks = votes["shops"][is_shop], votes["ranks"][is_shop]
    at_home, abroad = (
        np.array([shares.get(category, _NEVER) for category in CATEGORIES])
        for shares in (SHARES, SHARES_ABROAD)
    )
    floors = np.where(votes["is_french"][is_shop], at_home[ranks], abroad[ranks])
    # Un commerce douteux reste dans l'annuaire, sans catégorie : le modèle ne doit pas trancher
    # ce que l'annuaire sait douteux.
    ranks[votes["shares"][is_shop] < floors] = not_a_shop
    header = {
        "categories": ["" if name == NOT_A_SHOP else name for name in CATEGORIES],
        "shops": len(ranks),
        "towns": len(votes["towns"]),
        "pieces": _PIECES,
        "scale": float(model["scale"]),
        "biases": model["biases"].tolist(),
        "floors": [FLOORS.get(category, _NEVER) for category in CATEGORIES],
        "sources": {"overture": _OVERTURE, "sirene": "2027-01-01 (provisoire)"},
    }
    body = b"".join(
        (_gaps(shops), ranks.tobytes(), _gaps(votes["towns"]), model["weights"].tobytes())
    )
    head = json.dumps(header).encode()
    packed = lzma.compress(body, preset=9)
    target.write_bytes(len(head).to_bytes(HEADER_BYTES, "little") + head + packed)
    logger.info("%s : %.1f Mo", target, target.stat().st_size / 1e6)


def _gaps(numbers: Any) -> bytes:
    gaps = np.diff(numbers, prepend=np.uint32(0)).astype("<u4")
    return bytes(gaps.view(np.uint8).reshape(-1, 4).T.tobytes())


def _real_address(url: str) -> str:
    """L'adresse du fichier du moment, derrière l'adresse qui ne change pas."""
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as answer:
        answer.raise_for_status()
        return str(answer.url)


def main() -> None:
    """Fait chaque étape, sauf la lecture de ce qui est déjà dans le dossier de travail."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True, help="Dossier de travail, 5 Go environ")
    parser.add_argument("--only-write", action="store_true", help="Seulement réécrire le guide")
    options = parser.parse_args()
    options.work.mkdir(parents=True, exist_ok=True)
    if not options.only_write:
        fetch(options.work)
        read_names(options.work)
        count_votes(options.work)
        train(options.work)
    write(options.work, GUIDE_FILE)


if __name__ == "__main__":
    main()
