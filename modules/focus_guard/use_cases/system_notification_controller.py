"""Port (interface) de coupure des notifications système pendant Deep Work."""

from __future__ import annotations

from typing import Protocol


class SystemNotificationController(Protocol):
    """Coupe/restaure les notifications Windows natives (pas seulement celles d'Iris)."""

    def suppress_all(self) -> None:
        """Coupe toutes les notifications système. Best-effort, jamais bloquant."""
        ...

    def restore(self) -> None:
        """Réactive les notifications si c'est Iris qui les a coupées, sinon ne fait rien.

        Vaut aussi pour une coupure restée d'un lancement précédent (arrêt brutal).
        """
        ...
