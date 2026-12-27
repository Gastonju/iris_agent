"""Interroge une source de données en ligne, selon le « Model Context Protocol » par HTTPS.

Iris lui envoie la clé de la personne et ce qui désigne une société, rien d'autre. Il ne suit aucun
renvoi vers un autre site, à qui la clé partirait, et n'écrit ni l'adresse, ni la clé, ni la réponse
dans un log.

Deux générations du protocole coexistent (https://modelcontextprotocol.io/specification/2026-07-28).
Iris essaie la plus récente, puis se présente à l'ancienne façon.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Iterator, Mapping
from typing import Any, TypeVar

import httpx

from modules.portfolio.adapters.mcp_server import CAPABILITIES_KEY, MODERN_VERSION, VERSION_KEY
from modules.portfolio.entities.data_source import SourceProblem
from shared import web_file
from shared.web_address import split_address

logger = logging.getLogger(__name__)

_T = TypeVar("_T")
Row = dict[str, Any]

_FORMER_VERSION = "2025-11-25"
_TIMEOUT = httpx.Timeout(10.0, read=30.0)
# Durée totale d'une demande, même si la source répond petit à petit.
_DEADLINE_S = 45.0
_LARGEST_ANSWER = 2_000_000
_LONGEST_ADDRESS, _LONGEST_KEY = 300, 4_000
# Dans un chemin, un long mélange de lettres et de chiffres est presque toujours une clé :
# « /s/8f3a1c5e/mcp ». Un chemin ordinaire est fait de mots, parfois suivis d'une version.
_HIDDEN_KEY = re.compile(
    r"(?=[a-z]*\d[a-z]*\d)(?=\d*[a-z]\d*[a-z])[a-z\d]{8,}|[a-z\d]{30,}"
    r"|[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12}",
    re.IGNORECASE,
)
_MOST_PAGES = 10
_EVENTS = "text/event-stream"
_SESSION = "Mcp-Session-Id"
_KEY_REFUSED = (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN)
# Trop de demandes, ou plus de crédit sur ce compte.
_LIMIT_REACHED = (httpx.codes.TOO_MANY_REQUESTS, httpx.codes.PAYMENT_REQUIRED)


class SourceError(Exception):
    """La source n'a rien donné d'utilisable. Ne contient jamais la clé."""

    def __init__(self, problem: SourceProblem) -> None:
        """Garde la raison.

        Args:
            problem: Pourquoi.
        """
        super().__init__(problem.value)
        self.problem = problem


class _KeyRefused(Exception):
    """La source refuse la clé, présentée de cette façon."""


def clean_address(text: str) -> str:
    """Adresse d'une source, vide si elle ne convient pas.

    Args:
        text: Ce que la personne a tapé. Une clé écrite dans l'adresse est refusée : elle serait
            gardée dans un fichier au lieu du trousseau.
    """
    text = text.strip()
    parts = split_address(text)
    is_plain = not (parts.username or parts.password or parts.query or parts.fragment)
    is_plain = is_plain and not _HIDDEN_KEY.search(parts.path)
    if parts.scheme != "https" or not parts.hostname or not is_plain:
        return ""
    is_typed = text.isascii() and text.isprintable() and " " not in text
    return parts.geturl() if is_typed and len(text) <= _LONGEST_ADDRESS else ""


def list_tools(address: str, key: str) -> list[Any]:
    """Outils que la source présente, tels quels. Bloquant : jamais sur le fil Qt.

    Args:
        address: Son adresse, voir `clean_address`.
        key: Clé de la personne, vide si la source n'en demande pas.

    Raises:
        SourceError: Elle ne répond pas, refuse la clé, ou ne parle pas ce protocole.
    """
    return _with_key(address, key, _read_tools)


def call_tool(address: str, key: str, name: str, arguments: Mapping[str, Any]) -> str:
    """Emploie un outil, et rend sa réponse en texte. Bloquant : jamais sur le fil Qt.

    Args:
        address: Adresse de la source.
        key: Clé de la personne.
        name: L'outil.
        arguments: Ce qu'il demande.

    Raises:
        SourceError: Elle ne répond pas, refuse la clé, ou n'a rien donné.
    """
    question = {"name": name, "arguments": dict(arguments)}
    return _with_key(address, key, lambda talk: _read_text(talk.ask("tools/call", question)))


def _read_tools(talk: _Talk) -> list[Any]:
    found: list[Any] = []
    page: Row = {}
    for _ in range(_MOST_PAGES):
        answer = talk.ask("tools/list", page)
        rows = answer.get("tools")
        if not isinstance(rows, list):
            raise SourceError(SourceProblem.UNREADABLE)
        found += rows
        following = answer.get("nextCursor")
        if not isinstance(following, str) or not following:
            break
        page = {"cursor": following}
    return found


def _read_text(answer: Row) -> str:
    """Ses textes, bout à bout. Une image ou un fichier joint n'est pas lu."""
    rows = answer.get("content")
    texts = [
        row["text"]
        for row in (rows if isinstance(rows, list) else ())
        if isinstance(row, dict) and row.get("type") == "text" and isinstance(row.get("text"), str)
    ]
    if text := "\n".join(texts).strip():
        return text
    if structured := answer.get("structuredContent"):
        return json.dumps(structured, ensure_ascii=False)
    raise SourceError(SourceProblem.UNREADABLE)


