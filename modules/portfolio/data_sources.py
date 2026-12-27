"""Sources de données que la personne branche elle-même, pour la fenêtre d'Iris.

Elle utilise son propre compte : Iris n'en fournit aucun et n'en a jamais besoin. Chaque outil d'une
source s'autorise un par un, refusé par défaut, et ne reçoit que le nom ou le code d'une société. Ce
qu'il répond est montré tel quel : Iris ne le vérifie pas, ne le garde pas, et n'en calcule rien.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.mcp_client import (
    SourceError,
    call_tool,
    clean_address,
    list_tools,
)
from modules.portfolio.adapters.plugin_file import PluginFile
from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.adapters.system_vault import SystemVault, Vault
from modules.portfolio.adapters.typed_json import plain
from modules.portfolio.entities.data_source import (
    CompanyCode,
    DataSource,
    SourceProblem,
    SourceTool,
)
from modules.portfolio.use_cases.choose_tools import choose_tools
from modules.portfolio.use_cases.clean_text import one_line
from modules.portfolio.use_cases.describe_answer import describe_answer
from shared.web_address import split_address

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]
ListTools = Callable[[str, str], list[Any]]
CallTool = Callable[[str, str, str, Mapping[str, Any]], str]

_FILE = "sources.json"
_MOST_SOURCES = 10
_LONGEST_QUESTION = 100


@dataclass(frozen=True)
class SourceReading:
    """La dernière question posée.

    Attributes:
        source: Site interrogé.
        tool: Ce qui lui a été demandé.
        sent: Ce qui lui a été envoyé, en plus de la clé.
        code: Société affichée à ce moment-là.
        answer: Sa réponse, `None` tant qu'elle n'est pas arrivée ou si elle a échoué.
        problem: Pourquoi elle a échoué.
    """

    source: str
    tool: str
    sent: str
    code: str
    answer: str | None = None
    problem: SourceProblem | None = None


class DataSources(QObject):
    """Les sources branchées, et la question posée à l'une d'elles. Tout depuis le fil Qt."""

    changed = Signal()
    # Une source présentée, et une réponse arrivée : d'un autre fil.
    _met = Signal(int, object, str)
    _answered = Signal(int, object)

    def __init__(
        self,
        directory: Path | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
        vault: Vault | None = None,
        list_tools: ListTools = list_tools,
        call_tool: CallTool = call_tool,
    ) -> None:
        """Ne lit rien encore, et ne contacte personne.

        Args:
            directory: Où garder leur liste (`<données d'Iris>/portfolio` par défaut).
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
            vault: Où ranger leurs clés (le trousseau du système par défaut).
            list_tools: Demande à une source ce qu'elle sait faire.
            call_tool: Pose une question à une source.
        """
        super().__init__()
        path = (directory or portfolio_dir()) / _FILE
        self._file: PluginFile[DataSource] = PluginFile(
            path, _from_row, lambda one: plain(asdict(one))
        )
        self._run, self._today = run or _in_thread, today
        self._vault = vault or SystemVault()
        self._list_tools, self._call_tool = list_tools, call_tool
        self._known: tuple[DataSource, ...] | None = None
        self._meeting = self._turn = 0
        self.is_connecting = False
        self.problem: SourceProblem | None = None
        self.reading: SourceReading | None = None
        self._met.connect(self._on_met)
        self._answered.connect(self._on_answered)

    @property
    def all(self) -> tuple[DataSource, ...]:
        """Toutes les sources, dans l'ordre alphabétique."""
        if self._known is None:
            self._known = self._file.load()
        return tuple(sorted(self._known, key=lambda one: one.name))

    @property
    def allowed(self) -> tuple[tuple[DataSource, SourceTool], ...]:
        """Chaque outil que la personne a autorisé, avec sa source."""
        return tuple(
            (source, tool) for source in self.all for tool in source.tools if tool.allowed_on
        )

    def add(self, address: str, key: str) -> None:
        """Se présente à une source, sans bloquer. Elle n'est gardée que si elle répond bien.

        Ses outils arrivent tous éteints, même si elle était déjà branchée.

        Args:
            address: Son adresse, telle que la personne l'a tapée.
            key: Clé de son compte, vide s'il n'en faut pas.
        """
        if self.is_connecting:
            return
        clean, key = clean_address(address), key.strip()
        if not clean:
            self._refuse(SourceProblem.ADDRESS)
            return
        if len([one for one in self.all if one.address != clean]) >= _MOST_SOURCES:
            self._refuse(SourceProblem.TOO_MANY)
            return
        self._meeting += 1
        meeting = self._meeting
        self.is_connecting, self.problem = True, None
        self._run(lambda: self._meet(meeting, clean, key))
        self.changed.emit()

    def allow(self, key: str, tool: str, granted: bool) -> None:
        """Autorise un outil, ou lui retire cet accord.

        Args:
            key: La source.
            tool: L'outil.
            granted: Vrai pour l'autoriser.
        """
        day = self._today() if granted else None
        self._save(
            tuple(
                replace(
                    one,
                    tools=tuple(
                        replace(known, allowed_on=day) if known.name == tool else known
                        for known in one.tools
                    ),
                )
                if one.key == key
                else one
                for one in self.all
            )
        )

    def remove(self, key: str) -> None:
        """Débranche une source : sa clé quitte le trousseau, et ses accords sont oubliés.

        Args:
            key: La source.
        """
        if self._save(tuple(one for one in self.all if one.key != key)):
            self._vault.delete(_secret_name(key))

    def ask(self, key: str, tool: str, sent: str, code: str) -> None:
        """Pose une question sur une société, sans bloquer. La réponse arrive dans `reading`.

        Args:
            key: La source.
            tool: L'outil. Sans l'accord de la personne, rien ne part.
            sent: Ce qui désigne la société. C'est tout ce que la source reçoit, avec la clé.
            code: La société, pour savoir où montrer la réponse.
        """
        sent = one_line(sent, _LONGEST_QUESTION)
        found = next(
            ((one, known) for one, known in self.allowed if (one.key, known.name) == (key, tool)),
            None,
        )
        if found is None or not sent:
            return
        source, chosen = found
        self._turn += 1
        turn = self._turn
        reading = SourceReading(source.name, chosen.title, sent, code)
        self.reading = reading
        self._run(lambda: self._work(turn, source, chosen, reading))
        self.changed.emit()

    def forget(self) -> None:
        """Oublie la dernière réponse. Une réponse encore en route sera ignorée."""
        self._turn += 1
        self.reading = None
        self.changed.emit()

    def _refuse(self, problem: SourceProblem) -> None:
        self.problem = problem
        self.changed.emit()

    def _meet(self, meeting: int, address: str, key: str) -> None:
        found: DataSource | SourceProblem = SourceProblem.UNREADABLE
        try:
            tools = choose_tools(self._list_tools(address, key))
            name = split_address(address).hostname or address
            found = DataSource(source_key(address), address, name, tools, self._today())
            if not tools:
                found = SourceProblem.NOTHING_USABLE
        except SourceError as error:
            found = error.problem
        finally:
            self._met.emit(meeting, found, key)

    def _on_met(self, meeting: int, found: DataSource | SourceProblem, key: str) -> None:
        if meeting != self._meeting:
            return
        self.is_connecting = False
        self.problem = found if isinstance(found, SourceProblem) else self._keep(found, key)
        self.changed.emit()

    def _keep(self, source: DataSource, key: str) -> SourceProblem | None:
        others = tuple(one for one in self.all if one.key != source.key)
        name = _secret_name(source.key)
        if not key:
            self._vault.delete(name)
        elif not self._vault.write(name, key):
            return SourceProblem.NOT_SAVED
        return None if self._save((*others, source)) else SourceProblem.NOT_SAVED

    def _work(self, turn: int, source: DataSource, tool: SourceTool, asked: SourceReading) -> None:
        done = replace(asked, problem=SourceProblem.UNREADABLE)
        try:
            key = self._vault.read(_secret_name(source.key)) or ""
            arguments = {**tool.fixed, tool.argument: asked.sent}
            text = describe_answer(self._call_tool(source.address, key, tool.name, arguments))
            if text:
                done = replace(asked, answer=text)
        except SourceError as error:
            done = replace(asked, problem=error.problem)
        finally:
            self._answered.emit(turn, done)

    def _on_answered(self, turn: int, done: SourceReading) -> None:
        if turn == self._turn:
            self.reading = done
            self.changed.emit()

    def _save(self, sources: tuple[DataSource, ...]) -> bool:
        if not self._file.save(sources):
            return False
        self._known = sources
        self.changed.emit()
        return True


def source_key(address: str) -> str:
    """Empreinte d'une source : la même adresse est la même source.

    Args:
        address: Son adresse, voir `clean_address`.
    """
    return hashlib.sha256(address.encode()).hexdigest()[:16]


def _secret_name(key: str) -> str:
    return f"portfolio_source_{key}"


def _from_row(row: Any) -> DataSource:
    """Relit une source gardée. Une adresse changée depuis recevrait la clé : elle est refusée."""
    address = clean_address(row["address"])
    if not address or source_key(address) != row["key"]:
        raise ValueError("adresse modifiée")
    tools = tuple(map(_read_tool, row["tools"]))
    name = split_address(address).hostname or address
    return DataSource(row["key"], address, name, tools, date.fromisoformat(row["added_on"]))


def _read_tool(row: Any) -> SourceTool:
    texts = {name: row[name] for name in ("name", "title", "description", "argument")}
    if not all(isinstance(text, str) for text in texts.values()):
        raise ValueError("texte attendu")
    allowed_on = row["allowed_on"] and date.fromisoformat(row["allowed_on"])
    return SourceTool(
        **texts, wants=CompanyCode(row["wants"]), fixed=dict(row["fixed"]), allowed_on=allowed_on
    )


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-source", daemon=True).start()
