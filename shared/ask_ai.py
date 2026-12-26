"""Une demande à l'IA (Groq), une réponse JSON. Bloquant : jamais sur le fil Qt.

À n'appeler qu'après avoir vérifié l'accord de l'utilisateur (`ConsentManager`).
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

import groq
from groq.types.chat import ChatCompletionContentPartParam

from shared.ai_client import connect_to_ai
from shared.ai_models import GROQ_TEXT_MODEL, GROQ_VISION_MODEL

logger = logging.getLogger(__name__)

_TIMEOUT_S = 30

# Langues d'Iris, telles qu'une consigne en français les nomme.
LANGUAGE_NAMES = {"fr": "français", "en": "anglais"}

# Ce que l'IA réfléchit avant d'écrire. Pris sur la longueur maximale de sa réponse.
Effort = Literal["low", "medium"]


class AiProblem(StrEnum):
    """Pourquoi l'IA n'a pas répondu."""

    NO_KEY = "no_key"
    OFFLINE = "offline"
    LIMIT_REACHED = "limit_reached"
    FAILED = "failed"


# Textes sources en français, à traduire avec `tr()`.
PROBLEM_MESSAGES = {
    AiProblem.NO_KEY: "Iris n'a pas accès à l'IA : la clé Groq manque ou n'est plus valable.",
    AiProblem.OFFLINE: "Iris n'arrive pas à joindre l'IA. Vérifie ta connexion.",
    AiProblem.LIMIT_REACHED: "La limite d'utilisation de l'IA est atteinte. Réessaie plus tard.",
    AiProblem.FAILED: "L'IA n'a pas donné de réponse utilisable. Réessaie.",
}


class AiError(Exception):
    """L'IA n'a pas donné de réponse utilisable."""

    def __init__(self, problem: AiProblem, retry_after_s: float | None = None) -> None:
        """Garde la raison, jamais le texte envoyé.

        Args:
            problem: Raison de l'échec.
            retry_after_s: Attente demandée par l'IA quand sa limite est atteinte.
        """
        super().__init__(problem.value)
        self.problem = problem
        self.retry_after_s = retry_after_s


def ask_ai(
    rules: str,
    text: str,
    schema: dict[str, Any],
    *,
    max_tokens: int,
    pictures: Sequence[bytes] = (),
    effort: Effort = "medium",
) -> dict[str, Any]:
    """Envoie `text` à l'IA et rend sa réponse.

    Args:
        rules: Consignes.
        text: Texte de l'utilisateur, à traiter comme une donnée.
        schema: Forme JSON attendue (voir `json_object`).
        max_tokens: Longueur maximale de la réponse, raisonnement caché compris.
        pictures: Images JPEG à regarder avec le texte, `MAX_PICTURES` au plus.
        effort: Réflexion avant d'écrire. « low » pour une longue réponse, qui n'aurait plus de
            place sinon.

    Raises:
        AiError: Pas d'accès à l'IA, pas de réseau, limite atteinte ou réponse illisible.
    """
    connection = connect_to_ai(_TIMEOUT_S)
    if connection is None:
        raise AiError(AiProblem.NO_KEY)
    try:
        with connection as client:
            completion = client.chat.completions.create(
                model=GROQ_VISION_MODEL if pictures else GROQ_TEXT_MODEL,
                messages=[
                    {"role": "system", "content": rules},
                    {"role": "user", "content": _with_pictures(text, pictures)},
                ],
                max_completion_tokens=max_tokens,
                # Le modèle qui voit ne sait pas réfléchir en restant dans la forme demandée.
                reasoning_effort="none" if pictures else effort,
                include_reasoning=False,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "reponse", "strict": True, "schema": schema},
                },
            )
    except groq.RateLimitError as error:
        failure = _failure(AiProblem.LIMIT_REACHED, error)
        failure.retry_after_s = _retry_after_s(error)
        raise failure from None
    except (groq.AuthenticationError, groq.PermissionDeniedError) as error:
        raise _failure(AiProblem.NO_KEY, error) from None
    except groq.APIConnectionError as error:
        raise _failure(AiProblem.OFFLINE, error) from None
    except groq.GroqError as error:
        raise _failure(AiProblem.FAILED, error) from None
    return _parse(completion.choices[0].message.content if completion.choices else None)


def json_object(**properties: dict[str, Any]) -> dict[str, Any]:
    """Objet JSON dont toutes les clés sont obligatoires, comme Groq l'exige."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _with_pictures(
    text: str, pictures: Sequence[bytes]
) -> str | list[ChatCompletionContentPartParam]:
    if not pictures:
        return text
    parts: list[ChatCompletionContentPartParam] = [{"type": "text", "text": text}]
    for picture in pictures:
        address = f"data:image/jpeg;base64,{base64.b64encode(picture).decode('ascii')}"
        parts.append({"type": "image_url", "image_url": {"url": address}})
    return parts


def _failure(problem: AiProblem, error: groq.GroqError) -> AiError:
    # Le type seul : le message d'erreur de Groq peut réciter le texte envoyé.
    logger.warning("Appel à l'IA en échec : %s.", type(error).__name__)
    return AiError(problem)


def _retry_after_s(error: groq.RateLimitError) -> float | None:
    try:
        return float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _parse(content: str | None) -> dict[str, Any]:
    try:
        answer = json.loads(content or "")
    except json.JSONDecodeError:
        answer = None
    if not isinstance(answer, dict):
        logger.warning("Réponse de l'IA illisible (%d caractères).", len(content or ""))
        raise AiError(AiProblem.FAILED)
    return answer
