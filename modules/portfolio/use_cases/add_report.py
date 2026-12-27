"""Ajoute un rapport officiel à ceux que la personne a déjà ouverts pour une société."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from modules.portfolio.entities.company_accounts import CompanyAccounts, FiledAccounts, Filing
from modules.portfolio.entities.own_report import (
    LONGEST_DELAY,
    OWN_FILE,
    OwnAccounts,
    ReportProblem,
)
from modules.portfolio.use_cases.check_accounts import find_problems, without_wrong_signs
from modules.portfolio.use_cases.extend_history import MOST_YEARS, extend_history


class ReportRefused(ValueError):
    """Ce rapport n'est pas gardé."""

    def __init__(self, problem: ReportProblem) -> None:
        super().__init__(problem.value)
        self.problem = problem


def add_report(
    known: OwnAccounts | None,
    company: OwnAccounts,
    issuer: str,
    today: date,
    *,
    is_sure: bool = False,
) -> OwnAccounts:
    """Range un nouveau rapport avec les autres. Celui du même exercice est remplacé.

    Args:
        known: Ce qui est déjà gardé pour cette société.
        company: La société, avec ce seul nouveau rapport.
        issuer: Son code LEI officiel, vide s'il est inconnu.
        today: Date du jour.
        is_sure: La personne confirme que c'est la bonne société.

    Raises:
        ReportRefused: Ses chiffres se contredisent, ou il semble venir d'une autre société.
    """
    new, others = without_wrong_signs(company.reports[0]), known.reports if known else ()
    if find_problems(new, today):
        raise ReportRefused(ReportProblem.INCOHERENT)
    expected = issuer or (others[0].issuer if others else "")
    if not is_sure and expected and new.issuer and new.issuer != expected:
        raise ReportRefused(ReportProblem.OTHER_COMPANY)
    kept = [new, *(each for each in others if _end(each) != _end(new))]
    reports = tuple(sorted(kept, key=_end, reverse=True)[:MOST_YEARS])
    if find_problems(file_reports(reports, today).accounts, today):
        raise ReportRefused(ReportProblem.INCOHERENT)
    is_verified = bool(issuer) and all(each.issuer == issuer for each in reports)
    return OwnAccounts(company.isin, company.name, reports, is_verified)


def file_reports(reports: Sequence[CompanyAccounts], known_on: date) -> FiledAccounts:
    """Relie ces rapports, et les date du plus tard qu'ils ont pu sortir.

    Args:
        reports: Du plus récent au plus ancien.
        known_on: Jour où ils étaient déjà sortis, puisque la personne les a.
    """
    latest, *older = (
        FiledAccounts(each, Filing(min(_end(each) + LONGEST_DELAY, known_on), OWN_FILE))
        for each in reports
    )
    return FiledAccounts(extend_history(latest.accounts, older), latest.filing)


def _end(accounts: CompanyAccounts) -> date:
    return accounts.periods[0].end
