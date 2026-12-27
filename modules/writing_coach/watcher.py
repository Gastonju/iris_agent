"""Suit le champ où l'on écrit : attend une pause, fait relire, dit quoi afficher.

Ne sait rien de Windows ni de Qt : le champ, le correcteur et l'horloge lui
sont fournis.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Hashable, Iterable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field, replace

from modules.writing_coach.faults import (
    Fault,
    Severity,
    corrected,
    merged,
    own_text,
    with_ai_faults,
)
from modules.writing_coach.text_field import PASSAGE_CHARS, Mark, TextField, TextFieldReader
from shared.mail_advice import CheckMail, MailAdvice
from shared.screen_area import ScreenBox

logger = logging.getLogger(__name__)

_PAUSE_S = 0.7
# Un nom, une ville, une recherche : trop court pour être de la rédaction.
_MIN_WORDS = 3
_MAX_REMEMBERED_FIELDS = 20
# Clé du bouton « Ignorer », comme celle d'une faute (voir `Fault.key`), mais elle ne vaut que pour
# le mail en cours : la prochaine pièce jointe oubliée doit être signalée.
ATTACHMENT_KEY = "IRIS:pièce jointe oubliée"
# Suivi du destinataire : ignorer le ton avec une personne ne vaut que pour elle.
TONE_KEY_START = "TON"
# Joindre un fichier ou changer de destinataire ne change pas le texte : il faut regarder
# de temps en temps. Le fichier est attendu, le destinataire est le plus souvent déjà là.
_ATTACHMENT_CHECK_S = 2.0
_RECIPIENT_CHECK_S = 10.0
# Regarder fige l'application un instant : au plus un dixième du temps.
_REST_RATIO = 9
# Un champ peut servir au mail suivant : c'en est un autre s'il reste moins que cela de l'ancien.
_SAME_TEXT_RATIO = 0.5

Check = Callable[[str], "Future[tuple[Fault, ...]]"]


@dataclass(frozen=True)
class Review:
    """Résultat de la relecture du champ actif. Sans faute : le texte est bon."""

    text: str = field(repr=False)
    # Début et fin de la partie relue, sans le mail cité.
    passage: tuple[int, int]
    # Fautes et mots trop familiers (`Severity.TONE`).
    faults: tuple[Fault, ...]
    marks: tuple[Mark, ...]
    area: ScreenBox
    mail: MailAdvice = MailAdvice()

    @property
    def familiar_words(self) -> tuple[Fault, ...]:
        """Mots trop familiers pour le destinataire."""
        return tuple(fault for fault in self.faults if fault.severity is Severity.TONE)

    @property
    def mistakes(self) -> tuple[Fault, ...]:
        """Vraies fautes."""
        return tuple(fault for fault in self.faults if fault.severity is not Severity.TONE)

    @property
    def polite_greeting(self) -> str:
        """Salutation attendue dans la version reformulée, vide si le ton convient."""
        return self.mail.greeting if self.familiar_words else ""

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
    mail: MailAdvice = MailAdvice()
    next_mail_check: float = 0.0
    is_attachment_ignored: bool = False


class DraftWatcher:
    """Appelé plusieurs fois par seconde, dit à chaque fois ce qu'il faut afficher.

    Rien pendant la frappe. Un texte déjà écrit est relu dès qu'on clique dedans.
    """

    def __init__(
        self,
        reader: TextFieldReader,
        check: Check,
        clock: Callable[[], float] = time.monotonic,
        ignored: Iterable[str] = (),
        check_mail: CheckMail = lambda _text: MailAdvice(),
    ) -> None:
        """Prépare le suivi.

        Args:
            reader: Trouve le champ actif.
            check: Lance la recherche de fautes dans un texte, sans attendre.
            clock: Horloge, en secondes.
            ignored: Clés des fautes à ne pas signaler.
            check_mail: Conseils sur le mail : ton, pièce jointe oubliée.
        """
        self._reader = reader
        self._check = check
        self._clock = clock
        self._drafts: dict[Hashable, _Draft] = {}
        self._ignored = set(ignored)
        self._check_mail = check_mail

    def tick(self) -> Review | None:
        """Regarde le champ actif, une fois.

        Returns:
            La relecture du texte, `None` tant qu'il n'y en a pas : frappe en
            cours ou aucun champ actif.
        """
        active = self._reader.focused()
        text = active.text() if active is not None else None
        if active is None or text is None:
            return None
        draft = self._drafts.get(active.key)
        if draft is None:
            passage = _passage(text, active.cursor())
            self._remember(_Draft(active, text, changed_at=self._clock(), passage=passage))
            return None
        if text != draft.text:
            if _is_another_text(draft.text, text):
                draft.is_attachment_ignored = False
            self._on_change(draft, active, text)
            return None
        self._advance(draft)
        if draft.field is not active:
            draft.field = active
            active.locate(text, self._shown_faults(draft))
        return self._review(draft)

    def ignore(self, key: str) -> None:
        """Ne signale plus cette faute, ici ni ailleurs. Pièce jointe absente : ici seulement."""
        if key == ATTACHMENT_KEY:
            active = self._reader.focused()
            draft = self._drafts.get(active.key) if active is not None else None
            if draft is not None:
                draft.is_attachment_ignored = True
            return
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
        cursor = active.cursor()
        done = True
        # De la fin vers le début : les positions des fautes restantes restent justes.
        for fault in reversed(changes):
            done = active.replace(text, fault)
            if not done:
                break
            text = corrected(text, (fault,))
            cursor = _moved(cursor, fault)
        # Le curseur revient où il était. Place inconnue : après notre texte.
        active.put_cursor(text, cursor or len(own_text(text).rstrip()))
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
        draft.mail, draft.next_mail_check = MailAdvice(), 0.0

    def _advance(self, draft: _Draft) -> None:
        if draft.pending is not None:
            if not draft.pending.done():
                return
            pending, draft.pending = draft.pending, None
            error = pending.exception()
            if error is not None:
                # Jamais son message : il peut contenir le texte.
                logger.error("Relecture en échec : %s.", type(error).__name__)
            # Si le texte a changé pendant la relecture, ces fautes sont périmées.
            elif draft.pending_text == draft.text:
                offset, draft.checked = draft.passage[0], True
                draft.faults = tuple(fault.shifted(offset) for fault in pending.result())
                draft.field.locate(draft.text, self._shown_faults(draft))
        if draft.changed_at is None or self._clock() - draft.changed_at < _PAUSE_S:
            return
        draft.changed_at = None
        passage = draft.text[slice(*draft.passage)]
        if len(passage.split()) >= _MIN_WORDS:
            draft.pending, draft.pending_text = self._check(passage), draft.text

    def _shown_faults(self, draft: _Draft) -> tuple[Fault, ...]:
        # Le ton d'abord : « stp » est trop familier avant d'être mal écrit.
        faults = merged(_familiar_faults(draft.mail, draft.passage[0]), draft.faults)
        return tuple(fault for fault in faults if fault.key not in self._ignored)

    def _review(self, draft: _Draft) -> Review | None:
        area = draft.field.area() if draft.checked else None
        if area is None:
            return None
        self._look_at_mail(draft)
        faults, mail = self._shown_faults(draft), draft.mail
        if draft.is_attachment_ignored:
            mail = replace(mail, has_attachment=None)
        return Review(draft.text, draft.passage, faults, draft.field.marks(), area, mail)

    def _look_at_mail(self, draft: _Draft) -> None:
        started = self._clock()
        if started < draft.next_mail_check:
            return
        before = draft.mail
        draft.mail = self._check_mail(draft.text[slice(*draft.passage)])
        waits_for_file = draft.mail.has_attachment is not None
        delay = _ATTACHMENT_CHECK_S if waits_for_file else _RECIPIENT_CHECK_S
        now = self._clock()
        draft.next_mail_check = now + max(delay, _REST_RATIO * (now - started))
        if draft.mail.familiar != before.familiar:
            draft.field.locate(draft.text, self._shown_faults(draft))


def _is_another_text(before: str, after: str) -> bool:
    """Presque rien de `before` n'est resté dans `after`, ni au début ni à la fin."""
    start = len(os.path.commonprefix([before, after]))
    end = len(os.path.commonprefix([before[start:][::-1], after[start:][::-1]]))
    return start + end < len(before) * _SAME_TEXT_RATIO


def _moved(cursor: int, fault: Fault) -> int:
    """Place du curseur une fois `fault` corrigée."""
    if cursor <= fault.start:
        return cursor
    return max(cursor, fault.end) + len(fault.fix) - len(fault.wrong)


def _familiar_faults(mail: MailAdvice, offset: int) -> tuple[Fault, ...]:
    key = f"{TONE_KEY_START}:{mail.recipient}"
    return tuple(
        Fault(offset + found.start, found.words, found.formal, "", key, Severity.TONE)
        for found in mail.familiar
    )


def _passage(text: str, position: int) -> tuple[int, int]:
    """Lignes entières autour de `position`, sans le mail cité en dessous."""
    end = len(own_text(text))
    start = 0
    if position > PASSAGE_CHARS:
        start = text.rfind("\n", 0, position - PASSAGE_CHARS) + 1
    if end > position + PASSAGE_CHARS:
        line_end = text.find("\n", position + PASSAGE_CHARS, end)
        end = line_end if line_end >= 0 else end
    return min(start, end), end
