"""Mesure le guide des commerces sur des noms d'OpenStreetMap, source qu'il n'a pas apprise.

Deux chiffres, toujours ensemble : la part des commerces classés, et la part de réponses justes
parmi eux. Seuls comptent les commerces que les mots de leur nom ne suffisent pas à classer. Les
noms viennent de villes de France et d'ailleurs (OpenStreetMap, ODbL) ; rien n'en est gardé dans
Iris.

`--tune` cherche les seuils de `build_shop_guide.py` sur les villes de réglage ; sans lui, le guide
livré est mesuré sur toutes, et ce sont les autres qui comptent.

Usage :
    python scripts/measure_shop_guide.py --work C:/dossier/de/travail [--tune]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from modules.finance_tracker.adapters.shop_guide import load_shop_guide  # noqa: E402
from modules.finance_tracker.entities.category import Category  # noqa: E402
from modules.finance_tracker.use_cases.category_rules import recognise  # noqa: E402
from modules.finance_tracker.use_cases.guess_shops import name_key  # noqa: E402
from modules.finance_tracker.use_cases.name_merchant import read_label  # noqa: E402
from scripts.shop_kinds import CATEGORIES, NOT_A_SHOP  # noqa: E402


@dataclass(frozen=True)
class _Town:
    """Une ville où prendre des noms.

    Attributes:
        box: Sud, ouest, nord, est, en degrés.
        is_french: En France ou ailleurs.
        is_tuned_on: Les seuils sont réglés sur elle : elle ne prouve donc rien.
    """

    box: str
    is_french: bool = False
    is_tuned_on: bool = False


_TOWNS = {
    "Strasbourg": _Town("48.53,7.68,48.62,7.79", is_french=True, is_tuned_on=True),
    "Lille": _Town("50.59,2.98,50.68,3.13", is_french=True, is_tuned_on=True),
    "Lyon": _Town("45.70,4.77,45.80,4.92", is_french=True),
    "Toulouse": _Town("43.55,1.36,43.66,1.50", is_french=True),
    "Nantes": _Town("47.17,-1.63,47.27,-1.48", is_french=True),
    "Bordeaux": _Town("44.80,-0.65,44.89,-0.52", is_french=True),
    "London": _Town("51.505,-0.150,51.535,-0.070", is_tuned_on=True),
    "Barcelona": _Town("41.375,2.140,41.410,2.190", is_tuned_on=True),
    "Bruxelles": _Town("50.825,4.330,50.865,4.390", is_tuned_on=True),
    "Roma": _Town("41.885,12.460,41.915,12.510", is_tuned_on=True),
    "Warszawa": _Town("52.215,20.985,52.250,21.035", is_tuned_on=True),
    "New York": _Town("40.715,-74.010,40.765,-73.970", is_tuned_on=True),
    "Mexico": _Town("19.400,-99.190,19.445,-99.130", is_tuned_on=True),
    "Bangkok": _Town("13.720,100.490,13.770,100.570", is_tuned_on=True),
    "Berlin": _Town("52.490,13.360,52.540,13.440"),
    "Sevilla": _Town("37.370,-6.010,37.405,-5.965"),
    "Amsterdam": _Town("52.355,4.870,52.385,4.915"),
    "Lisboa": _Town("38.700,-9.160,38.745,-9.125"),
    "Praha": _Town("50.070,14.405,50.100,14.450"),
    "Montreal": _Town("45.490,-73.600,45.540,-73.550"),
    "Marrakech": _Town("31.610,-8.030,31.660,-7.970"),
    "Istanbul": _Town("41.000,28.940,41.060,29.010"),
}
# Un peu plus que les 90 % voulus, car il s'en perd sur d'autres villes que celles du réglage :
# dans l'annuaire, puis avec le modèle, qui en perd moins.
_WANTED = 0.93
_WANTED_OF_MODEL = 0.92
# Ce qui n'est que proposé peut se tromper davantage : la personne le relit avant de l'accepter.
_WANTED_OF_IDEAS = 0.65
# Un seuil tiré de moins de réponses que cela serait un hasard.
_LEAST_ANSWERS = 25
# La plupart des banques coupent les noms vers là.
_BANK_LETTERS = 22
_PLAIN_LETTERS = str.maketrans("łŁıøØđĐ–", "lLioOdD-", "®™")

_KINDS = {
    "groceries": {
        "shop": "supermarket convenience bakery butcher greengrocer deli cheese confectionery "
        "pastry seafood frozen_food alcohol wine beverages farm health_food tea coffee pasta "
        "spices dairy chocolate food grocery",
        "amenity": "marketplace",
    },
    "outings": {
        "amenity": "restaurant fast_food cafe bar pub ice_cream cinema theatre nightclub "
        "biergarten food_court arts_centre events_venue stripclub",
        "tourism": "museum gallery",
        "leisure": "bowling_alley amusement_arcade escape_game trampoline_park",
    },
    "transport": {
        "amenity": "fuel parking car_wash charging_station bicycle_rental vehicle_inspection taxi "
        "car_sharing ferry_terminal bus_station",
        "shop": "car car_repair tyres car_parts motorcycle motorcycle_repair",
    },
    "health": {
        "amenity": "pharmacy doctors dentist clinic hospital",
        "shop": "optician hearing_aids medical_supply",
        "healthcare": "*",
    },
    "shopping": {
        "shop": "clothes shoes electronics furniture doityourself hardware books gift jewelry "
        "sports toys florist perfumery cosmetics department_store mobile_phone computer "
        "stationery bag houseware pet garden_centre variety_store fabric second_hand craft "
        "musical_instrument video_games bed interior_decoration e-cigarette antiques kitchen "
        "games leather watches boutique fashion_accessories sewing outdoor household_linen "
        "lighting appliance baby_goods bathroom_furnishing bicycle chemist art photo music erotic "
        "paint carpet frame hifi collector electrical trade charity general mall pottery religion"
    },
    "other": {
        "shop": "hairdresser beauty tobacco laundry dry_cleaning massage tattoo newsagent copyshop "
        "kiosk funeral_directors tailor locksmith shoe_repair pet_grooming",
        "amenity": "post_office veterinary",
    },
    "travel": {
        "tourism": "hotel hostel guest_house motel apartment chalet camp_site",
        "shop": "travel_agency",
        "amenity": "car_rental",
    },
    "education": {
        "amenity": "school kindergarten college university driving_school language_school "
        "music_school childcare"
    },
    "subscriptions": {"leisure": "fitness_centre"},
}


@dataclass(frozen=True)
class _Shop:
    town: str
    words: tuple[str, ...]
    category: str


def _fetch(work: Path) -> dict[str, list[dict[str, str]]]:
    """Les lieux nommés de chaque ville, gardés dans le dossier de travail."""
    target = work / "openstreetmap.json"
    found: dict[str, list[dict[str, str]]] = {}
    if target.exists():
        found = json.loads(target.read_text(encoding="utf-8"))
    keys = ("shop", "amenity", "tourism", "leisure", "healthcare")
    with httpx.Client(timeout=90, headers={"User-Agent": "shop-name-research/1.0"}) as client:
        for name in [name for name in _TOWNS if name not in found]:
            wanted = "".join(f"nwr[name][{key}]({_TOWNS[name].box});" for key in keys)
            query = f"[out:json][timeout:80];({wanted});out tags;"
            answer = client.post("https://overpass-api.de/api/interpreter", data={"data": query})
            answer.raise_for_status()
            found[name] = [place["tags"] for place in answer.json()["elements"]]
            target.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
            time.sleep(10)
    return found


def _name(tags: dict[str, str]) -> str:
    """Le nom comme une banque française l'écrit : en capitales, sans accent, et coupé."""
    # « ł » et « ı » ne sont pas des lettres accentuées : la norme ne les décompose pas.
    said = tags["name"].replace("’", "'").translate(_PLAIN_LETTERS)
    letters = unicodedata.normalize("NFKD", said)
    name = "".join(letter for letter in letters if not unicodedata.combining(letter))
    if not name.isascii():
        name = tags.get("name:en", "")
    return " ".join(name.upper().split())[:_BANK_LETTERS].strip()


