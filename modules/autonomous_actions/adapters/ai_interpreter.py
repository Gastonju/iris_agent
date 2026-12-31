"""Fait comprendre une demande par l'IA. Bloquant : jamais sur le fil Qt."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from modules.autonomous_actions.use_cases.ports import Reading
from modules.autonomous_actions.use_cases.understand import (
    MAX_CARDS,
    MAX_TOKENS,
    SCHEMA,
    question,
    rules_in,
)
from modules.autonomous_actions.use_cases.understand_answer import read_answer
from shared.actions import Action
from shared.ask_ai import AiError, AiProblem, ask_ai

Ask = Callable[..., dict[str, Any]]


class AiInterpreter:
    """Une demande, un seul appel. Le quota est partagé : aucun nouvel essai après un échec."""

    def __init__(self, language: str, is_allowed: Callable[[], bool], ask: Ask = ask_ai) -> None:
        """N'envoie rien encore.

        Args:
            language: Code de la langue d'Iris (`fr` ou `en`).
            is_allowed: Dit si la personne accepte que ses demandes partent à l'IA. Relu juste
                avant chaque envoi : elle a pu changer d'avis entre-temps.
            ask: Accès à l'IA (Groq par défaut).
        """
        self._language = language
        self._is_allowed = is_allowed
        self._ask = ask

    def read(self, request: str, drafts: Sequence[Action], now: datetime) -> Reading:
        """Transforme une demande en fiches (voir `Interpreter`)."""
        if not request.strip():
            return Reading(tuple(drafts))
        # Davantage de fiches ne tiendrait pas dans la limite de Groq : les plus anciennes restent.
        older, sent = drafts[:-MAX_CARDS], drafts[-MAX_CARDS:]
        rules, text = rules_in(self._language), question(request, sent, now)
        if not self._is_allowed():
            raise AiError(AiProblem.FAILED)
        # La réponse est courte et sa forme est donnée : réfléchir longtemps n'y ajoute rien.
        answer = self._ask(rules, text, SCHEMA, max_tokens=MAX_TOKENS, effort="low")
        reading = read_answer(answer, request, sent, now.date())
        return replace(reading, drafts=(*older, *reading.drafts))
