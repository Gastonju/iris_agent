"""Répond à une app reliée, selon le « Model Context Protocol » (https://modelcontextprotocol.io).

L'app, par exemple Claude Desktop, lance Iris et lui parle par l'entrée et la sortie du programme :
un message JSON par ligne. Iris n'ouvre aucun port et n'appelle jamais l'app : il répond.

Deux générations du protocole coexistent. Depuis juillet 2026, chaque demande porte sa version ;
avant, l'app se présentait une fois pour toutes. Iris comprend les deux.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, BinaryIO

logger = logging.getLogger(__name__)

MODERN_VERSION = "2026-07-28"
# De la plus récente à la plus ancienne.
_FORMER_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_LONGEST_MESSAGE = 200_000
_LONGEST_ARGUMENT = 200
# La liste des outils ne change qu'avec une nouvelle version d'Iris.
_KEPT_MS = 60 * 60 * 1000

_META = "io.modelcontextprotocol/"
VERSION_KEY, CAPABILITIES_KEY = f"{_META}protocolVersion", f"{_META}clientCapabilities"
_NOT_JSON, _NOT_A_REQUEST, _UNKNOWN_METHOD = -32700, -32600, -32601
_WRONG_PARAMETERS, _WRONG_VERSION = -32602, -32022

Row = dict[str, Any]


class ToolRefusal(Exception):
    """L'outil ne peut pas répondre. Son message est destiné à la personne."""


@dataclass(frozen=True)
class Tool:
    """Un outil offert à l'app reliée. Tous se contentent de lire.

    Attributes:
        name: Son nom, sans espace.
        title: Son nom pour la personne.
        description: Ce qu'il fait, et quand l'employer.
        arguments: Textes à donner, chacun avec son explication. Tous obligatoires.
        run: Répond, en texte. Lève `ToolRefusal` s'il ne peut pas.
    """

    name: str
    title: str
    description: str
    arguments: Mapping[str, str]
    run: Callable[[Mapping[str, str]], str] = field(repr=False)

    def describe(self) -> Row:
        """Sa présentation, telle que le protocole la demande."""
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": {
                "type": "object",
                "properties": {
                    name: {"type": "string", "description": meaning, "maxLength": _LONGEST_ARGUMENT}
                    for name, meaning in self.arguments.items()
                },
                "required": list(self.arguments),
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "openWorldHint": False,
            },
        }


class _Problem(Exception):
    """Demande impossible à traiter, avec le code que le protocole lui donne."""

    def __init__(self, code: int, message: str, data: Row | None = None) -> None:
        super().__init__(message)
        self.error: Row = {"code": code, "message": message}
        if data is not None:
            self.error["data"] = data


