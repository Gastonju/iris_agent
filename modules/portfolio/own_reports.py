"""Rapports annuels officiels ouverts par la personne, pour les sociétés qu'Iris ne connaît pas.

Les comptes d'une société étrangère ne sont pas toujours libres d'être republiés. Mais toute société
cotée en Europe donne son rapport annuel dans un fichier que les programmes savent lire : la
personne l'ouvre, et Iris en fait une fiche. Rien ne quitte ce PC.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.own_reports_file import own_reports_file
from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.own_report import OwnAccounts, ReportProblem, has_official_file
from modules.portfolio.use_cases.add_report import ReportRefused, add_report, file_reports

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]
_LONGEST_NAME = 200


@dataclass(frozen=True)
class _Outcome:
    """Fin d'une lecture : les comptes, ou ce qui ne va pas."""

    isin: str
    found: OwnAccounts | ReportProblem


class OwnReports(QObject):
    """Ces rapports, lus un à la fois. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Émis par un autre fil.
    _read = Signal(object)

    def __init__(
        self,
        directory: Path | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Ne lit rien encore.

        Args:
            directory: Où garder leurs comptes (`<données d'Iris>/portfolio` par défaut).
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
        """
        super().__init__()
        self._file = own_reports_file(directory)
        self._run, self._today = run or _in_thread, today
        self._issuer_of: Callable[[str], str] = lambda _: ""
        self._known: dict[str, OwnAccounts] | None = None
        self._reading = ""
        self._problem: _Outcome | None = None
        self._asked: tuple[str, str, Path] | None = None
        self._read.connect(self._on_read)

    def use_issuers(self, issuer_of: Callable[[str], str]) -> None:
        """Donne de quoi reconnaître le rapport d'une société.

        Args:
            issuer_of: Code LEI officiel de la société d'un titre, vide s'il est inconnu.
        """
        self._issuer_of = issuer_of

    def is_possible(self, isin: str) -> bool:
        """Vrai si une société de ce pays publie un rapport qu'Iris sait lire.

        Args:
            isin: Code de son action.
        """
        return has_official_file(isin)

    def find(self, isin: str) -> OwnAccounts | None:
        """Comptes gardés d'une société, `None` si aucun rapport n'a été ouvert.

        Args:
            isin: Code de son action.
        """
        return self._all().get(isin)

    def years(self, isin: str) -> tuple[date, ...]:
        """Fin de chaque exercice connu, du plus récent au plus ancien.

        Args:
            isin: Code de son action.
        """
        own = self.find(isin)
        if own is None:
            return ()
        periods = file_reports(own.reports, self._today()).accounts.periods
        return tuple(period.end for period in periods)

    def is_reading(self, isin: str) -> bool:
        """Vrai pendant la lecture d'un rapport de cette société.

        Args:
            isin: Code de son action.
        """
        return self._reading == isin

    def problem(self, isin: str) -> str | None:
        """Pourquoi le dernier rapport de cette société n'a pas été gardé.

        Args:
            isin: Code de son action.

        Returns:
            L'un des `ReportProblem`, ou `None` si tout va bien.
        """
        if self._problem is None or self._problem.isin != isin:
            return None
        return str(self._problem.found)

    def add(self, isin: str, name: str, path: Path) -> None:
        """Lit un rapport, sans bloquer.

        Args:
            isin: Code de l'action.
            name: Nom de la société.
            path: Fichier choisi par la personne.
        """
        self._start(isin, name, path, is_sure=False)

    def add_doubtful(self) -> None:
        """Garde le dernier rapport refusé : la personne confirme que c'est la bonne société."""
        if self._asked is not None:
            self._start(*self._asked, is_sure=True)

    def _start(self, isin: str, name: str, path: Path, *, is_sure: bool) -> None:
        if self._reading:
            return
        self._reading, self._problem, self._asked = isin, None, (isin, name, path)
        known, issuer, today = self.find(isin), self._issuer_of(isin), self._today()

        def work() -> None:
            found: OwnAccounts | ReportProblem = ReportProblem.UNREADABLE
            try:
                with path.open("rb") as source:
                    accounts = read_report(source)
                company = OwnAccounts(isin, name[:_LONGEST_NAME], (accounts,), is_verified=False)
                found = add_report(known, company, issuer, today, is_sure=is_sure)
            except ReportRefused as error:
                found = error.problem
            except (ReportError, OSError) as error:
                logger.info("Rapport illisible : %s.", type(error).__name__)
            finally:
                # Même après une erreur imprévue : sinon la page attendrait pour toujours.
                self._read.emit(_Outcome(isin, found))

        self.changed.emit()
        self._run(work)

    def remove(self, isin: str) -> None:
        """Oublie les rapports d'une société.

        Args:
            isin: Code de son action.
        """
        self._save({code: own for code, own in self._all().items() if code != isin})
        self._problem = None
        self.changed.emit()

    def _all(self) -> dict[str, OwnAccounts]:
        if self._known is None:
            self._known = {own.isin: own for own in self._file.load()}
        return self._known

    def _save(self, known: dict[str, OwnAccounts]) -> bool:
        if not self._file.save(tuple(known.values())):
            return False
        self._known = known
        return True

    def _on_read(self, outcome: _Outcome) -> None:
        self._reading, found = "", outcome.found
        if isinstance(found, ReportProblem):
            self._problem = outcome
        elif not self._save({**self._all(), found.isin: found}):
            self._problem = _Outcome(found.isin, ReportProblem.NOT_SAVED)
        self.changed.emit()


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la fin d'une lecture.
    threading.Thread(target=work, name="iris-rapport", daemon=True).start()
