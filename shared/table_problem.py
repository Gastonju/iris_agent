"""Pourquoi un fichier exporté par une banque ou un courtier ne donne rien."""

from __future__ import annotations

from enum import StrEnum


class FileProblem(StrEnum):
    """Pourquoi un fichier ne donne rien."""

    UNSUPPORTED = "unsupported"
    TOO_BIG = "too_big"
    TOO_LONG = "too_long"
    PROTECTED = "protected"
    UNREADABLE = "unreadable"
    # Le programme qui lit les PDF a disparu : le fichier, lui, est peut-être bon.
    NO_READER = "no_reader"
    # Le tableau est lu, mais rien de ce que le module y cherche ne s'y trouve.
    NOTHING_FOUND = "nothing_found"


class TableFileError(Exception):
    """Le fichier n'a pas pu être lu."""

    def __init__(self, problem: FileProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem
