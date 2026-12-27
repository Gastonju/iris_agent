"""Lit une méthode d'analyse : un texte de consignes, au format « SKILL.md » des plug-ins de Claude.

Seul ce texte est lu. Les scripts, modèles et adresses qu'il cite ne sont ni ouverts, ni suivis.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from datetime import date

from modules.portfolio.entities.method import Method, MethodProblem
from modules.portfolio.use_cases.clean_text import one_line, without_hidden

# L'IA gratuite accepte 8 000 jetons par minute, réponse comprise. Au-delà, la fiche n'aurait plus
# assez de place (mesuré sur 79 méthodes : 3,9 caractères par jeton au moins).
LONGEST_TEXT = 14_000
_LONGEST_FIELD = 300
_SHORTEST_TEXT = 40
_FENCE = "---"
_FIELD = re.compile(r"([A-Za-z][\w-]*):\s*(.*)")
_BLOCK_MARKS = ("", "|", ">", "|-", ">-", "|+", ">+")


class MethodRefused(ValueError):
    """Ce texte n'est pas une méthode utilisable."""

    def __init__(self, problem: MethodProblem) -> None:
        """Garde la raison.

        Args:
            problem: Pourquoi.
        """
        super().__init__(problem.value)
        self.problem = problem


def read_method(text: str, file_name: str, today: date) -> Method:
    """Range une méthode. Elle n'est pas encore autorisée.

    Args:
        text: Contenu du fichier.
        file_name: Nom à lui donner si elle n'en a pas.
        today: Date du jour.

    Raises:
        MethodRefused: Elle est vide ou trop longue.
    """
    fields, body = _split(without_hidden(text))
    if len(body) < _SHORTEST_TEXT:
        raise MethodRefused(MethodProblem.EMPTY)
    if len(body) > LONGEST_TEXT:
        raise MethodRefused(MethodProblem.TOO_LONG)
    return Method(
        key=method_key(body),
        name=fields.get("name") or one_line(file_name, _LONGEST_FIELD),
        description=fields.get("description", ""),
        licence=fields.get("license", ""),
        text=body,
        added_on=today,
    )


def method_key(text: str) -> str:
    """Empreinte d'une méthode : deux textes identiques sont la même méthode.

    Args:
        text: Ses consignes.
    """
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _split(text: str) -> tuple[dict[str, str], str]:
    """Sépare l'en-tête et les consignes. Sans en-tête, tout est consigne."""
    lines = text.strip().split("\n")
    if lines[0].strip() != _FENCE:
        return {}, text.strip()
    end = next((n for n, line in enumerate(lines[1:], 1) if line.strip() == _FENCE), None)
    if end is None:
        return {}, text.strip()
    return _read_fields(lines[1:end]), "\n".join(lines[end + 1 :]).strip()


def _read_fields(lines: Iterable[str]) -> dict[str, str]:
    """Lit « nom: valeur », la valeur pouvant continuer sur des lignes décalées.

    Un vrai lecteur YAML saurait aussi construire des objets : ces trois textes n'en ont pas besoin.
    """
    found: dict[str, list[str]] = {}
    current: list[str] = []
    for line in lines:
        if match := _FIELD.fullmatch(line):
            value = match[2].strip()
            current = [] if value in _BLOCK_MARKS else [value]
            found[match[1].lower()] = current
        elif line.startswith((" ", "\t")):
            current.append(line.strip())
    return {
        name: one_line(" ".join(parts).strip("\"'"), _LONGEST_FIELD)
        for name, parts in found.items()
    }
