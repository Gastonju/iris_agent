"""Suit le champ où l'on écrit : attend une pause, fait relire, dit quoi afficher.

Ne sait rien de Windows ni de Qt : le champ, le correcteur et l'horloge lui
sont fournis.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Hashable, Iterable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field

from modules.writing_coach.faults import Fault, corrected, own_text, with_ai_faults
from modules.writing_coach.text_field import Mark, TextField, TextFieldReader
from shared.screen_area import ScreenBox

_PAUSE_S = 0.7
# Un nom, une ville, une recherche : trop court pour être de la rédaction.
_MIN_WORDS = 3
# Dans un long document, seul ce qui entoure la frappe est relu.
_PASSAGE_CHARS = 3000
_MAX_REMEMBERED_FIELDS = 20
# Clé du bouton « Ignorer », comme celle d'une faute (voir `Fault.key`).
ATTACHMENT_KEY = "IRIS:pièce jointe oubliée"
# Joindre un fichier ne change pas le texte : il faut regarder de temps en temps.
_ATTACHMENT_CHECK_S = 2.0

Check = Callable[[str], "Future[tuple[Fault, ...]]"]
# Dit si le texte annonce une pièce jointe absente du message en cours.
LacksAttachment = Callable[[str], bool]


@dataclass(frozen=True)
class Review:
    """Résultat de la relecture du champ actif. Sans faute : le texte est bon."""

    text: str = field(repr=False)
    # Début et fin de la partie relue, sans le mail cité.
    passage: tuple[int, int]
    faults: tuple[Fault, ...]
    marks: tuple[Mark, ...]
    area: ScreenBox
    lacks_attachment: bool = False

    def passage_with(self, changes: Sequence[Fault]) -> str:
        """Partie relue, une fois `changes` appliqués."""
        start, end = self.passage
        shift = sum(len(change.fix) - len(change.wrong) for change in changes)
        return corrected(self.text, changes)[start : end + shift].strip()


@dataclass
class _Draft:
    """Ce qu'on sait d'un champ. Rester en mémoire évite de tout relire au retour."""

    field: TextField
    text: str
    changed_at: float | None = None
    passage: tuple[int, int] = (0, 0)
    pending: Future[tuple[Fault, ...]] | None = None
    pending_text: str = ""
    checked: bool = False
    faults: tuple[Fault, ...] = ()
    lacks_attachment: bool = False
    attachment_checked_at: float | None = None


class DraftWatcher:
    """Appelé plusieurs fois par seconde, dit à chaque fois ce qu'il faut afficher.

    Rien pendant la frappe, et rien sur un texte que l'utilisateur n'a pas
    touché : ouvrir un mail ou un vieux document ne le fait pas corriger.
    """

    def __init__(
        self,
        reader: TextFieldReader,
        check: Check,
        clock: Callable[[], float] = time.monotonic,
        ignored: Iterable[str] = (),
        lacks_attachment: LacksAttachment = lambda _text: False,
    ) -> None:
        """Prépare le suivi.

        Args:
            reader: Trouve le champ actif.
            check: Lance la recherche de fautes dans un texte, sans attendre.
            clock: Horloge, en secondes.
            ignored: Clés des fautes à ne pas signaler.
            lacks_attachment: Cherche une pièce jointe annoncée mais absente.
        """
        self._reader = reader
        self._check = check
        self._clock = clock
        self._drafts: dict[Hashable, _Draft] = {}
        self._ignored = set(ignored)
        self._lacks_attachment = lacks_attachment

    def tick(self) -> Review | None:
        """Regarde le champ actif, une fois.

        Returns:
            La relecture du texte, `None` tant qu'il n'y en a pas : frappe en
            cours, texte jamais modifié, ou aucun champ actif.
        """
        active = self._reader.focused()
        text = active.text() if active is not None else None
        if active is None or text is None:
            return None
        draft = self._drafts.get(active.key)
        if draft is None:
            self._remember(_Draft(active, text))
            return None
        if text != draft.text:
            self._on_change(draft, active, text)
            return None
        self._advance(draft)
        if draft.field is not active:
            draft.field = active
            active.locate(text, self._shown_faults(draft))
        return self._review(draft)

    def ignore(self, key: str) -> None:
        """Ne signale plus cette faute, ici ni ailleurs."""
        self._ignored.add(key)
        self._locate_again()

    def stop_ignoring(self, key: str) -> None:
        """Signale à nouveau cette faute."""
        self._ignored.discard(key)
        self._locate_again()

    def add_faults(self, text: str, faults: Sequence[Fault]) -> None:
        """Ajoute les fautes trouvées par l'IA, si `text` n'a pas changé depuis."""
        for draft in self._drafts.values():
            if draft.checked and draft.text == text:
                draft.faults = with_ai_faults(text, draft.faults, faults, self._ignored)
        self._locate_again()

    def _locate_again(self) -> None:
        for draft in self._drafts.values():
            draft.field.locate(draft.text, self._shown_faults(draft))

    def apply(self, original: str, changes: Sequence[Fault]) -> bool:
        """Remplace chaque morceau de `changes` dans le champ actif.

        Args:
            original: Texte dans lequel ces morceaux ont été trouvés.
            changes: Corrections ou reformulations, dans l'ordre du texte.

        Returns:
            `False` si le texte a changé entre-temps ou si l'application a refusé :
            la correction s'arrête alors à la dernière faute remplacée.
        """
        active = self._reader.focused()
        draft = self._drafts.get(active.key) if active is not None else None
        if active is None or draft is None or draft.text != original:
            return False
        text = original
        done = True
        # De la fin vers le début : les positions des fautes restantes restent justes.
        for fault in reversed(changes):
            done = active.replace(text, fault)
            if not done:
                break
            text = corrected(text, (fault,))
        active.put_cursor(text, len(own_text(text).rstrip()))
        self._on_change(draft, active, active.text() or text)
        return done

    def _remember(self, draft: _Draft) -> None:
        if len(self._drafts) >= _MAX_REMEMBERED_FIELDS:
            self._drafts.pop(next(iter(self._drafts)))
        self._drafts[draft.field.key] = draft

    def _on_change(self, draft: _Draft, active: TextField, text: str) -> None:
        # `commonprefix` compare caractère par caractère, malgré son module.
        position = len(os.path.commonprefix([draft.text, text]))
        draft.field, draft.text = active, text
        draft.passage = _passage(text, position)
        draft.changed_at = self._clock()
        draft.checked, draft.faults = False, ()
        draft.attachment_checked_at = None

    def _advance(self, draft: _Draft) -> None:
        if draft.pending is not None:
            if not draft.pending.done():
                return
            pending, draft.pending = draft.pending, None
            # Le texte a changé pendant la relecture : ces fautes sont périmées.
            if draft.pending_text == draft.text and pending.exception() is None:
                offset, draft.checked = draft.passage[0], True
                draft.faults = tuple(fault.shifted(offset) for fault in pending.result())
                draft.field.locate(draft.text, self._shown_faults(draft))
        if draft.changed_at is None or self._clock() - draft.changed_at < _PAUSE_S:
            return
        draft.changed_at = None
        passage = draft.text[slice(*draft.passage)]
        if len(passage.split()) >= _MIN_WORDS:
            draft.pending, draft.pending_text = self._check(passage), draft.text

    def _shown_faults(self, draft: _Draft) -> Sequence[Fault]:
        return tuple(fault for fault in draft.faults if fault.key not in self._ignored)

    def _review(self, draft: _Draft) -> Review | None:
        faults = tuple(self._shown_faults(draft))
        area = draft.field.area() if draft.checked else None
        if area is None:
            return None
        lacks_attachment = self._check_attachment(draft)
        return Review(
            draft.text, draft.passage, faults, draft.field.marks(), area, lacks_attachment
        )

    def _check_attachment(self, draft: _Draft) -> bool:
        if ATTACHMENT_KEY in self._ignored:
            return False
        now, last = self._clock(), draft.attachment_checked_at
        if last is None or now - last >= _ATTACHMENT_CHECK_S:
            draft.attachment_checked_at = now
            draft.lacks_attachment = self._lacks_attachment(draft.text[slice(*draft.passage)])
        return draft.lacks_attachment


def _passage(text: str, position: int) -> tuple[int, int]:
    """Lignes entières autour de `position`, sans le mail cité en dessous."""
    end = len(own_text(text))
    start = 0
    if position > _PASSAGE_CHARS:
        start = text.rfind("\n", 0, position - _PASSAGE_CHARS) + 1
    if end > position + _PASSAGE_CHARS:
        line_end = text.find("\n", position + _PASSAGE_CHARS, end)
        end = line_end if line_end >= 0 else end
    return min(start, end), end
