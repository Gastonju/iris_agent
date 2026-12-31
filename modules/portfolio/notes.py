"""Pourquoi la personne a chacun de ses titres, pour la fenêtre d'Iris.

Elle l'écrit le jour de l'achat, et le relit plus tard : c'est la seule façon de savoir si sa raison
tenait. Ces phrases sont chiffrées sur son PC. Rien ne les envoie, ni à une IA, ni à Claude.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Collection
from dataclasses import replace
from datetime import date, datetime

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.holdings_file import NotesFile
from modules.portfolio.entities.note import LONGEST_NOTE, Note
from shared.clean_text import one_line
from shared.security.sealed_file import LockedFile

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]


class Notes(QObject):
    """Ces raisons, une par titre au plus. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Émis par un autre fil.
    _opened = Signal(object)

    def __init__(
        self,
        file: NotesFile | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            file: Où elles sont gardées.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
        """
        super().__init__()
        self._file, self._run, self._today = file or NotesFile(), run or _in_thread, today
        self._known: dict[str, Note] | None = None
        self._is_opening = False
        self.is_unreadable = False
        self._opened.connect(self._on_opened)

    def open(self) -> None:
        """Les lit une fois, sans bloquer. Un fichier qui ne s'est pas ouvert est réessayé."""
        if self._known is None and not self._is_opening:
            self._is_opening = True
            self._run(self._load)

    def find(self, isin: str) -> Note | None:
        """La raison écrite pour un titre.

        Args:
            isin: Son code.
        """
        return (self._known or {}).get(isin)

    def write(self, isin: str, why: str, doubt: str) -> bool:
        """Enregistre une raison, ou la corrige. Deux textes vides l'effacent.

        Args:
            isin: Code du titre.
            why: Pourquoi la personne l'a.
            doubt: Ce qui la ferait changer d'avis.

        Returns:
            Faux si le PC a refusé : rien n'a changé.
        """
        if self.is_unreadable:
            # Un autre programme ne le tenait peut-être qu'un instant.
            self._load()
        why, doubt = one_line(why, LONGEST_NOTE), one_line(doubt, LONGEST_NOTE)
        known, today = self.find(isin), self._today()
        others = {code: note for code, note in (self._known or {}).items() if code != isin}
        if not why and not doubt:
            return self._save(others)
        written_on = known.written_on if known else today
        return self._save({**others, isin: Note(isin, why, doubt, written_on, today)})

    def confirm(self, isin: str) -> bool:
        """Retient que la personne l'a relue aujourd'hui, et qu'elle la trouve toujours vraie.

        Args:
            isin: Code du titre.

        Returns:
            Faux si le PC a refusé, ou si rien n'est écrit pour ce titre.
        """
        known = self.find(isin)
        if known is None:
            return False
        return self._save({**(self._known or {}), isin: replace(known, checked_on=self._today())})

    def forget(self, isins: Collection[str]) -> None:
        """Oublie les raisons des titres que la personne vient de retirer.

        Args:
            isins: Leurs codes.
        """
        kept = {code: note for code, note in (self._known or {}).items() if code not in isins}
        if self._known is not None and len(kept) < len(self._known):
            self._save(kept)

    def _save(self, notes: dict[str, Note]) -> bool:
        if self._known is None and not self.is_unreadable:
            return False
        try:
            if self.is_unreadable:
                # Jamais effacé : sa clé peut revenir.
                self._file.set_aside(datetime.now())
            self._file.save(tuple(notes.values()))
        except LockedFile:
            logger.warning("Les raisons n'ont pas pu être enregistrées.")
            return False
        self._known, self.is_unreadable = notes, False
        self.changed.emit()
        return True

    def _load(self) -> None:
        found: tuple[Note, ...] | None = None
        try:
            found = self._file.load()
        except LockedFile:
            logger.warning("Les raisons écrites ne peuvent pas être ouvertes.")
        finally:
            self._opened.emit(found)

    def _on_opened(self, found: tuple[Note, ...] | None) -> None:
        self._is_opening, self.is_unreadable = False, found is None
        self._known = None if found is None else {note.isin: note for note in found}
        self.changed.emit()


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la fin de la lecture.
    threading.Thread(target=work, name="iris-raisons", daemon=True).start()
