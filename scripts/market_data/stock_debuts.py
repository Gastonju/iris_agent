"""Sociétés entrées en bourse aux États-Unis, d'après le registre des documents déposés à la SEC.

Une entrée en bourse laisse deux traces publiques à quelques jours d'écart : la demande de coter le
titre, puis le prospectus avec le prix définitif. Une société qui publiait déjà ses comptes avant
n'est pas nouvelle : elle vend seulement de nouvelles actions.
"""

from __future__ import annotations

import gzip
import re
import zlib
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta

from modules.portfolio.use_cases.measure_arrival import Debut
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import ARCHIVES, HOST, MAX_LIST_BYTES, Deposit, read_register
from scripts.market_data.web import download

_REGISTER_URL = f"{ARCHIVES}/full-index/{{year}}/QTR{{quarter}}/master.gz"
_MAX_REGISTER_BYTES = 200_000_000
_PROSPECTUSES = {"424B4", "424B1"}
_LISTING_REQUESTS = {"8-A12B"}
_REPORTS = {"10-K", "10-KT", "10-Q", "10-QT", "20-F", "20-FT", "40-F"}
_FORMS = _PROSPECTUSES | _LISTING_REQUESTS | _REPORTS
# « Jeune » en bourse : moins de deux ans.
_RECENT = timedelta(days=730)
# Il faut voir au moins un an avant : toute société cotée y a déposé un rapport.
_LOOK_BACK = _RECENT + timedelta(days=370)
# Le registre d'un trimestre tout neuf n'existe pas encore le premier jour.
_USUAL_DELAY = timedelta(days=3)
# Mesuré : presque toujours deux jours, deux mois au plus.
_BETWEEN_BOTH = timedelta(days=90)
# Une coquille vide, créée pour racheter une autre société. Son prospectus ne dit rien d'elle.
_SHELL = re.compile(r"acquisitions?\b|\bspac\b|\bblank check\b", re.I)
# 135 000 à 190 000 documents par trimestre le 26 décembre 2026. Rien, et le format a changé.
_FEWEST_REPORTING = 3_000


@dataclass(frozen=True)
class Registers:
    """Ce que le registre dit des sociétés.

    Attributes:
        debuts: Entrées en bourse de moins de deux ans, de la plus récente à la plus ancienne.
        reporting: Numéro de toutes celles qui publient leurs comptes, ou ont demandé à être cotées.
    """

    debuts: tuple[Debut, ...]
    reporting: frozenset[int]


@dataclass
class _Trail:
    """Documents d'une société, chacun à sa première date."""

    prospectus: Deposit | None = None
    asked: list[date] = field(default_factory=list)
    reported: date | None = None

    def follow(self, deposit: Deposit) -> None:
        """Ajoute un document de cette société."""
        if deposit.form in _LISTING_REQUESTS:
            self.asked.append(deposit.published)
        elif deposit.form in _REPORTS:
            self.reported = min(self.reported or deposit.published, deposit.published)
        elif self.prospectus is None or deposit.published < self.prospectus.published:
            self.prospectus = deposit


def read_registers(contact: str, today: date, report: SourceReport) -> Registers:
    """Lit trois ans de registres.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: Un registre n'a pas le format attendu.
    """
    trails: dict[int, _Trail] = defaultdict(_Trail)
    quarters = 0
    for text in _download(contact, today - _LOOK_BACK, today - _USUAL_DELAY):
        quarters += 1
        for deposit in read_register(text, _FORMS):
            trails[deposit.cik].follow(deposit)
    reporting = frozenset(cik for cik, trail in trails.items() if trail.reported or trail.asked)
    if len(reporting) < _FEWEST_REPORTING:
        raise ValueError(f"registre de {len(reporting)} sociétés seulement")
    debuts = sorted(
        (debut for trail in trails.values() if (debut := _debut(trail, today))),
        key=lambda debut: (debut.day, debut.company),
        reverse=True,
    )
    report.measure(quarters=quarters, reporting=len(reporting), debuts=len(debuts))
    return Registers(tuple(debuts), reporting)


def _debut(trail: _Trail, today: date) -> Debut | None:
    """Entrée en bourse d'une société, `None` si ses documents n'en racontent pas une."""
    prospectus = trail.prospectus
    if prospectus is None or _SHELL.search(prospectus.name):
        return None
    day = prospectus.published
    is_recent = today - _RECENT <= day <= today
    was_listed = trail.reported is not None and trail.reported < day
    has_asked = any(abs(asked - day) <= _BETWEEN_BOTH for asked in trail.asked)
    if not is_recent or was_listed or not has_asked:
        return None
    return Debut(str(prospectus.cik), day, prospectus.page)


def _download(contact: str, since: date, until: date) -> Iterator[str]:
    year, quarter = since.year, (since.month + 2) // 3
    while (year, quarter) <= (until.year, (until.month + 2) // 3):
        url = _REGISTER_URL.format(year=year, quarter=quarter)
        with download(url, HOST, MAX_LIST_BYTES, contact) as file:
            try:
                with gzip.open(file) as register:
                    content = register.read(_MAX_REGISTER_BYTES + 1)
            except (OSError, EOFError, zlib.error) as error:
                raise ValueError("registre de la SEC illisible") from error
        if len(content) > _MAX_REGISTER_BYTES:
            raise ValueError("registre de la SEC trop gros")
        yield content.decode("latin-1")
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
