"""Méthodes d'analyse ajoutées par la personne, pour la fenêtre d'Iris.

Une méthode est un texte écrit par quelqu'un d'autre. Elle est ajoutée éteinte, s'autorise une par
une, et ne part à l'IA qu'avec la fiche publique d'une société : jamais avec le portefeuille.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.method_writer import apply_method
from modules.portfolio.adapters.plugin_file import PluginFile
from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.adapters.typed_json import plain
from modules.portfolio.entities.method import Method, MethodAnswer, MethodProblem
from modules.portfolio.use_cases.read_method import (
    LONGEST_TEXT,
    MethodRefused,
    method_key,
    read_method,
)
from shared.ask_ai import LANGUAGE_NAMES, AiError, AiProblem

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]
Apply = Callable[[Method, Sequence[str], str], MethodAnswer]

_FILE = "methods.json"
_MOST_METHODS = 30
# Un octet au plus par lettre en anglais, trois dans d'autres langues ; l'en-tête en plus.
_LARGEST_FILE = 4 * LONGEST_TEXT
_USUAL_NAME = "skill"


@dataclass(frozen=True)
class MethodReading:
    """La dernière lecture demandée.

    Attributes:
        method: Méthode employée.
        code: Société lue.
        answer: Ce qu'elle a donné, `None` tant que l'IA écrit ou si elle a échoué.
        problem: Pourquoi elle a échoué.
    """

    method: Method
    code: str
    answer: MethodAnswer | None = None
    problem: AiProblem | None = None


class Methods(QObject):
    """Les méthodes, et la lecture d'une société avec l'une d'elles. Tout depuis le fil Qt."""

    changed = Signal()
    # Une lecture finie, émise par un autre fil.
    _read = Signal(int, object)

    def __init__(
        self,
        directory: Path | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
        apply: Apply = apply_method,
    ) -> None:
        """Ne lit rien encore.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
            apply: Demande à l'IA de lire une fiche avec une méthode.
        """
        super().__init__()
        path = (directory or portfolio_dir()) / _FILE
        self._file: PluginFile[Method] = PluginFile(path, _from_row, lambda one: plain(asdict(one)))
        self._run, self._today, self._apply = run or _in_thread, today, apply
        self._known: tuple[Method, ...] | None = None
        self._turn = 0
        self.reading: MethodReading | None = None
        self._read.connect(self._on_read)

    @property
    def all(self) -> tuple[Method, ...]:
        """Toutes les méthodes, dans l'ordre alphabétique."""
        if self._known is None:
            self._known = self._file.load()
        return tuple(sorted(self._known, key=lambda one: one.name.casefold()))

    @property
    def allowed(self) -> tuple[Method, ...]:
        """Celles que la personne a autorisées."""
        return tuple(one for one in self.all if one.allowed_on is not None)

    def add(self, path: Path) -> MethodProblem | None:
        """Ajoute une méthode, sans l'autoriser. Son texte est copié : l'original peut changer.

        Args:
            path: Fichier choisi par la personne.

        Returns:
            Ce qui l'empêche, `None` si elle est ajoutée.
        """
        # Un dossier de plug-in donne à son fichier le nom « SKILL.md » : celui du dossier dit plus.
        name = path.parent.name if path.stem.casefold() == _USUAL_NAME else path.stem
        try:
            if path.stat().st_size > _LARGEST_FILE:
                return MethodProblem.TOO_LONG
            method = read_method(path.read_text(encoding="utf-8-sig"), name, self._today())
        except (OSError, UnicodeDecodeError):
            return MethodProblem.UNREADABLE
        except MethodRefused as refused:
            return refused.problem
        if any(one.key == method.key for one in self.all):
            return MethodProblem.ALREADY_THERE
        if len(self.all) >= _MOST_METHODS:
            return MethodProblem.TOO_MANY
        return None if self._save((*self.all, method)) else MethodProblem.NOT_SAVED

    def allow(self, key: str, granted: bool) -> None:
        """Autorise une méthode, ou lui retire cet accord.

        Args:
            key: La méthode.
            granted: Vrai pour l'autoriser.
        """
        day = self._today() if granted else None
        self._save(
            tuple(replace(one, allowed_on=day) if one.key == key else one for one in self.all)
        )

    def remove(self, key: str) -> None:
        """Efface une méthode, son accord compris.

        Args:
            key: La méthode.
        """
        self._save(tuple(one for one in self.all if one.key != key))

    def read(self, key: str, code: str, facts: Sequence[str], language: str) -> None:
        """Lit une société avec une méthode, sans bloquer. Le résultat arrive dans `reading`.

        Args:
            key: La méthode. Sans l'accord de la personne, rien ne part.
            code: La société.
            facts: Sa fiche en morceaux, le plus utile d'abord.
            language: Code de la langue de la réponse.
        """
        method = next((one for one in self.allowed if one.key == key), None)
        if method is None:
            return
        self._turn += 1
        turn, chosen = self._turn, MethodReading(method, code)
        self.reading = chosen
        name = LANGUAGE_NAMES.get(language, LANGUAGE_NAMES["fr"])
        self._run(lambda: self._work(turn, chosen, facts, name))
        self.changed.emit()

    def forget(self) -> None:
        """Oublie la dernière lecture. Une réponse encore en route sera ignorée."""
        self._turn += 1
        self.reading = None
        self.changed.emit()

    def _work(self, turn: int, chosen: MethodReading, facts: Sequence[str], language: str) -> None:
        done = replace(chosen, problem=AiProblem.FAILED)
        try:
            done = replace(chosen, answer=self._apply(chosen.method, facts, language))
        except AiError as error:
            done = replace(chosen, problem=error.problem)
        finally:
            self._read.emit(turn, done)

    def _on_read(self, turn: int, done: MethodReading) -> None:
        if turn == self._turn:
            self.reading = done
            self.changed.emit()

    def _save(self, methods: tuple[Method, ...]) -> bool:
        if not self._file.save(methods):
            return False
        self._known = methods
        self.changed.emit()
        return True


def _from_row(row: Any) -> Method:
    """Relit une méthode gardée. Un texte changé depuis perdrait son accord : il est refusé."""
    texts = {name: row[name] for name in ("key", "name", "description", "licence", "text")}
    if not all(isinstance(text, str) for text in texts.values()):
        raise ValueError("texte attendu")
    if len(texts["text"]) > LONGEST_TEXT or method_key(texts["text"]) != texts["key"]:
        raise ValueError("texte modifié")
    allowed_on = row["allowed_on"] and date.fromisoformat(row["allowed_on"])
    return Method(**texts, added_on=date.fromisoformat(row["added_on"]), allowed_on=allowed_on)


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-methode", daemon=True).start()
