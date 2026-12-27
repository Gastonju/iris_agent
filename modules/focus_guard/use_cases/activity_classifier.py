"""Port (interface) de classification IA d'une activité ambiguë (niveau 2).

`ClassifyActivity` dépend de ce `Protocol`, jamais directement du SDK Groq
(Dependency Inversion) — voir `adapters/groq_activity_classifier.py`.
"""

from __future__ import annotations

from typing import Protocol


class ActivityClassifier(Protocol):
    """Port d'arbitrage IA pour une fenêtre `UNKNOWN` (niveau 1 insuffisant)."""

    def is_distracting(self, context: str) -> bool | None:
        """Tranche si l'activité décrite par `context` est distrayante.

        Args:
            context: Contexte textuel (process, titre de fenêtre, tâche en
                cours) — jamais une image (classification texte, pas vision,
                voir `adapters/groq_activity_classifier.py`).

        Returns:
            `True`/`False` si l'IA a pu trancher, `None` sinon (réponse trop
            longue à venir ou hors format attendu) — l'appelant décide alors du
            repli (fail-open).

        Raises:
            AiError: L'IA n'a rien reçu ou rien voulu faire : pas de réseau, ou
                limite atteinte (`shared/ask_ai.py`).
        """
        ...
