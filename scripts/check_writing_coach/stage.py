"""Ce que tous les essais partagent : la phrase fautive, la frappe et le déroulé d'un cas."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from concurrent.futures import Future
from types import ModuleType

import win32con
import win32gui

from modules.writing_coach import app_text
from modules.writing_coach.faults import Fault
from modules.writing_coach.text_field import TextFieldReader
from modules.writing_coach.watcher import DraftWatcher, Review

WRONG = "Je vous envoi mon rapport, dites moi si ya des erreurs."
RIGHT = "Je vous envoie mon rapport, dites-moi s'il y a des erreurs."
FILLER = "Le modèle suppose que le capital augmente peu à peu, année après année."
_FIXES = (("envoi", "envoie"), ("dites moi", "dites-moi"), ("si ya", "s'il y a"))

OK, FAILED, SKIPPED = "OK", "ÉCHEC", "PAS ESSAYÉ"

_REVIEW_TIMEOUT_S = 6.0
_LINES_TIMEOUT_S = 1.5
_TICK_S = 0.1


def report(name: str, status: str, detail: str = "") -> None:
    """Écrit le résultat d'un cas, relu par `__main__`."""
    sys.stdout.write(f"{status}\t{name}\t{detail}\n")
    sys.stdout.flush()


def type_into(window: int) -> Callable[[str, int], bool]:
    """Frappe envoyée à une seule fenêtre : le vrai clavier irait à celle de l'utilisateur."""

    def type_text(text: str, _window: int) -> bool:
        units = text.encode("utf-16-le")
        for at in range(0, len(units), 2):
            code = int.from_bytes(units[at : at + 2], "little")
            win32gui.PostMessage(window, win32con.WM_CHAR, code, 1)
        return True

    return type_text


def press(window: int, *keys: int) -> None:
    """Appuie sur des touches, dans une seule fenêtre. Une flèche fait défiler jusqu'au curseur."""
    for key in keys:
        win32gui.PostMessage(window, win32con.WM_KEYDOWN, key, 0)
        win32gui.PostMessage(window, win32con.WM_KEYUP, key, 0)


def windows(class_name: str) -> list[int]:
    """Fenêtres visibles de cette classe, sur le bureau de l'essai."""
    found: list[int] = []

    def visit(window: int, _: object) -> bool:
        if win32gui.IsWindowVisible(window) and win32gui.GetClassName(window) == class_name:
            found.append(window)
        return True

    win32gui.EnumWindows(visit, None)
    return found


def children(window: int, class_name: str) -> list[int]:
    """Morceaux de `window` de cette classe."""
    found: list[int] = []

    def visit(child: int, _: object) -> bool:
        if win32gui.GetClassName(child) == class_name:
            found.append(child)
        return True

    win32gui.EnumChildWindows(window, visit, None)
    return found


def play(
    place: str, reader: TextFieldReader, written: Callable[[], str], *, has_lines: bool = True
) -> None:
    """Joue un cas : le curseur est juste après la phrase « `place` : `WRONG` ».

    Iris doit voir les trois fautes, les souligner et les corriger, sans toucher à rien
    d'autre dans le document ni déplacer le curseur.

    Args:
        place: Endroit essayé. Il précède la phrase fautive dans le document.
        reader: Lecteur du champ actif.
        written: Tout le texte du document, demandé à l'application par un autre chemin.
        has_lines: Les fautes doivent être soulignées.
    """
    before = app_text.letters(written())
    watcher = DraftWatcher(reader, _check)
    review = _reviewed(watcher)
    if review is None:
        report(place, FAILED, "fautes non vues")
        return
    found = _until_underlined(watcher, review) if has_lines else len(_FIXES)
    after_cursor = _after_cursor(reader)
    started = time.perf_counter()
    is_applied = watcher.apply(review.text, review.faults)
    took_s = time.perf_counter() - started
    typo, fixed = (app_text.letters(f"{place} : {text}") for text in (WRONG, RIGHT))
    expected = before.replace(typo, fixed)
    problems = {
        f"soulignés : {found} sur 3": found < len(_FIXES),
        "correction refusée": not is_applied,
        "texte final inattendu": expected == before or app_text.letters(written()) != expected,
        "curseur déplacé": _after_cursor(reader) != after_cursor,
    }
    wrong = [problem for problem, happened in problems.items() if happened]
    report(place, FAILED if wrong else OK, ", ".join(wrong) or f"corrigé en {took_s:.1f} s")


def _after_cursor(reader: TextFieldReader) -> str:
    field = reader.focused()
    return "" if field is None else app_text.letters((field.text() or "")[field.cursor() :])


def _check(text: str) -> Future[tuple[Fault, ...]]:
    """Correcteur de l'essai : il ne connaît que les fautes de `WRONG`."""
    start = text.find(WRONG)
    faults = [
        Fault(start + WRONG.index(wrong), wrong, fix, "", wrong)
        for wrong, fix in _FIXES
        if start >= 0
    ]
    future: Future[tuple[Fault, ...]] = Future()
    future.set_result(tuple(faults))
    return future


def _reviewed(watcher: DraftWatcher) -> Review | None:
    deadline = time.monotonic() + _REVIEW_TIMEOUT_S
    while time.monotonic() < deadline:
        review = watcher.tick()
        if review is not None and review.faults:
            return review
        time.sleep(_TICK_S)
    return None


def _until_underlined(watcher: DraftWatcher, review: Review) -> int:
    """Nombre de fautes soulignées, une fois la page dessinée."""
    deadline = time.monotonic() + _LINES_TIMEOUT_S
    found = len(review.marks)
    while found < len(_FIXES) and time.monotonic() < deadline:
        time.sleep(_TICK_S)
        again = watcher.tick()
        found = 0 if again is None else len(again.marks)
    return found


def replace_for_the_test(module: ModuleType, name: str, value: object) -> None:
    """Remplace une fonction du module essayé, le temps de cet essai."""
    setattr(module, name, value)
