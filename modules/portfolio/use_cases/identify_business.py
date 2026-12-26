"""Métier d'une société : le code que lui donne la SEC, corrigé par ce que disent ses comptes.

Le code SIC date parfois de la naissance de la société. Les comptes, eux, ne trompent pas sur
l'essentiel : une banque publie des dépôts et des intérêts, et ne dit jamais ce qu'elle doit payer
dans l'année. Les sociétés françaises n'ont pas de code : seules banques et assurances se
reconnaissent, les autres gardent un métier inconnu.
"""

from __future__ import annotations

from decimal import Decimal

from modules.portfolio.entities.accounting_standard import IFRS
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.statement import Statement

# Codes SIC de chaque métier. Le premier intervalle qui convient l'emporte.
_BUSINESS_OF_CODES = (
    (range(1200, 1400), BusinessType.ENERGY),  # Charbon, pétrole et gaz, forages.
    (range(2900, 3000), BusinessType.ENERGY),  # Raffinage.
    (range(4610, 4620), BusinessType.ENERGY),  # Oléoducs.
    (range(4922, 4923), BusinessType.ENERGY),  # Gazoducs.
    (range(3570, 3580), BusinessType.TECHNOLOGY),  # Ordinateurs.
    (range(3660, 3680), BusinessType.TECHNOLOGY),  # Télécommunications, puces.
    (range(7370, 7380), BusinessType.TECHNOLOGY),  # Logiciels et services en ligne.
    (range(2000, 4000), BusinessType.MANUFACTURING),
    (range(5200, 6000), BusinessType.RETAIL),  # Restaurants compris.
    (range(6020, 6037), BusinessType.BANK),
    (range(6300, 6400), BusinessType.INSURER),
    (range(6411, 6412), BusinessType.OTHER),  # Courtiers : ils ne portent aucun risque.
    (range(6500, 6600), BusinessType.REAL_ESTATE),
    (range(6770, 6771), BusinessType.OTHER),  # Coquilles qui cherchent une société à racheter.
    (range(6792, 6796), BusinessType.OTHER),  # Redevances sur des brevets et des mines.
    (range(6798, 6799), BusinessType.REAL_ESTATE),
    (range(6000, 6800), BusinessType.FINANCE),
)
# Une banque gagne chaque année en intérêts plus d'un centième de ce qu'elle possède ; une société
# de gestion ou un industriel, bien moins.
_LEAST_INTEREST_ON_ASSETS = Decimal("0.01")
_LEAST_INTEREST_ON_SALES = Decimal("0.5")


def identify_business(statement: Statement, sic: str = "") -> BusinessType:
    """Reconnaît le métier d'une société.

    Args:
        statement: Ses douze derniers mois, ou son dernier exercice.
        sic: Son code SIC, vide s'il est inconnu.
    """
    found = _of_code(sic)
    amounts = statement.amounts
    # Une banque ou un assureur ne range pas son bilan entre court et long terme.
    sorted_by_term = Figure.CURRENT_ASSETS in amounts
    lender = not sorted_by_term and _lives_on_interest(statement)
    match found:
        case BusinessType.UNKNOWN if lender:
            # Une banque américaine étiquette ses dépôts ; une banque française, pas toujours.
            deposits = Figure.DEPOSITS in amounts or statement.standard == IFRS.name
            return BusinessType.BANK if deposits else BusinessType.FINANCE
        case BusinessType.UNKNOWN if Figure.PREMIUMS_EARNED in amounts and not sorted_by_term:
            return BusinessType.INSURER
        case BusinessType.BANK if sorted_by_term:
            return BusinessType.UNKNOWN
        case BusinessType.FINANCE if lender and Figure.DEPOSITS in amounts:
            return BusinessType.BANK
        case BusinessType.FINANCE if sorted_by_term:
            return BusinessType.OTHER
        case BusinessType.REAL_ESTATE if lender:  # Il prête sur des immeubles, sans en posséder.
            return BusinessType.FINANCE
    return found


def _of_code(sic: str) -> BusinessType:
    if not sic.isdecimal():
        return BusinessType.UNKNOWN
    code = int(sic)
    return next((kind for codes, kind in _BUSINESS_OF_CODES if code in codes), BusinessType.OTHER)


def _lives_on_interest(statement: Statement) -> bool:
    """Vrai si les intérêts font l'essentiel de ce que gagne la société."""
    amounts = {figure: amount.value for figure, amount in statement.amounts.items()}
    interest = max(
        amounts.get(Figure.INTEREST_REVENUE, Decimal(0)),
        amounts.get(Figure.NET_INTEREST_INCOME, Decimal(0)),
    )
    # Sans actif ou sans ventes publiés, l'autre comparaison suffit.
    return (
        interest > amounts.get(Figure.ASSETS, Decimal(0)) * _LEAST_INTEREST_ON_ASSETS
        and interest > amounts.get(Figure.REVENUE, Decimal(0)) * _LEAST_INTEREST_ON_SALES
    )
