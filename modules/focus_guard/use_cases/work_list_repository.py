"""Port (interface) de persistance de ce que l'utilisateur a déclaré être du travail."""

from __future__ import annotations

from typing import Protocol


class WorkListRepository(Protocol):
    """Mémorise les pages et applis marquées « C'est du travail » (voir `detector.work_key`).

    Séparé du cache de verdicts IA : c'est une décision de l'utilisateur, que
    « Vider le cache » ne doit pas effacer.
    """

    def load(self) -> set[str]:
        """Toutes les clés enregistrées."""
        ...

    def add(self, key: str) -> None:
        """Enregistre une clé (sans effet si elle l'est déjà)."""
        ...

    def remove(self, key: str) -> None:
        """Oublie une clé (sans effet si elle est absente)."""
        ...
