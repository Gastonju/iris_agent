"""Ce que donnerait un produit qui suit des contrats à terme, selon le prix et ses contrats."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ContractCase:
    """Un an avec le même écart entre un contrat et le suivant.

    Attributes:
        gap: Ce que le contrat suivant coûte de plus que celui qui finit, chaque mois : 0,01 pour
            1 % de plus.
        results: Gain ou perte du produit, pour chaque évolution de `ContractStudy.price_changes`.
    """

    gap: float
    results: tuple[float, ...]


@dataclass(frozen=True)
class ContractStudy:
    """Des cas imaginés, pas une prévision.

    Attributes:
        interest: Ce que rapporte en un an l'argent qui attend. `None` s'il n'est pas connu, et il
            n'est alors pas compté.
        fee: Frais d'un an, de même.
        price_changes: Évolutions du prix imaginées, en un an.
        cases: Les cas.
    """

    interest: float | None
    fee: float | None
    price_changes: tuple[float, ...]
    cases: tuple[ContractCase, ...]
