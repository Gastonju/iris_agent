"""Calcule ce que donnerait en un an un produit qui passe d'un contrat à terme au suivant.

Un contrat à terme a une date de fin. Le produit vend celui qui finit et achète le suivant, presque
chaque mois. Si le suivant coûte plus cher, il en achète un peu moins à chaque fois. Son résultat a
donc trois parts : le prix, ces passages, et ce que rapporte l'argent en attendant.

Les vrais prix à terme du jour n'ont pas de source que tout le monde ait le droit de redonner. Rien
n'est donc mesuré ici : ce sont des cas ronds, pour voir ce que ces passages peuvent peser.
"""

from __future__ import annotations

from modules.portfolio.entities.contract_study import ContractCase, ContractStudy

_SWITCHES = 12
_PRICE_CHANGES = (-0.2, 0.0, 0.2)
_GAPS = (0.01, 0.0, -0.01)


def imagine_contracts(interest: float | None, fee: float | None) -> ContractStudy:
    """Croise trois évolutions du prix et trois écarts entre contrats.

    Args:
        interest: Ce que rapporte en un an l'argent placé sans risque, dans la monnaie des contrats.
        fee: Frais du produit en un an.
    """
    return ContractStudy(
        interest,
        fee,
        _PRICE_CHANGES,
        tuple(
            ContractCase(
                gap,
                tuple(
                    hold_contracts(change, gap, interest or 0.0, fee or 0.0)
                    for change in _PRICE_CHANGES
                ),
            )
            for gap in _GAPS
        ),
    )


def hold_contracts(price_change: float, gap: float, interest: float, fee: float) -> float:
    """Gain d'un an d'un produit qui change de contrat tous les mois.

    Args:
        price_change: Évolution du prix en un an.
        gap: Ce que le contrat suivant coûte de plus que celui qui finit.
        interest: Ce que rapporte l'argent en attendant, en un an.
        fee: Frais d'un an.
    """
    # Un contrat acheté plus cher rejoint le prix du moment quand il finit : cet écart est perdu.
    kept: float = (1 + gap) ** -_SWITCHES
    return (1 + price_change) * kept * (1 + interest) * (1 - fee) - 1
