"""Les montants et les mois tels que les sociétés américaines les écrivent dans leurs annonces."""

from __future__ import annotations

from decimal import Decimal

# Expressions régulières, à lire sans tenir compte des majuscules.
NUMBER = r"\d[\d,]*(?:\.\d+)?"
UNIT = r"billion|million|thousand|mm\b|[BMK]\b"
SIGN = r"(?:US\s?)?\$\s?"
MONTHS = tuple(
    "january february march april may june july august september october november december".split()
)
_THOUSAND, _MILLION, _BILLION = Decimal(1_000), Decimal(1_000_000), Decimal(1_000_000_000)
_SCALES = {
    "thousand": _THOUSAND,
    "k": _THOUSAND,
    "million": _MILLION,
    "mm": _MILLION,
    "m": _MILLION,
    "billion": _BILLION,
    "b": _BILLION,
}


def read_amount(number: str, unit: str | None = None) -> Decimal:
    """Valeur d'un montant écrit.

    Args:
        number: Un texte reconnu par `NUMBER`, comme « 1,250.5 ».
        unit: Un texte reconnu par `UNIT`, `None` si le nombre est entier.
    """
    return Decimal(number.replace(",", "")) * (_SCALES[unit.lower()] if unit else 1)
