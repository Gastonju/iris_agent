"""Fautes d'un texte : lecture de la réponse du correcteur, tri du bruit, corrections."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

_LANGUAGE = "fr"
# En dessous, la langue d'un texte ne se devine pas de façon fiable
# (« Salut ca va » est pris pour du catalan).
_MIN_CHARS_TO_KNOW_LANGUAGE = 25
_SURE_CONFIDENCE = 0.99

# Présentation, pas orthographe : une majuscule ou une espace oubliée dans un
# message ne mérite pas d'alerter.
_NOISE_ISSUE_TYPES = frozenset(
    {"typographical", "whitespace", "style", "register", "locale-violation"}
)
_NOISE_CATEGORY_PREFIXES = ("PONCTUATION", "CAT_TYPOGRAPHIE", "TYPOGRAPHY", "CASING")
# `P_V_PAS` : « j'ai pas » pour « je n'ai pas ». C'est du langage parlé, pas une faute.
_NOISE_RULES = frozenset({"FRENCH_WHITESPACE", "P_V_PAS"})

_UNKNOWN_WORD_RULE = "FR_SPELLING_RULE"
_UNKNOWN_WORD_EXPLANATION = "Ce mot n'est pas dans le dictionnaire."
# Mots inconnus de 3 lettres ou moins : surtout des abréviations (« stp », « tt »).
_MIN_UNKNOWN_WORD_CHARS = 4
# Pour un mot qu'il ne connaît pas, le correcteur propose le moins éloigné, même
# sans rapport (« backtest » → « baquettent »). Un mot court ressemble vite moins :
# deux lettres inversées dans « juor » suffisent.
_MIN_LIKENESS = 0.83
_MIN_SHORT_WORD_LIKENESS = 0.75
_SHORT_WORD_CHARS = 5
_SENTENCE_END = ".!?…\n:"

# Début d'un mail cité sous la réponse. Sans ancre de début de ligne : certaines
# applis ne rendent pas le saut de ligne qui précède.
_QUOTE_START = re.compile(
    r"Le (?:lun|mar|mer|jeu|ven|sam|dim|\d{1,2})[^\n]{0,120}? a écrit\s*:"
    r"|On (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[^\n]{0,120}? wrote:"
    r"|-{2,}\s*(?:Message d['’]origine|Original Message|Message transféré|Forwarded message)"
    r"|(?:^|\n)_{10,}"
    r"|(?:^|\n)De\s?: [^\n]+\s+(?:Envoyé|Date)\s?:"
    r"|(?:^|\n)From: [^\n]+\s+(?:Sent|Date):"
    r"|(?:^|\n)>"
)

Ask = Callable[[str], object]


@dataclass(frozen=True)
class Fault:
    """Une faute, sa correction et la règle qui l'explique.

    Le texte est exclu du `repr` : il ne doit jamais finir dans un log.
    """

    start: int
    wrong: str = field(repr=False)
    fix: str = field(repr=False)
    rule: str = field(repr=False)
    # La même faute ailleurs porte la même clé (bouton « Ignorer »).
    key: str = field(repr=False)

    @property
    def end(self) -> int:
        """Position juste après la faute."""
        return self.start + len(self.wrong)


def own_text(text: str) -> str:
    """Début du texte, sans le mail cité en dessous (écrit par quelqu'un d'autre)."""
    quote = _QUOTE_START.search(text)
    return text[: quote.start()] if quote else text


def corrected(text: str, faults: Sequence[Fault]) -> str:
    """Texte avec toutes les corrections."""
    for fault in sorted(faults, key=lambda fault: fault.start, reverse=True):
        text = text[: fault.start] + fault.fix + text[fault.end :]
    return text


def find_faults(text: str, ask: Ask) -> tuple[Fault, ...]:
    """Cherche les fautes de `text`, en deux lectures.

    La seconde relit le texte corrigé : « si ya » devient « si il y a », puis
    « s'il y a ». Elle écarte aussi une correction que le correcteur défait.

    Args:
        text: Texte à relire.
        ask: Interroge le correcteur, rend sa réponse JSON.
    """
    first = parse_answer(text, ask(text))
    if not first:
        return ()
    once = corrected(text, first)
    return _merge(text, first, once, parse_answer(once, ask(once)))


def parse_answer(text: str, answer: object) -> tuple[Fault, ...]:
    """Traduit la réponse du correcteur, sans rien supposer de sa forme."""
    if not isinstance(answer, dict) or _is_foreign(text, answer.get("language")):
        return ()
    matches = answer.get("matches")
    index = _utf16_index(text)
    faults: list[Fault] = []
    for match in matches if isinstance(matches, list) else []:
        fault = _parse_match(text, index, match)
        if fault is not None and (not faults or fault.start >= faults[-1].end):
            faults.append(fault)
    return tuple(faults)


def _is_foreign(text: str, language: object) -> bool:
    detected = language.get("detectedLanguage") if isinstance(language, dict) else None
    if not isinstance(detected, dict) or len(text) < _MIN_CHARS_TO_KNOW_LANGUAGE:
        return False
    code, confidence = detected.get("code"), detected.get("confidence")
    return (
        isinstance(code, str)
        and isinstance(confidence, float)
        and not code.startswith(_LANGUAGE)
        and confidence >= _SURE_CONFIDENCE
    )


def _utf16_index(text: str) -> list[int]:
    """Position Python de chaque position du correcteur, qui compte un emoji pour deux."""
    index: list[int] = []
    for position, char in enumerate(text):
        index.extend([position] * (2 if ord(char) > 0xFFFF else 1))
    index.append(len(text))
    return index


def _parse_match(text: str, index: list[int], match: Any) -> Fault | None:
    try:
        first, length = match["offset"], match["length"]
        rule_id, issue_type = match["rule"]["id"], match["rule"]["issueType"]
        category, message = match["rule"]["category"]["id"], match["message"]
        fixes = [replacement["value"] for replacement in match["replacements"]]
        fix = fixes[0]
    except (KeyError, IndexError, TypeError):
        return None  # sans correction proposée, rien d'utile à montrer
    if not all(
        isinstance(value, str) for value in (rule_id, issue_type, category, message, *fixes)
    ):
        return None
    if not (isinstance(first, int) and isinstance(length, int) and 0 <= first < first + length):
        return None
    if first + length >= len(index):
        return None
    start = index[first]
    wrong = text[start : index[first + length]]
    if " " in wrong:
        # « les client » : un « s » oublié est plus probable qu'un « s » en trop.
        fix = next((other for other in fixes if other.startswith(wrong) and other != wrong), fix)
    is_noise = (
        issue_type in _NOISE_ISSUE_TYPES
        or category.startswith(_NOISE_CATEGORY_PREFIXES)
        or rule_id in _NOISE_RULES
        or "\n" in wrong
        or "\n" in fix
        or not fix
        or wrong == fix
    )
    if is_noise:
        return None
    if rule_id == _UNKNOWN_WORD_RULE:
        if _is_name_or_shorthand(text, start, wrong) or not _looks_like(wrong, fix):
            return None
        message = _UNKNOWN_WORD_EXPLANATION
    return Fault(start, wrong, fix, message, f"{rule_id}:{wrong.lower()}")


def _is_name_or_shorthand(text: str, start: int, word: str) -> bool:
    """Nom propre, sigle, code ou abréviation : absent du dictionnaire sans être une faute."""
    if len(word) < _MIN_UNKNOWN_WORD_CHARS or any(char.isdigit() or char == "_" for char in word):
        return True
    if any(char.isupper() for char in word[1:]):
        return True
    before = text[:start].rstrip(" \t\xa0«\"'(-")
    starts_sentence = not before or before[-1] in _SENTENCE_END
    return word[0].isupper() and not starts_sentence


def _looks_like(word: str, fix: str) -> bool:
    likeness = SequenceMatcher(None, _plain(word), _plain(fix)).ratio()
    is_short = len(word) <= _SHORT_WORD_CHARS
    return likeness >= (_MIN_SHORT_WORD_LIKENESS if is_short else _MIN_LIKENESS)


def _plain(word: str) -> str:
    """Le mot en minuscules et sans accents : les oublier est la faute la plus courante."""
    letters = unicodedata.normalize("NFD", word.lower())
    return "".join(char for char in letters if not unicodedata.combining(char))


def _merge(
    text: str, first: tuple[Fault, ...], once: str, second: tuple[Fault, ...]
) -> tuple[Fault, ...]:
    """Réunit les deux lectures quand la seconde retouche une correction de la première."""
    merged: list[Fault] = []
    shift = 0
    for fault in first:
        # Place de cette correction dans le texte déjà corrigé.
        start = fault.start + shift
        end = start + len(fault.fix)
        shift += len(fault.fix) - len(fault.wrong)
        touching = [other for other in second if other.start < end and other.end > start]
        if not touching:
            merged.append(fault)
            continue
        left = min(start, *(other.start for other in touching))
        right = max(end, *(other.end for other in touching))
        # Le même morceau élargi, dans le texte d'origine puis entièrement corrigé.
        original_start = fault.start - (start - left)
        original_end = fault.end + (right - end)
        wrong = text[original_start:original_end]
        growth = sum(len(other.fix) - len(other.wrong) for other in touching)
        fix = corrected(once, touching)[left : right + growth]
        reaches_another_fix = (
            once[left:start] != text[original_start : fault.start]
            or once[end:right] != text[fault.end : original_end]
            or (merged and original_start < merged[-1].end)
        )
        if reaches_another_fix:
            merged.append(fault)
        elif fix != wrong:
            merged.append(Fault(original_start, wrong, fix, fault.rule, fault.key))
    return tuple(merged)
