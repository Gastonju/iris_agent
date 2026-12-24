"""Suit le champ où l'on écrit : attend une pause, fait relire, dit quoi afficher.

Ne sait rien de Windows ni de Qt : le champ, le correcteur et l'horloge lui
sont fournis.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Hashable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field, replace

from modules.writing_coach.faults import Fault, corrected, own_text
from modules.writing_coach.text_field import TextField, TextFieldReader
from shared.screen_area import ScreenBox

_PAUSE_S = 0.7
# Un nom, une ville, une recherche : trop court pour être de la rédaction.
_MIN_WORDS = 3
# Dans un long document, seul ce qui entoure la frappe est relu.
_PASSAGE_CHARS = 3000
_MAX_REMEMBERED_FIELDS = 20

Check = Callable[[str], "Future[tuple[Fault, ...]]"]


@dataclass(frozen=True)
class Review:
    """Résultat de la relecture du champ actif. Sans faute : le texte est bon."""

    text: str = field(repr=False)
    corrected_passage: str = field(repr=False)
    faults: tuple[Fault, ...]
    boxes: tuple[ScreenBox, ...]
    area: ScreenBox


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
    ) -> None:
        """Prépare le suivi.

        Args:
            reader: Trouve le champ actif.
            check: Lance la recherche de fautes dans un texte, sans attendre.
            clock: Horloge, en secondes.
        """
        self._reader = reader
        self._check = check
        self._clock = clock
        self._drafts: dict[Hashable, _Draft] = {}
        self._ignored: set[str] = set()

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
        for draft in self._drafts.values():
            draft.field.locate(draft.text, self._shown_faults(draft))

    def apply(self, review: Review) -> bool:
        """Corrige toutes les fautes de `review` dans le champ actif.

        Returns:
            `False` si le texte a changé entre-temps ou si l'application a refusé :
            la correction s'arrête alors à la dernière faute remplacée.
        """
        active = self._reader.focused()
        draft = self._drafts.get(active.key) if active is not None else None
        if active is None or draft is None or draft.text != review.text:
            return False
        text = review.text
        done = True
        # De la fin vers le début : les positions des fautes restantes restent justes.
        for fault in reversed(review.faults):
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

    def _advance(self, draft: _Draft) -> None:
        if draft.pending is not None:
            if not draft.pending.done():
                return
            pending, draft.pending = draft.pending, None
            # Le texte a changé pendant la relecture : ces fautes sont périmées.
            if draft.pending_text == draft.text and pending.exception() is None:
                offset, draft.checked = draft.passage[0], True
                draft.faults = tuple(
                    replace(fault, start=fault.start + offset) for fault in pending.result()
                )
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
        start, end = draft.passage
        shift = sum(len(fault.fix) - len(fault.wrong) for fault in faults)
        passage = corrected(draft.text, faults)[start : end + shift].strip()
        return Review(draft.text, passage, faults, draft.field.boxes(), area)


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
