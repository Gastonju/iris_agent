"""Frais annuels de quelques ETF et produits cotés, relevés par Sparcero chez leurs gérants.

La liste entière est lue en une seule demande par nuit, sur les cinq du compte gratuit. Seuls les
frais des produits suivis par Iris en sont publiés, avec la mention `NOTICE` : redonner la liste
serait refaire leur service, et elle contient des codes protégés.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from typing import Any

from modules.portfolio.adapters.published_trends import HIGHEST_FEE
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "ETF data by Sparcero."

_HOST = "etfs.sparcero.com"
_URL = f"https://{_HOST}/api/1.0/files/etf-list.json"
_KEY_PARAMETER = "api_key"
_MAX_BYTES = 100_000_000
# Le total des frais, du plus sûr au moins sûr : chaque gérant l'appelle à sa façon. Les seuls frais
# de gestion n'y sont pas : ils sont plus bas que ce que l'ETF prend vraiment.
_TOTALS = (
    "ter",
    "totalExpenseRatio",
    "expenseRatio",
    "realOngoingCharges",
    "estimatedOngoingCharges",
)
_PERCENT = 100


def download_fees(key: str, isins: Collection[str], report: SourceReport) -> dict[str, float]:
    """Lit les frais annuels des produits voulus.

    Args:
        key: Clé du compte Sparcero.
        isins: Produits voulus.
        report: Compte rendu à remplir.

    Returns:
        Les frais, en part du montant placé : 0,002 pour 0,2 %. Un produit dont le total n'est pas
        donné, ou n'est pas possible, est absent.

    Raises:
        DownloadError: Sparcero ne répond pas, ou les demandes du jour sont épuisées.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    file = download(_URL, _HOST, _MAX_BYTES, key=key, key_parameter=_KEY_PARAMETER)
    try:
        rows = {row["isin"]: row for row in json.load(file)["entries"] if row.get("isin") in isins}
        found = {isin: _total(row.get("fees") or {}) for isin, row in rows.items()}
    except (LookupError, TypeError, AttributeError) as error:
        raise ValueError("liste des ETF de Sparcero illisible") from error
    if not rows:
        raise ValueError("aucun produit suivi dans la liste des ETF de Sparcero")
    fees = {isin: fee for isin, fee in found.items() if fee is not None}
    report.measure(products_expected=len(isins), products_found=len(rows), fees_known=len(fees))
    return fees


def _total(fees: Mapping[str, Any]) -> float | None:
    for name in _TOTALS:
        value: Any = (fees.get(name) or {}).get("value")
        if type(value) in (int, float) and 0 <= value <= HIGHEST_FEE * _PERCENT:
            return float(value) / _PERCENT
    return None
