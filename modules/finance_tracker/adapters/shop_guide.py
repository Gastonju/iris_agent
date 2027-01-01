"""Le guide des commerces livré avec Iris : un annuaire, et un petit modèle pour les autres noms.

`shops.bin` est fait par `scripts/build_shop_guide.py`. Il ne contient aucun nom : seulement le
numéro de chacun, et la catégorie qui va avec.
"""

from __future__ import annotations

import json
import logging
import lzma
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.use_cases.guess_shops import name_key, name_pieces

if TYPE_CHECKING:
    from numpy.typing import NDArray

logger = logging.getLogger(__name__)

GUIDE_FILE = Path(__file__).resolve().parent.parent / "shops.bin"
HEADER_BYTES = 4
# Le nom d'une ville tient en quatre mots au plus : « saint jean de luz ».
_TOWN_WORDS = 4
# Sans la ville, il doit rester un vrai nom.
_LEAST_LETTERS = 3
# Certitude à partir de laquelle une idée du modèle est juste deux fois sur trois, là où le guide se
# tait. Une catégorie absente n'est jamais proposée. Réglé par `measure_shop_guide.py --tune`.
IDEA_FLOORS = {
    Category.GROCERIES: 0.013,
    Category.HEALTH: 0.08,
    Category.OTHER: 0.54,
    Category.OUTINGS: 0.711,
    Category.SHOPPING: 0.719,
    Category.TRANSPORT: 0.025,
    Category.TRAVEL: 0.458,
    Category.EDUCATION: 0.366,
    Category.SUBSCRIPTIONS: 0.047,
}


@dataclass(frozen=True)
class ShopGuideFile:
    """Le guide, une fois lu.

    Attributes:
        categories: Une catégorie par rang, `None` pour ce qui n'est pas un commerce.
        shops: Numéros des commerces connus, dans l'ordre.
        ranks: Rang de la catégorie de chacun.
        towns: Numéros des villes, dans l'ordre.
        weights: Ce que chaque morceau de nom pèse pour chaque catégorie, en pas de `scale`.
        scale: Un pas de `weights`.
        biases: Point de départ de chaque catégorie.
        floors: Certitude à partir de laquelle le modèle a le droit de répondre.
    """

    categories: tuple[Category | None, ...]
    shops: NDArray[Any]
    ranks: NDArray[Any]
    towns: NDArray[Any]
    weights: NDArray[Any]
    scale: float
    biases: NDArray[Any]
    floors: tuple[float, ...]
    # Les mêmes noms reviennent à chaque changement du livre.
    _answers: dict[tuple[str, ...], NDArray[Any]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def category_of(self, words: tuple[str, ...]) -> Category | None:
        """Donne la catégorie d'un commerce, `None` dans le doute.

        Args:
            words: Les mots de son nom, en minuscules et sans accent.
        """
        names = list(self._without_town(words))
        for name in names:
            place = _find(self.shops, name_key(name))
            if place is not None:
                return self.categories[int(self.ranks[place])]
        shares = self._shares(names[-1])
        rank = int(shares.argmax())
        return self.categories[rank] if shares[rank] >= self.floors[rank] else None

    def idea_of(self, words: tuple[str, ...]) -> Category | None:
        """Donne sa meilleure idée d'un commerce dont il doute, `None` si elle ne vaut rien.

        Args:
            words: Les mots de son nom, en minuscules et sans accent.
        """
        shares = self._shares(list(self._without_town(words))[-1])
        named = zip(shares.tolist(), self.categories, strict=True)
        share, idea = max((share, category) for share, category in named if category)
        return idea if idea in IDEA_FLOORS and share >= IDEA_FLOORS[idea] else None

    def _without_town(self, words: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
        """Le nom entier, puis sans la ville que la banque écrit derrière, s'il y en a une."""
        yield words
        for size in range(min(_TOWN_WORDS, len(words) - 1), 0, -1):
            name, town = words[:-size], words[-size:]
            is_name = sum(map(len, name)) >= _LEAST_LETTERS
            if is_name and _find(self.towns, name_key(town)) is not None:
                yield name
                return

    def _shares(self, words: tuple[str, ...]) -> NDArray[Any]:
        """Ce que le modèle donne à chaque catégorie, 1 en tout."""
        import numpy

        if (known := self._answers.get(words)) is not None:
            return known
        size = self.weights.shape[1]
        pieces = sorted({piece % size for piece in name_pieces(words)})
        sums = self.weights[:, pieces].sum(axis=1) * self.scale / len(pieces) ** 0.5
        shares = 1 / (1 + numpy.exp(-(sums + self.biases)))
        self._answers[words] = cast("NDArray[Any]", shares / shares.sum())
        return self._answers[words]


def load_shop_guide(path: Path = GUIDE_FILE) -> ShopGuideFile | None:
    """Lit le guide. Lent : jamais sur le fil Qt.

    Args:
        path: Fichier fait par `scripts/build_shop_guide.py`.

    Returns:
        Le guide, ou `None` s'il manque ou ne se lit pas : les commerces inconnus restent alors à
        classer.
    """
    try:
        return _unpack(path.read_bytes())
    except (OSError, lzma.LZMAError, ValueError, KeyError, TypeError, ImportError) as error:
        logger.warning("Guide des commerces illisible : %s.", type(error).__name__)
        return None


def _unpack(content: bytes) -> ShopGuideFile:
    import numpy

    end = HEADER_BYTES + int.from_bytes(content[:HEADER_BYTES], "little")
    header = json.loads(content[HEADER_BYTES:end])
    ranks = len(header["categories"])
    size = 5 * header["shops"] + 4 * header["towns"] + ranks * header["pieces"]
    # Un octet de plus que prévu : un fichier trop gros se voit, sans se déplier en entier.
    unpacker = lzma.LZMADecompressor()
    parts = memoryview(unpacker.decompress(content[end:], size + 1))
    if len(parts) != size or not unpacker.eof:
        raise ValueError("guide coupé ou trop gros")

    def take(kind: str, count: int) -> NDArray[Any]:
        nonlocal parts
        size = numpy.dtype(kind).itemsize * count
        # Une copie : sinon, chaque morceau garderait le tout en mémoire.
        taken = numpy.frombuffer(parts[:size], kind).copy()
        parts = parts[size:]
        return taken

    def take_numbers(count: int) -> NDArray[Any]:
        # Écrits par écarts, les octets forts ensemble : le fichier est deux fois plus petit.
        gaps = take("u1", 4 * count).reshape(4, count).T.copy().view("<u4").ravel()
        return gaps.cumsum(dtype=numpy.uint32)

    shops = take_numbers(header["shops"])
    return ShopGuideFile(
        categories=tuple(Category(name) if name else None for name in header["categories"]),
        shops=shops,
        ranks=take("u1", header["shops"]),
        towns=take_numbers(header["towns"]),
        weights=take("i1", ranks * header["pieces"]).reshape(ranks, -1),
        scale=header["scale"],
        biases=numpy.array(header["biases"]),
        floors=tuple(header["floors"]),
    )


def _find(numbers: NDArray[Any], wanted: int) -> int | None:
    """Place d'un numéro dans une liste triée, `None` s'il n'y est pas."""
    import numpy

    place = int(numbers.searchsorted(numpy.uint32(wanted)))
    return place if place < len(numbers) and int(numbers[place]) == wanted else None
