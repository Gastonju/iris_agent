"""Rapports américains absents de la page de leur société, lus à part.

Dans le grand fichier de la SEC, un groupe qui dépose un seul rapport avec ses filiales ne le
retrouve souvent que dans la page de l'une d'elles ; d'autres rapports n'y sont nulle part. Ils sont
repérés dans le registre des dépôts et lus une seule fois. Leurs chiffres sont ensuite rangés
chaque nuit dans la page de leur société, et retirés de celle de la filiale : tous les contrôles
passent après, et restent les mêmes. Jusqu'à cette lecture, quelques jours après le dépôt, la
filiale montre encore les comptes du groupe.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, NamedTuple

from modules.portfolio.adapters.report_reader import ReportError, read_american_figures
from scripts.market_data.record_checks import READING
from scripts.market_data.sec import Deposit, download_figures
from scripts.market_data.web import DownloadError, MissingFileError

logger = logging.getLogger(__name__)

# Le trimestre, l'année, et l'année raccourcie par un changement de date de clôture.
AMERICAN_FORMS = frozenset({"10-Q", "10-K", "10-KT"})
# La première nuit en lit environ deux cents. Bien plus, et c'est le grand fichier entier qui est en
# retard : il se complétera tout seul.
_MOST_REPORTS = 300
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
        form: Sorte de rapport, comme `10-K`.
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
    form: str
    norm: str = ""
    tag: str = ""
    unit: str = ""
    start: str = ""
    end: str = ""
    value: str = ""
    reading: str = str(READING)


class MissingReports:
    """Rapports américains lus à part, les nuits passées et celle-ci.

    Attributes:
        expected: Nombre de rapports à lire cette nuit.
        read: Nombre de ceux qui l'ont été.
        missed: Ce qui a empêché de lire les autres, par numéro. Ils seront redemandés.
    """

    def __init__(
        self, contact: str, deposits: Iterable[Deposit], known: Iterable[MissingFigure]
    ) -> None:
        """Reprend ce qui est déjà lu.

        Args:
            contact: Adresse e-mail que la SEC exige de tout programme.
            deposits: Rapports récents des sociétés cotées, d'après le registre.
            known: Chiffres lus les nuits passées.
        """
        self._contact = contact
        self._deposits: dict[int, list[Deposit]] = defaultdict(list)
        for deposit in deposits:
            if deposit.form in AMERICAN_FORMS:
                self._deposits[deposit.cik].append(deposit)
        self._filings: dict[str, list[MissingFigure]] = {}
        for figure in known:
            self._filings.setdefault(figure.filing, []).append(figure)
        self.expected = self.read = 0
        self.missed: dict[str, str] = {}

    @property
    def figures(self) -> list[MissingFigure]:
        """Tous les chiffres lus, à garder pour les nuits suivantes."""
        return [figure for figures in self._filings.values() for figure in figures]

    @property
    def of_others(self) -> set[str]:
        """Adresse de chaque rapport déposé au nom d'une société avec les comptes d'une autre."""
        return {
            deposit.page
            for cik, deposits in self._deposits.items()
            for deposit in deposits
            if self._author(deposit.number) not in ("", str(cik))
        }

    def complete(self, cik: int, company: dict[str, Any], page: bytes) -> None:
        """Ajoute à la page d'une société ses rapports absents, et en retire ceux de son groupe.

        Un rapport que la SEC a rangé entre-temps à sa place n'est pas ajouté une seconde fois.

        Args:
            cik: Numéro de la société.
            company: Sa page du grand fichier, modifiée sur place.
            page: La même, telle que la SEC l'écrit.
        """
        deposits = self._deposits.get(cik, ())
        for deposit in deposits:
            if deposit.number.encode() not in page and not self._is_read(deposit.number):
                self.expected += 1
                if self.read < _MOST_REPORTS and len(self.missed) <= _MAX_MISSED:
                    self._read(deposit)
        groups = {self._author(deposit.number) for deposit in deposits} - {"", str(cik)}
        for number, figures in self._filings.items():
            # Un dépôt commun est aussi au nom des filiales : seul son auteur a les chiffres, même
            # longtemps après, quand le registre ne cite plus ce rapport.
            author = figures[0].company
            if author == str(cik) and number.encode() not in page:
                _add(company, figures)
            elif author in groups and number.encode() in page:
                _remove(company, number)

    def _author(self, number: str) -> str:
        """Société cotée dont un rapport lu donne les comptes, vide si on n'en connaît pas."""
        known = self._filings.get(number)
        if known is None or not known[0].tag:
            return ""
        # Une nouvelle maison mère dépose d'abord sous le numéro de celle qu'elle remplace, et qui
        # n'est plus cotée : ce rapport reste le sien.
        return known[0].company if int(known[0].company) in self._deposits else ""

    def _is_read(self, number: str) -> bool:
        """Vrai pour un rapport déjà lu par cette version, ou déjà demandé en vain cette nuit."""
        known = self._filings.get(number)
        return number in self.missed or (known is not None and known[0].reading == str(READING))

    def _read(self, deposit: Deposit) -> None:
        """Lit un rapport et retient ses chiffres, ou qu'il n'y en a aucun à prendre."""
        try:
            figures = _read_figures(deposit, self._contact)
        except (MissingFileError, ReportError) as error:
            # Retiré, ou mal écrit chez la SEC : le redemander chaque nuit n'y changerait rien. Un
            # fichier coupé en route, lui, est une panne.
            logger.warning("SEC, rapport %s : %s", deposit.number, error)
            figures = []
        except (DownloadError, ValueError) as error:
            self.missed[deposit.number] = str(error)
            return
        self.read += 1
        nothing = MissingFigure(
            str(deposit.cik), deposit.number, deposit.published.isoformat(), deposit.form
        )
        self._filings[deposit.number] = figures or [nothing]


def _read_figures(deposit: Deposit, contact: str) -> list[MissingFigure]:
    """Chiffres d'un rapport, aucun s'il n'en a pas ou ne dit pas de quelle société il parle."""
    content = download_figures(deposit, contact)
    if content is None:
        return []
    with content:
        issuer, amounts = read_american_figures(content)
    company = int(issuer) if issuer.isdecimal() else 0
    if not company:
        return []
    return [
        MissingFigure(
            str(company),
            deposit.number,
            deposit.published.isoformat(),
            deposit.form,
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
            "form": figure.form,
            "filed": figure.filed,
        }
        tags = company.setdefault("facts", {}).setdefault(figure.norm, {})
        units = tags.setdefault(figure.tag, {"units": {}})["units"]
        units.setdefault(figure.unit, []).append(row)


def _remove(company: dict[str, Any], number: str) -> None:
    """Retire de la page d'une société les chiffres d'un dépôt."""
    for tags in company.get("facts", {}).values():
        for found in tags.values():
            units = found["units"]
            for unit, rows in units.items():
                units[unit] = [row for row in rows if row["accn"] != number]
