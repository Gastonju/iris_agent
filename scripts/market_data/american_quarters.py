"""Comptes trimestriels d'une société américaine, tirés du grand fichier de la SEC."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from modules.portfolio.entities.accounting_standard import US_GAAP_QUARTERS
from modules.portfolio.entities.company_accounts import SHARES
from modules.portfolio.use_cases.build_quarters import DatedAmount, build_quarters
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.sec import Deposit, tagged_amount, tidy_name

# Treize trimestres, plus l'année d'avant qui sert à repérer un changement de périmètre.
_HISTORY_DAYS = 1_700
# Un rapport annuel peut sortir trois mois après la clôture, et un quart de plus en retard.
_LATE_DAYS = 200
# Documents d'assemblée générale (DEF 14A, PRE 14C...). Leur tableau des salaires des dirigeants
# recopie le bénéfice de l'année, parfois mille fois trop grand, et souvent le jour même du rapport.
_PROXY_FORM = re.compile(r"14[AC]\b")


def read_quarters(
    cik: int, company: Mapping[str, Any], tickers: tuple[str, ...], today: date
) -> CompanyReport | None:
    """Trimestres d'une société, ou `None` si elle n'en publie pas ou plus.

    Args:
        cik: Numéro de la société à la SEC.
        company: Sa page du grand fichier.
        tickers: Ses codes en bourse.
        today: Date du jour.
    """
    tagged = company.get("facts", {}).get("us-gaap", {})
    amounts: list[DatedAmount] = []
    reports: dict[date, dict[date, str]] = {}
    oldest = today - timedelta(_HISTORY_DAYS)
    for tag in US_GAAP_QUARTERS.tags & tagged.keys():
        for unit, rows in tagged[tag]["units"].items():
            for row in rows:
                if _PROXY_FORM.search(row["form"]):
                    continue
                amount = tagged_amount(tag, unit, row)
                if amount is None or not oldest <= amount.end <= today:
                    continue
                if amount.currency == SHARES and amount.amount <= 0:
                    continue  # Société pas encore constituée : aucune action, donc aucune moyenne.
                published = date.fromisoformat(row["filed"])
                if published < amount.end:
                    continue  # Échéance ou faute de frappe : personne ne connaît encore ce chiffre.
                amounts.append(DatedAmount(amount, published))
                reports.setdefault(amount.end, {})[published] = row["accn"]
    accounts = build_quarters(amounts, US_GAAP_QUARTERS)
    if accounts is None or (today - accounts.periods[0].end).days > _LATE_DAYS:
        return None
    # Le premier rapport à parler de ce trimestre : c'est celui qui l'a annoncé.
    published, number = min(reports[accounts.periods[0].end].items())
    deposit = Deposit(cik, tidy_name(str(company["entityName"])), number, published)
    return CompanyReport(str(cik), deposit.name, published, deposit.page, accounts, tickers)
