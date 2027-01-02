"""Demande à l'IA la prochaine réplique d'un appel. Bloquant : jamais sur le fil Qt."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from modules.autonomous_actions.use_cases.call_talk import (
    MAX_TOKENS,
    SCHEMA,
    Errand,
    Reply,
    Turn,
    question,
    read_reply,
    rules_in,
)
from shared.ask_ai import AiError, AiProblem, ask_ai

Ask = Callable[..., dict[str, Any]]


class AiTalker:
    """Une réplique, un appel à l'IA. Un objet par conversation."""

    def __init__(
        self,
        errand: Errand,
        language: str,
        told_in: str,
        is_allowed: Callable[[], bool],
        ask: Ask = ask_ai,
    ) -> None:
        """N'envoie rien encore.

        Args:
            errand: Pourquoi Iris appelle.
            language: Langue de l'appel (`fr` ou `en`).
            told_in: Langue d'Iris, pour ce que l'appel a donné.
            is_allowed: Dit si la personne accepte l'envoi à l'IA. Relu avant chaque réplique.
            ask: Accès à l'IA (Groq par défaut).
        """
        self._errand, self._rules = errand, rules_in(language, errand.owner, told_in)
        self._is_allowed, self._ask = is_allowed, ask

    def think(self, turns: Sequence[Turn]) -> Reply:
        """La prochaine réplique.

        Args:
            turns: Ce qui s'est dit.

        Raises:
            AiError: Pas de réponse utilisable, ou plus d'accord pour l'envoi.
        """
        if not self._is_allowed():
            raise AiError(AiProblem.FAILED)
        text = question(self._errand, turns)
        # Un silence s'entend : l'IA n'a pas le temps de réfléchir longtemps.
        answer = self._ask(self._rules, text, SCHEMA, max_tokens=MAX_TOKENS, effort="low")
        reply = read_reply(answer, turns)
        if reply is None:
            raise AiError(AiProblem.FAILED)
        return reply
