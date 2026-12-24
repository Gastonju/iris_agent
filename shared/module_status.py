"""État d'un module en arrière-plan, compris par le module comme par la fenêtre d'Iris."""

from __future__ import annotations

from enum import StrEnum


class ModuleStatus(StrEnum):
    """Ce que fait le module en ce moment."""

    PAUSED = "paused"
    STARTING = "starting"
    RUNNING = "running"
    # Allumé par l'utilisateur, mais il lui manque quelque chose pour fonctionner.
    UNAVAILABLE = "unavailable"