def _kind(tags: dict[str, str]) -> str | None:
    said = {
        category
        for category, kinds in _KINDS.items()
        for key, values in kinds.items()
        if key in tags and (values == "*" or tags[key] in values.split())
    }
    return said.pop() if len(said) == 1 else None


def _shops(work: Path, *, with_town: bool) -> tuple[list[_Shop], dict[str, list[bool]]]:
    """Les commerces à deviner, puis, par ville, ce que leurs mots suffisaient à dire : juste ou
    faux."""
    shops: list[_Shop] = []
    known: dict[str, list[bool]] = {town: [] for town in _TOWNS}
    for town, places in _fetch(work).items():
        for tags in places:
            name, category = _name(tags), _kind(tags)
            end = f" {town.upper()}" if with_town else ""
            label = read_label.__wrapped__(f"CARTE 12/12/26 {name}{end} CB*1234")
            if category is None or not name or not label.merchant:
                continue
            said = recognise(label, Decimal(-20))
            # Des mots qui se contredisent laissent l'opération à classer : le guide répond alors.
            if said and said is not Category.TO_SORT:
                known[town].append(said.value == category)
            else:
                shops.append(_Shop(town, tuple(label.merchant.split()), category))
    return shops, known


def _measure(work: Path) -> None:
    guide = load_shop_guide()
    if guide is None:
        raise SystemExit("Pas de guide : lancer d'abord scripts/build_shop_guide.py")
    for with_town in (False, True):
        shops, known = _shops(work, with_town=with_town)
        print("Avec la ville derrière le nom" if with_town else "Le nom seul")
        guessed: dict[str, list[bool | None]] = {town: [] for town in _TOWNS}
        ideas: dict[str, list[bool]] = {town: [] for town in _TOWNS}
        for shop in shops:
            said = guide.category_of(shop.words)
            guessed[shop.town].append(said.value == shop.category if said else None)
            if not said and (idea := guide.idea_of(shop.words)):
                ideas[shop.town].append(idea.value == shop.category)
        for name, town in _TOWNS.items():
            note = " (réglage)" if town.is_tuned_on else ""
            print(f"  {name + note:<24}{_shares([name], known, guessed)}")
        for is_french, where in ((True, "France"), (False, "Ailleurs")):
            names = [
                name
                for name, town in _TOWNS.items()
                if town.is_french == is_french and not town.is_tuned_on
            ]
            print(f"  {where + ', contrôle':<24}{_shares(names, known, guessed)}")
            asked = sum(len(known[name]) + len(guessed[name]) for name in names)
            proposed = [is_right for name in names for is_right in ideas[name]]
            part, right = len(proposed) / asked, sum(proposed) / len(proposed)
            print(f"  {'':<24}proposés en plus {part:4.0%}, {right:.1%} justes")


