"""Échange avec Groq : une demande, une réponse JSON, en respectant ses pauses."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Iterable
from threading import Event
from typing import Any

import groq
from groq.types.chat import ChatCompletionMessageParam

from modules.article_reader.reading import Problem, ReadingError
from shared.ai_models import GROQ_TEXT_MODEL

logger = logging.getLogger(__name__)

_TIMEOUT_S = 45
# Raisonnement caché compris (voir `GROQ_MAX_RESPONSE_TOKENS` de Focus Guard).
_MAX_RESPONSE_TOKENS = 2000
# Groq indique combien de temps attendre. Au-delà, c'est la limite du jour.
_MAX_WAIT_S = 90.0
# Un autre module qui utilise l'IA au même moment prend parfois la place libérée.
_MAX_WAITS_PER_REQUEST = 8
_DEFAULT_WAIT_S = 30.0


def groq_client(api_key: str) -> groq.Groq:
    """Client Groq. Aucun nouvel essai automatique : il viderait la limite d'utilisation."""
    return groq.Groq(api_key=api_key, timeout=_TIMEOUT_S, max_retries=0)


class GroqSession:
    """Demandes liées à une même action de l'utilisateur. Bloquant : jamais sur le fil Qt."""

    def __init__(
        self, client: groq.Groq, cancelled: Event, on_pause: Callable[[int], None]
    ) -> None:
        """Prépare la session.

        Args:
            client: Client Groq.
            cancelled: Levé quand l'utilisateur ne veut plus de la réponse.
            on_pause: Reçoit la durée d'une pause demandée par Groq, puis 0 à la reprise.
        """
        self._client = client
        self._cancelled = cancelled
        self._on_pause = on_pause

    def ask(
        self,
        rules: str,
        messages: Iterable[ChatCompletionMessageParam],
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        """Envoie une demande et rend la réponse.

        Args:
            rules: Consignes.
            messages: Texte à lire, questions et réponses précédentes.
            schema: Forme attendue (voir `json_object`).

        Raises:
            ReadingError: Réponse impossible à obtenir, ou demande annulée.
        """
        is_second_try = False
        for _ in range(_MAX_WAITS_PER_REQUEST):
            if self._cancelled.is_set():
                raise ReadingError(Problem.CANCELLED)
            try:
                completion = self._client.chat.completions.create(
                    model=GROQ_TEXT_MODEL,
                    messages=[{"role": "system", "content": rules}, *messages],
                    max_completion_tokens=_MAX_RESPONSE_TOKENS,
                    reasoning_effort="low",
                    include_reasoning=False,
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": "lecture", "strict": True, "schema": schema},
                    },
                )
            except groq.RateLimitError as error:
                self._pause(_retry_after_s(error))
                continue
            except groq.BadRequestError as error:
                # L'IA rate parfois la forme demandée : la même demande passe ensuite.
                if is_second_try:
                    raise _problem(Problem.FAILED, error) from None
                is_second_try = True
                continue
            except (groq.AuthenticationError, groq.PermissionDeniedError) as error:
                raise _problem(Problem.NO_KEY, error) from None
            except groq.APIConnectionError as error:
                raise _problem(Problem.OFFLINE, error) from None
            except groq.GroqError as error:
                raise _problem(Problem.FAILED, error) from None
            return _parse_json(completion.choices[0].message.content if completion.choices else "")
        raise ReadingError(Problem.LIMIT_REACHED)

    def _pause(self, delay_s: float) -> None:
        if delay_s > _MAX_WAIT_S:
            raise ReadingError(Problem.LIMIT_REACHED)
        logger.info("Groq demande une pause de %d s.", math.ceil(delay_s))
        self._on_pause(math.ceil(delay_s))
        if self._cancelled.wait(delay_s):
            raise ReadingError(Problem.CANCELLED)
        self._on_pause(0)


def json_object(**properties: dict[str, Any]) -> dict[str, Any]:
    """Objet JSON dont toutes les clés sont obligatoires, comme Groq l'exige."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _problem(problem: Problem, error: groq.GroqError) -> ReadingError:
    # Le type seul : le message d'erreur de Groq peut réciter le texte envoyé.
    logger.warning("Appel Groq en échec : %s.", type(error).__name__)
    return ReadingError(problem)


def _retry_after_s(error: groq.RateLimitError) -> float:
    try:
        return max(1.0, float(error.response.headers.get("retry-after", _DEFAULT_WAIT_S)))
    except ValueError:
        return _DEFAULT_WAIT_S


def _parse_json(content: str | None) -> dict[str, Any]:
    try:
        answer = json.loads(content or "")
    except json.JSONDecodeError:
        answer = None
    if not isinstance(answer, dict):
        logger.warning("Réponse Groq hors format (%d caractères).", len(content or ""))
        raise ReadingError(Problem.FAILED)
    return answer