def _with_key(address: str, key: str, work: Callable[[_Talk], _T]) -> _T:
    """Essaie les deux façons habituelles de présenter une clé, sur le même site."""
    if not address or not web_file.is_public(address):
        raise SourceError(SourceProblem.ADDRESS if not address else SourceProblem.OFFLINE)
    for introduction in _introductions(key):
        try:
            with _client() as client:
                return work(_Talk(client, address, introduction))
        except _KeyRefused:
            continue
        # `ValueError` : adresse ou réponse que `httpx` ne sait pas lire.
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
            logger.info("Source injoignable : %s.", type(error).__name__)
            raise SourceError(SourceProblem.OFFLINE) from None
    raise SourceError(SourceProblem.KEY)


def _introductions(key: str) -> Iterator[Mapping[str, str]]:
    if not key:
        yield {}
    elif key.isascii() and key.isprintable() and len(key) <= _LONGEST_KEY:
        yield {"Authorization": f"Bearer {key}"}
        yield {"X-API-KEY": key}


def _client() -> httpx.Client:
    # `httpx` ne suit aucun renvoi de lui-même.
    return httpx.Client(timeout=_TIMEOUT)


class _Talk:
    """Une conversation avec une source."""

    def __init__(self, client: httpx.Client, address: str, introduction: Mapping[str, str]) -> None:
        self._client, self._address = client, address
        self._headers = {
            "User-Agent": "Iris/1.0",
            "Accept": f"application/json, {_EVENTS}",
            **introduction,
        }
        self._count = 0
        self._is_modern = self._is_recent()
        if not self._is_modern:
            self._greet()

    def ask(self, method: str, params: Row) -> Row:
        """Pose une question, et rend sa réponse.

        Raises:
            SourceError: La source refuse la question, ou répond autre chose.
        """
        answer, _ = self._post(method, params)
        result = answer.get("result")
        # Une source peut demander autre chose à la personne : Iris ne le relaie pas.
        if not isinstance(result, dict) or result.get("resultType", "complete") != "complete":
            raise SourceError(SourceProblem.UNREADABLE)
        return result

    def _is_recent(self) -> bool:
        """Vrai si la source parle la dernière version. Cette question ne coûte jamais rien."""
        self._is_modern = True
        try:
            versions = self.ask("server/discover", {}).get("supportedVersions")
        except SourceError as error:
            if error.problem is SourceProblem.LIMIT:
                raise
            return False
        return isinstance(versions, list) and MODERN_VERSION in versions

    def _greet(self) -> None:
        """Se présente comme avant juillet 2026."""
        person = {"name": "iris", "title": "Iris", "version": "1.0"}
        about = {"protocolVersion": _FORMER_VERSION, "capabilities": {}, "clientInfo": person}
        answer, session = self._post("initialize", about)
        result = answer.get("result")
        version = result.get("protocolVersion") if isinstance(result, dict) else None
        if not isinstance(version, str) or not version.isascii() or not version.isprintable():
            raise SourceError(SourceProblem.UNREADABLE)
        self._headers["MCP-Protocol-Version"] = version
        if session:
            self._headers[_SESSION] = session
        self._post("notifications/initialized", {}, is_question=False)

    def _post(self, method: str, params: Row, *, is_question: bool = True) -> tuple[Row, str]:
        """Envoie un message. Rend la réponse, et la conversation que la source a ouverte."""
        message: Row = {"jsonrpc": "2.0", "method": method}
        headers = dict(self._headers)
        if self._is_modern:
            meta = {VERSION_KEY: MODERN_VERSION, CAPABILITIES_KEY: {}}
            params = {**params, "_meta": meta}
            headers |= {"MCP-Protocol-Version": MODERN_VERSION, "Mcp-Method": method}
            if "name" in params:
                headers["Mcp-Name"] = params["name"]
        if params:
            message["params"] = params
        if is_question:
            self._count += 1
            message["id"] = self._count
        with self._client.stream("POST", self._address, json=message, headers=headers) as answer:
            if answer.status_code in _KEY_REFUSED:
                raise _KeyRefused
            if answer.status_code in _LIMIT_REACHED:
                raise SourceError(SourceProblem.LIMIT)
            if not is_question:
                return {}, ""
            if answer.status_code != httpx.codes.OK:
                raise SourceError(SourceProblem.UNREADABLE)
            return _read_answer(answer, self._count), answer.headers.get(_SESSION, "")


def _read_answer(answer: httpx.Response, number: int) -> Row:
    """Lit la réponse à une question, seule ou au milieu d'un flux d'événements."""
    is_stream = answer.headers.get("Content-Type", "").startswith(_EVENTS)
    deadline = time.monotonic() + _DEADLINE_S
    data = b""
    for chunk in answer.iter_bytes():
        data += chunk
        if len(data) > _LARGEST_ANSWER or time.monotonic() > deadline:
            raise SourceError(SourceProblem.UNREADABLE)
        if is_stream:
            *events, data = data.replace(b"\r\n", b"\n").split(b"\n\n")
            for event in events:
                if (found := _parse(_data_of(event), number)) is not None:
                    return found
    found = _parse(_data_of(data) if is_stream else data, number)
    if found is None:
        raise SourceError(SourceProblem.UNREADABLE)
    return found


def _data_of(event: bytes) -> bytes:
    lines = (line for line in event.split(b"\n") if line.startswith(b"data:"))
    return b"\n".join(line[len(b"data:") :].strip() for line in lines)


def _parse(data: bytes, number: int) -> Row | None:
    """Le message, `None` s'il ne répond pas à cette question."""
    try:
        message = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return message if isinstance(message, dict) and message.get("id") == number else None