def _shares(
    names: list[str], known: dict[str, list[bool]], guessed: dict[str, list[bool | None]]
) -> str:
    """Pour ces villes : ce que dit le guide, puis les mots et le guide ensemble."""
    by_words = [is_right for name in names for is_right in known[name]]
    asked = [is_right for name in names for is_right in guessed[name]]
    by_guide = [is_right for is_right in asked if is_right is not None]
    answers = by_words + by_guide
    return (
        f"guide {len(by_guide) / len(asked):4.0%} de {len(asked):>5}, "
        f"{sum(by_guide) / len(by_guide):.1%} justes ; "
        f"en tout {len(answers) / (len(by_words) + len(asked)):4.0%}, "
        f"{sum(answers) / len(answers):.1%} justes"
    )


def _tune(work: Path) -> None:
    """Cherche, par catégorie, la plus basse certitude qui garde assez de réponses justes."""
    from scripts.build_shop_guide import pieces_matrix

    votes, model = np.load(work / "votes.npz"), np.load(work / "model.npz")
    shops = [shop for shop in _shops(work, with_town=False)[0] if _TOWNS[shop.town].is_tuned_on]
    is_here = np.array([_TOWNS[shop.town].is_french for shop in shops])
    truth = np.array([CATEGORIES.index(shop.category) for shop in shops])
    keys = np.array([name_key(shop.words) for shop in shops], np.uint32)
    places = np.minimum(votes["shops"].searchsorted(keys), len(votes["shops"]) - 1)
    is_known = (votes["shops"][places] == keys) & (
        votes["ranks"][places] != CATEGORIES.index(NOT_A_SHOP)
    )
    is_french = votes["is_french"][places]
    said = (votes["ranks"][places], votes["shares"][places], truth)
    print("SHARES", _floors(*said, is_known & is_french & is_here))
    print("SHARES_ABROAD", _floors(*said, is_known & ~is_french & ~is_here))
    pieces = pieces_matrix([" ".join(shop.words) for shop in shops])
    sums = pieces @ (model["weights"].T * float(model["scale"])) + model["biases"]
    shares = 1 / (1 + np.exp(-sums))
    shares /= shares.sum(axis=1, keepdims=True)
    guessed = (shares.argmax(axis=1), shares.max(axis=1), truth)
    print("FLOORS", _floors(*guessed, ~is_known, _WANTED_OF_MODEL))
    # Les idées ne servent que là où le guide livré se tait : le refaire d'abord.
    guide = load_shop_guide()
    is_silent = np.array([not (guide and guide.category_of(shop.words)) for shop in shops])
    shares[:, CATEGORIES.index(NOT_A_SHOP)] = 0
    ideas = (shares.argmax(axis=1), shares.max(axis=1), truth)
    print("IDEA_FLOORS", _floors(*ideas, is_silent, _WANTED_OF_IDEAS))


def _floors(
    said: Any, sure: Any, truth: Any, among: Any, wanted: float = _WANTED
) -> dict[str, float]:
    floors = {}
    for rank, category in enumerate(CATEGORIES):
        chosen = among & (said == rank)
        order = np.argsort(-sure[chosen])
        good = (said == truth)[chosen][order].cumsum() / np.arange(1, chosen.sum() + 1)
        kept = np.nonzero(good >= wanted)[0]
        is_enough = category != NOT_A_SHOP and len(kept) and kept[-1] + 1 >= _LEAST_ANSWERS
        floors[category] = round(float(sure[chosen][order][kept[-1]]), 3) if is_enough else 2.0
    return floors


def main() -> None:
    """Règle les seuils, ou mesure le guide livré."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--tune", action="store_true")
    options = parser.parse_args()
    (_tune if options.tune else _measure)(options.work)


if __name__ == "__main__":
    main()