class McpServer:
    """Les outils d'Iris, et la façon de les demander."""

    def __init__(self, version: str, instructions: str, tools: Sequence[Tool]) -> None:
        """Prépare les réponses.

        Args:
            version: Version d'Iris.
            instructions: Ce que l'app doit savoir avant d'employer les outils.
            tools: Les outils.
        """
        self._identity = {"name": "iris", "title": "Iris", "version": version}
        self._instructions = instructions
        self._tools = {tool.name: tool for tool in tools}

    def serve(self, source: BinaryIO, sink: BinaryIO) -> None:
        """Répond jusqu'à ce que l'app ferme l'entrée.

        Args:
            source: D'où viennent les demandes.
            sink: Où écrire les réponses, et rien d'autre.
        """
        while line := source.readline(_LONGEST_MESSAGE + 1):
            if len(line) > _LONGEST_MESSAGE:
                _skip_line(source, line)
                answer: Row | None = _failed(None, _Problem(_NOT_A_REQUEST, "Message too long"))
            else:
                answer = self.answer(line)
            if answer is not None:
                # `ensure_ascii` : aucun retour à la ligne caché ne peut couper un message en deux.
                sink.write(json.dumps(answer).encode("ascii") + b"\n")
                sink.flush()

    def answer(self, line: bytes) -> Row | None:
        """Répond à un message.

        Args:
            line: Le message.

        Returns:
            La réponse, `None` si le message n'en attend pas.
        """
        if not line.strip():
            return None
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            return _failed(None, _Problem(_NOT_JSON, "Parse error"))
        if not isinstance(message, dict):
            return _failed(None, _Problem(_NOT_A_REQUEST, "Invalid request"))
        if "method" not in message or "id" not in message:
            # Une nouvelle, ou une réponse à une question qu'Iris ne pose jamais.
            return None
        number = message["id"]
        if isinstance(number, bool) or not isinstance(number, str | int):
            return _failed(None, _Problem(_NOT_A_REQUEST, "Invalid request"))
        try:
            return {"jsonrpc": "2.0", "id": number, "result": self._result(message)}
        except _Problem as problem:
            return _failed(number, problem)

    def _result(self, message: Row) -> Row:
        method, parameters = message["method"], message.get("params", {})
        if not isinstance(method, str) or not isinstance(parameters, dict):
            raise _Problem(_WRONG_PARAMETERS, "Invalid params")
        meta = parameters.get("_meta")
        is_modern = method == "server/discover" or (isinstance(meta, dict) and VERSION_KEY in meta)
        if is_modern:
            _check_version(meta)
        result = self._former_result(method, parameters) if not is_modern else None
        if result is None:
            result = self._common_result(method, parameters)
        if not is_modern:
            return result
        if method != "tools/call":
            result = {**result, "ttlMs": _KEPT_MS, "cacheScope": "private"}
        return {
            **result,
            "resultType": "complete",
            "_meta": {f"{_META}serverInfo": self._identity},
        }

    def _former_result(self, method: str, parameters: Row) -> Row | None:
        """Ce que seule l'ancienne génération demande."""
        if method == "ping":
            return {}
        if method != "initialize":
            return None
        wanted = parameters.get("protocolVersion")
        return {
            "protocolVersion": wanted if wanted in _FORMER_VERSIONS else _FORMER_VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": self._identity,
            "instructions": self._instructions,
        }

    def _common_result(self, method: str, parameters: Row) -> Row:
        if method == "server/discover":
            return {
                "supportedVersions": [MODERN_VERSION],
                "capabilities": {"tools": {}},
                "instructions": self._instructions,
            }
        if method == "tools/list":
            return {"tools": [tool.describe() for tool in self._tools.values()]}
        if method == "tools/call":
            return self._call(parameters.get("name"), parameters.get("arguments", {}))
        raise _Problem(_UNKNOWN_METHOD, "Method not found")

    def _call(self, name: object, arguments: object) -> Row:
        tool = self._tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise _Problem(_WRONG_PARAMETERS, "Unknown tool")
        if (
            not isinstance(arguments, dict)
            or set(arguments) != set(tool.arguments)
            or not all(
                isinstance(v, str) and len(v) <= _LONGEST_ARGUMENT for v in arguments.values()
            )
        ):
            raise _Problem(_WRONG_PARAMETERS, "Invalid arguments")
        try:
            text, is_error = tool.run(arguments), False
        except ToolRefusal as refusal:
            text, is_error = str(refusal), True
        except Exception as error:
            # L'app doit recevoir une réponse, et le programme continuer. Le type seul : le message
            # pourrait citer ce que contient le portefeuille.
            logger.error("Outil « %s » en échec : %s.", tool.name, type(error).__name__)
            text, is_error = "Iris failed to answer.", True
        return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _check_version(meta: object) -> None:
    """Refuse une demande de la nouvelle génération mal remplie, ou d'une version inconnue."""
    if not isinstance(meta, dict) or not isinstance(meta.get(VERSION_KEY), str):
        raise _Problem(_WRONG_PARAMETERS, "Missing protocol version")
    if meta[VERSION_KEY] != MODERN_VERSION:
        known = {"supported": [MODERN_VERSION, *_FORMER_VERSIONS], "requested": meta[VERSION_KEY]}
        raise _Problem(_WRONG_VERSION, "Unsupported protocol version", known)
    if not isinstance(meta.get(CAPABILITIES_KEY), dict):
        raise _Problem(_WRONG_PARAMETERS, "Missing client capabilities")


def _failed(number: str | int | None, problem: _Problem) -> Row:
    return {"jsonrpc": "2.0", "id": number, "error": problem.error}


def _skip_line(source: BinaryIO, start: bytes) -> None:
    """Lit la fin d'un message trop long, sans le garder."""
    while start and not start.endswith(b"\n"):
        start = source.readline(_LONGEST_MESSAGE)
