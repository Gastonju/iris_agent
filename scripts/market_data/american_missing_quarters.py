"""Rapports trimestriels américains absents de la page de leur société, lus à part.

Dans le grand fichier de la SEC, un groupe qui dépose un seul rapport avec ses filiales ne le
retrouve souvent que dans la page de l'une d'elles ; d'autres rapports n'y sont nulle part. Ils sont
repérés dans le registre des dépôts et lus une seule fois. Leurs chiffres sont ensuite ajoutés
chaque nuit à la page de leur société, comme si la SEC les y avait rangés : tous les contrôles
passent après, et restent les mêmes.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from modules.portfolio.adapters.report_reader import ReportError, read_quarterly_figures
from scripts.market_data.record_checks import READING
from scripts.market_data.sec import Deposit, download_figures
from scripts.market_data.web import DownloadError, MissingFileError

logger = logging.getLogger(__name__)

QUARTERLY_FORM = "10-Q"
# La première nuit en lit environ soixante-dix. Bien plus, et c'est le grand fichier entier qui est
# en retard : il se complétera tout seul.
_MOST_REPORTS = 200
# Quelques rapports perdus ne comptent pas ; au-delà, c'est la SEC qui ne répond plus.
_MAX_MISSED = 5


class MissingFigure(NamedTuple):
    """Un chiffre d'un rapport lu à part, écrit comme dans le grand fichier de la SEC.

    Un rapport sans aucun chiffre à prendre tient en une ligne sans étiquette : il est lu, et ne
    sera pas redemandé.

    Attributes:
        company: Numéro à la SEC de la société dont ce sont les comptes.
        filing: Numéro du dépôt.
        filed: Jour du dépôt.
        norm: Norme de l'étiquette, ou `dei` pour la première page du rapport.
        tag: Étiquette.
        unit: Devise, ou `shares` pour un nombre d'actions.
        start: Premier jour de la période, vide pour une situation à une date.
        end: Dernier jour de la période.
        value: Montant.
        reading: Version de la lecture : une plus récente cherche d'autres chiffres, et relit.
    """

    company: str
    filing: str
    filed: str
    norm: str = ""
    tag: str = ""
    unit: str = ""
    start: str = ""
    end: str = ""
    value: str = ""
    reading: str = str(READING)


class MissingQuarters:
    """Rapports trimestriels lus à part, les nuits passées et celle-ci.

    Attributes:
        expected: Nombre de rapports à lire cette nuit.
        read: Nombre de ceux qui l'ont été.
        missed: Ce qui a empêché de lire les autres, par numéro. Ils seront redemandés.
    """

    def __init__(
        self, contact: str, latest: Mapping[int, Deposit], known: Iterable[MissingFigure]
    ) -> None:
        """Reprend ce qui est déjà lu.

        Args:
            contact: Adresse e-mail que la SEC exige de tout programme.
            latest: Dernier rapport trimestriel de chaque société, d'après le registre.
            known: Chiffres lus les nuits passées.
        """
        self._contact, self._latest = contact, latest
        self._filings: dict[str, list[MissingFigure]] = {}
        for figure in known:
            self._filings.setdefault(figure.filing, []).append(figure)
        self.expected = self.read = 0
        self.missed: dict[str, str] = {}

    @property
    def figures(self) -> list[MissingFigure]:
        """Tous les chiffres lus, à garder pour les nuits suivantes."""
        return [figure for figures in self._filings.values() for figure in figures]

    def complete(self, cik: int, company: dict[str, Any], page: bytes) -> None:
        """Ajoute à la page d'une société les rapports trimestriels qui n'y sont pas.

        Un rapport que la SEC a rangé entre-temps à sa place n'est pas ajouté une seconde fois.

        Args:
            cik: Numéro de la société.
            company: Sa page du grand fichier, modifiée sur place.
            page: La même, telle que la SEC l'écrit.
        """
        deposit = self._latest.get(cik)
        if deposit and deposit.number.encode() not in page and not self._is_read(deposit.number):
            self.expected += 1
            if self.read < _MOST_REPORTS and len(self.missed) <= _MAX_MISSED:
                self._read(deposit)
        for number, figures in self._filings.items():
            # Un dépôt commun est aussi au nom des filiales : seul son auteur reçoit les chiffres.
            if figures[0].company == str(cik) and number.encode() not in page:
                _add(company, figures)

    def _is_read(self, number: str) -> bool:
        """Vrai pour un rapport déjà lu par cette version, ou déjà demandé en vain cette nuit."""
        known = self._filings.get(number)
        return number in self.missed or (known is not None and known[0].reading == str(READING))

    def _read(self, deposit: Deposit) -> None:
        """Lit un rapport et retient ses chiffres, ou qu'il n'y en a aucun à prendre."""
        try:
            figures = _read_figures(deposit, self._contact)
        except MissingFileError as error:
            logger.warning("SEC, rapport %s : %s", deposit.number, error)
            figures = []
        except (DownloadError, ReportError, ValueError) as error:
            self.missed[deposit.number] = str(error)
            return
        self.read += 1
        nothing = MissingFigure(str(deposit.cik), deposit.number, deposit.published.isoformat())
        self._filings[deposit.number] = figures or [nothing]


def _read_figures(deposit: Deposit, contact: str) -> list[MissingFigure]:
    """Chiffres d'un rapport, aucun s'il n'en a pas ou ne dit pas de quelle société il parle."""
    content = download_figures(deposit, contact)
    if content is None:
        return []
    with content:
        issuer, amounts = read_quarterly_figures(content)
    company = int(issuer) if issuer.isdecimal() else 0
    if not company:
        return []
    return [
        MissingFigure(
            str(company),
            deposit.number,
            deposit.published.isoformat(),
            norm,
            item.tag,
            item.currency,
            item.start.isoformat() if item.start else "",
            item.end.isoformat(),
            str(item.amount),
        )
        for norm, found in amounts.items()
        for item in found
    ]


def _add(company: dict[str, Any], figures: Iterable[MissingFigure]) -> None:
    """Ajoute des chiffres à la page d'une société, dans la forme que la SEC leur donne."""
    for figure in figures:
        if not figure.tag:
            continue
        row: dict[str, Any] = {"start": figure.start} if figure.start else {}
        row |= {
            "end": figure.end,
            "val": float(figure.value),
            "accn": figure.filing,
            "form": QUARTERLY_FORM,
            "filed": figure.filed,
        }
        tags = company.setdefault("facts", {}).setdefault(figure.norm, {})
        units = tags.setdefault(figure.tag, {"units": {}})["units"]
        units.setdefault(figure.unit, []).append(row)
