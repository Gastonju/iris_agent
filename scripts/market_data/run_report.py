"""Compte rendu de la nuit : ce que chaque source a donné, refusé ou manqué, et à quel coût."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from scripts.market_data.web import Usage


class Status(StrEnum):
    """Issue de la lecture d'une source."""

    SUCCESS = "success"
    PARTIAL = "partial_success"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class SourceReport:
    """Ce qu'une source a donné.

    Attributes:
        coverage: Mesures, comme le nombre de sociétés attendues et lues.
        problems: Ce qui a manqué. Un seul suffit pour que la source ne soit pas complète.
        rejected: Sociétés dont les données ont été refusées, avec la raison. C'est le résultat
            normal d'un contrôle, pas une panne.
        absent: Sociétés attendues sans donnée, rangées par ce qui leur manque.
    """

    coverage: dict[str, int | float | str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    absent: dict[str, list[str]] = field(default_factory=dict)
    _stopped: Status | None = None

    @property
    def status(self) -> Status:
        """État de la source."""
        if self._stopped:
            return self._stopped
        return Status.PARTIAL if self.problems else Status.SUCCESS

    def measure(self, **values: int | float | str) -> None:
        """Note des mesures."""
        self.coverage.update(values)

    def miss(self, problem: str) -> None:
        """Note un manque : le reste de la source est utilisable."""
        self.problems.append(problem)

    def reject(self, company: str, reason: str) -> None:
        """Note une société dont les données ne passent pas le contrôle."""
        self.rejected[company] = reason

    def fail(self, reason: str) -> None:
        """Note une panne : rien de neuf ce soir, les données d'avant restent en ligne."""
        self._stopped = Status.FAILED
        self.problems.append(reason)

    def skip(self, reason: str) -> None:
        """Note une source laissée de côté, parce qu'une autre dont elle dépend a manqué."""
        self._stopped = Status.SKIPPED
        self.problems.append(reason)

    def summary(self) -> dict[str, Any]:
        """L'essentiel, sans la liste des sociétés refusées ou absentes."""
        return {
            "status": self.status,
            "problems": self.problems,
            "coverage": self.coverage | {"rejected": len(self.rejected)},
        }


def overall_status(reports: Mapping[str, SourceReport]) -> Status:
    """État de la nuit entière.

    Args:
        reports: Compte rendu de chaque source.
    """
    states = {report.status for report in reports.values()}
    if states <= {Status.SUCCESS}:
        return Status.SUCCESS
    return Status.PARTIAL if states & {Status.SUCCESS, Status.PARTIAL} else Status.FAILED


def quality_report(
    generation: str,
    reports: Mapping[str, SourceReport],
    usage: Mapping[str, Usage],
    seconds: float,
    generated_bytes: int,
) -> dict[str, Any]:
    """Rapport de qualité complet, lisible par un programme.

    Args:
        generation: Nom de cette édition des données.
        reports: Compte rendu de chaque source.
        usage: Demandes et octets reçus, par site.
        seconds: Durée de la préparation.
        generated_bytes: Taille totale des fichiers préparés.
    """
    return {
        "generation": generation,
        "status": overall_status(reports),
        "sources": {
            name: report.summary() | {"rejected": report.rejected, "absent": report.absent}
            for name, report in sorted(reports.items())
        },
        "resources": {
            "seconds": round(seconds),
            "requests": {host: used.requests for host, used in sorted(usage.items())},
            "downloaded_bytes": {host: used.bytes for host, used in sorted(usage.items())},
            "generated_bytes": generated_bytes,
            "monthly_cost_eur": 0,
        },
    }


def as_table(reports: Mapping[str, SourceReport]) -> str:
    """Tableau Markdown, pour la page de l'exécution sur GitHub."""
    lines = ["| Source | État | Mesures | Manques |", "|---|---|---|---|"]
    for name, report in reports.items():
        summary = report.summary()
        measures = ", ".join(f"{key} {value}" for key, value in summary["coverage"].items())
        lines.append(f"| {name} | {report.status} | {measures} | {' ; '.join(report.problems)} |")
    return "\n".join(lines) + "\n"
