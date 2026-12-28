"""Fait comprendre une demande par l'IA. Bloquant : jamais sur le fil Qt."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from modules.autonomous_actions.use_cases.understand import (
    MAX_CARDS,
    MAX_TOKENS,
    SCHEMA,
    question,
    rules_in,
)
from modules.autonomous_actions.use_cases.understand_answer import read_cards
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

    def read(self, request: str, drafts: Sequence[Action], now: datetime) -> tuple[Action, ...]:
        """Transforme une demande en fiches (voir `Interpreter`)."""
        if not request.strip():
            return tuple(drafts)
        # L'IA rend `MAX_CARDS` fiches au plus : au-delà, les plus anciennes seraient perdues.
        older, sent = drafts[:-MAX_CARDS], drafts[-MAX_CARDS:]
        rules, text = rules_in(self._language), question(request, sent, now)
        if not self._is_allowed():
            raise AiError(AiProblem.FAILED)
        # La réponse est courte et sa forme est donnée : réfléchir longtemps n'y ajoute rien.
        answer = self._ask(rules, text, SCHEMA, max_tokens=MAX_TOKENS, effort="low")
        cards = read_cards(answer, request, sent, now.date())
        return (*older, *cards) if cards else ()
