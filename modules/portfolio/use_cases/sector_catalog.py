"""Profil de chaque métier. Aucune note ni classement : seulement ce qu'il faut regarder d'abord."""

from __future__ import annotations

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.sector import MissingIndicator, SectorProfile

_IN_THE_TEXT = (
    "Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range."
)

SECTOR_PROFILES = {
    BusinessType.BANK: SectorProfile(
        (
            "efficiency_ratio",
            "net_interest_income_to_assets",
            "return_on_equity",
            "loans_to_deposits",
            "nonaccrual_loans_ratio",
            "equity_multiplier",
            "price_to_book",
        ),
        (
            MissingIndicator(
                "cet1_ratio",
                "Ratio CET1",
                "Il est dans le rapport remis au régulateur. Moins d'une banque américaine sur "
                "trois l'étiquette aussi dans ses comptes.",
            ),
            MissingIndicator(
                "net_interest_margin",
                "Marge nette d'intérêt",
                "Il faudrait la moyenne des actifs qui portent intérêt, publiée sans étiquette. La "
                "marge d'intérêt sur l'actif entier s'en approche.",
            ),
        ),
    ),
    BusinessType.INSURER: SectorProfile(
        ("loss_ratio", "return_on_equity", "equity_multiplier", "price_to_book"),
        (
            MissingIndicator(
                "combined_ratio",
                "Ratio combiné",
                "Il faudrait les frais d'acquisition et de gestion rapportés aux primes : chaque "
                "assureur les étiquette à sa façon.",
            ),
            MissingIndicator(
                "solvency_ratio",
                "Ratio de solvabilité",
                "Il est dans le rapport remis au régulateur, pas dans les comptes.",
            ),
        ),
    ),
    BusinessType.FINANCE: SectorProfile(
        ("return_on_equity", "return_on_assets", "equity_multiplier", "price_to_book")
    ),
    BusinessType.TECHNOLOGY: SectorProfile(
        (
            "revenue_growth",
            "gross_margin",
            "research_intensity",
            "stock_compensation_ratio",
            "free_cash_flow_margin",
        ),
        (MissingIndicator("recurring_revenue", "Revenus récurrents", _IN_THE_TEXT),),
    ),
    BusinessType.RETAIL: SectorProfile(
        (
            "revenue_growth",
            "gross_margin",
            "operating_margin",
            "inventory_turnover",
            "receivables_turnover",
        ),
        (MissingIndicator("same_store_sales", "Ventes à magasins comparables", _IN_THE_TEXT),),
    ),
    BusinessType.MANUFACTURING: SectorProfile(
        (
            "operating_margin",
            "return_on_invested_capital",
            "capex_intensity",
            "asset_turnover",
            "inventory_turnover",
            "working_capital",
            "research_intensity",
        )
    ),
    BusinessType.REAL_ESTATE: SectorProfile(
        ("net_debt_to_ebitda", "debt_to_assets", "interest_coverage", "dividend_yield"),
        (
            MissingIndicator(
                "ffo",
                "FFO, le bénéfice hors amortissement des immeubles",
                "Il faut retirer les gains sur les immeubles vendus et n'ajouter que "
                "l'amortissement des immeubles. Beaucoup de foncières n'étiquettent pas ces gains.",
            ),
            MissingIndicator(
                "affo",
                "AFFO, le FFO après travaux d'entretien",
                "Aucune définition commune : chaque foncière choisit la sienne.",
            ),
            MissingIndicator(
                "nav",
                "Actif net réévalué",
                "Aux États-Unis, les immeubles restent à leur prix d'achat : leur valeur "
                "d'aujourd'hui n'est pas publiée.",
            ),
            MissingIndicator("occupancy", "Taux d'occupation", _IN_THE_TEXT),
        ),
    ),
    BusinessType.ENERGY: SectorProfile(
        (
            "operating_margin",
            "capex_intensity",
            "free_cash_flow",
            "net_debt",
            "net_debt_to_ebitda",
        ),
        (
            MissingIndicator("production", "Production", _IN_THE_TEXT),
            MissingIndicator(
                "reserves",
                "Réserves prouvées",
                "Publiées une fois par an, en barils et en mètres cubes, par région : aucun total "
                "commun à toutes les sociétés.",
            ),
        ),
    ),
}
_COMMON = SectorProfile(
    (
        "revenue_growth",
        "operating_margin",
        "return_on_equity",
        "free_cash_flow_margin",
        "net_debt_to_ebitda",
    )
)


def sector_profile(business: BusinessType) -> SectorProfile:
    """Ce qu'il faut regarder d'abord dans ce métier.

    Args:
        business: Métier de la société. Inconnu ou sans profil, les indicateurs sont généraux.
    """
    return SECTOR_PROFILES.get(business, _COMMON)
