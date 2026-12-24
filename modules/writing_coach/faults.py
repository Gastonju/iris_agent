"""Fautes d'un texte : lecture de la réponse du correcteur, tri du bruit, corrections."""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from enum import IntEnum
from typing import Any

from modules.writing_coach.work_words import loses_work_word
from shared.plain_text import plain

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
# « j'ai pas » pour « je n'ai pas », « t'es » pour « tu es » : du langage parlé, pas une faute.
_NOISE_RULES = frozenset({"FRENCH_WHITESPACE", "P_V_PAS", "BARBARISME_TU"})
_APOSTROPHES = "'’"
_CUT = re.compile(rf"[ \-{_APOSTROPHES}]")
# Petits mots réduits à une lettre devant une voyelle : « jespere », « lami ».
_ELIDED_LETTERS = "cdjlmnst"
_VOWELS = "aeiouyh"

_SPELLING_CATEGORY = "TYPOS"
# Tournures que certains acceptent (« se rappeler de »).
_DISPUTED_CATEGORY = "CAT_TOURS_CRITIQUES"
# Un seul accent y change le mot (« a » et « à »), donc le sens.
_CONFUSED_WORDS_CATEGORIES = frozenset({"CAT_HOMONYMES_PARONYMES", "AGREEMENT"})

_UNKNOWN_WORD_RULE = "FR_SPELLING_RULE"
_UNKNOWN_WORD_EXPLANATION = "Ce mot n'est pas dans le dictionnaire."
# « Le verbe «  » devrait être… » : le correcteur oublie parfois de citer le mot.
_EMPTY_QUOTES = re.compile(r"\s*«\s*»")
# Mots inconnus de 3 lettres ou moins : surtout des abréviations (« stp », « tt »).
_MIN_UNKNOWN_WORD_CHARS = 4
# Pour un mot qu'il ne connaît pas, le correcteur propose le moins éloigné, même
# sans rapport (« backtest » → « baquettent »). Un mot court ressemble vite moins :
# deux lettres inversées dans « juor » suffisent.
_MIN_LIKENESS = 0.83
_MIN_SHORT_WORD_LIKENESS = 0.75
_SHORT_WORD_CHARS = 5
_SENTENCE_END = ".!?…\n:"
# Le verbe attendu après « je ». Pour « je m'appe », il propose « nappe », « happe »…
_VERB_AFTER_JE_RULE = "JE_VERBE"
# Il propose « entre » : après « je », sa règle passe avant le dictionnaire.
_FORGOTTEN_ACCENTS = {"etre": "être"}
# Au milieu d'une phrase, un mot inconnu avec une majuscule est un nom, sauf ceux-là.
_TITLES = frozenset({"monsieur", "madame", "mademoiselle"})
# « Bonj, » ou « Cordial, » : commencés puis laissés là. Il propose « Bon », ou rien.
_UNFINISHED_WORDS = (
    (re.compile(r"^[ \t]*(bonj(?:ou?)?)\b", re.IGNORECASE | re.MULTILINE), "bonjour"),
    (
        re.compile(
            r"^[ \t]*(cordi(?:a(?:l(?:e(?:m(?:en?)?)?)?)?)?)[ \t]*[,.]?[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        "cordialement",
    ),
)
_UNFINISHED_WORD_EXPLANATION = "Ce mot n'est pas terminé."
# « quil » : il propose « kil », « cil », « qui »… mais pas « qu'il ».
_LOST_APOSTROPHE = re.compile(r"\b((?:jus|lors|puis)?qu)(ils?|on)\b", re.IGNORECASE)
_LOST_APOSTROPHE_EXPLANATION = "Il manque une apostrophe."
# « mon cv si join » : il ne voit rien, et l'IA propose parfois « si joint ».
_ENCLOSED = re.compile(r"\b[cs]i[ -]?joint?(?P<agreement>e?s?)\b", re.IGNORECASE)
_ENCLOSED_EXPLANATION = "Un fichier joint au message est « ci-joint »."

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


class Severity(IntEnum):
    """Gravité d'une faute, de la moins à la plus gênante pour qui lit."""

    # Pas une faute : des mots trop familiers pour le destinataire du mail.
    TONE = 0
    # Accent, trait d'union ou apostrophe oubliés, tournure discutée.
    LIGHT = 1
    # Mot mal écrit.
    MEDIUM = 2
    # Accord, conjugaison, mot pris pour un autre.
    SERIOUS = 3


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
    severity: Severity = Severity.SERIOUS

    @property
    def end(self) -> int:
        """Position juste après la faute."""
        return self.start + len(self.wrong)

    def shifted(self, offset: int) -> Fault:
        """La même faute, dans un texte qui commence `offset` caractères plus tôt."""
        return replace(self, start=self.start + offset)


def own_text(text: str) -> str:
    """Début du texte, sans le mail cité en dessous (écrit par quelqu'un d'autre)."""
    quote = _QUOTE_START.search(text)
    return text[: quote.start()] if quote else text


def corrected(text: str, faults: Sequence[Fault]) -> str:
    """Texte avec toutes les corrections."""
    for fault in sorted(faults, key=lambda fault: fault.start, reverse=True):
        text = text[: fault.start] + fault.fix + text[fault.end :]
    return text


def merged(first: Iterable[Fault], others: Iterable[Fault]) -> tuple[Fault, ...]:
    """Toutes les fautes, dans l'ordre du texte. Si deux se chevauchent, la première gagne."""
    kept = list(first)
    for fault in others:
        if all(fault.end <= other.start or fault.start >= other.end for other in kept):
            kept.append(fault)
    return tuple(sorted(kept, key=lambda fault: fault.start))


def with_ai_faults(
    text: str, local: Sequence[Fault], found: Sequence[Fault], ignored: Container[str]
) -> tuple[Fault, ...]:
    """Réunit les fautes du correcteur local et celles de l'IA.

    Même correction : celle du correcteur reste, son explication est écrite par des humains.
    Corrections différentes des mêmes mots : l'IA gagne, elle a compris la phrase (« les
    autre vienne » devient « viennent », pas « vient »). Mais si elle n'en corrige qu'un
    bout, elle perd : « si ya » deviendrait « si y a ».

    Args:
        text: Texte relu par les deux.
        local: Fautes du correcteur local.
        found: Fautes de l'IA.
        ignored: Clés des fautes que l'utilisateur ne veut plus voir : l'IA ne les ramène pas.
    """

    def is_beaten(fault: Fault) -> bool:
        return fault.key not in ignored and any(
            other.start <= fault.start
            and fault.end <= other.end
            and corrected(text, (other,)) != corrected(text, (fault,))
            for other in found
        )

    return merged([fault for fault in local if not is_beaten(fault)], (*found, *local))


def find_faults(text: str, ask: Ask) -> tuple[Fault, ...]:
    """Cherche les fautes de `text`, en deux lectures.

    La seconde relit le texte corrigé : « si ya » devient « si il y a », puis
    « s'il y a ». Elle écarte aussi une correction que le correcteur défait, et trouve
    les fautes qu'une autre cachait : « je vius contact », puis « je vous contact ».

    Args:
        text: Texte à relire.
        ask: Interroge le correcteur, rend sa réponse JSON.
    """
    ours = (*_unfinished_words(text), *_lost_apostrophes(text), *_misspelt_enclosed(text))
    first = merged(ours, parse_answer(text, ask(text)))
    if not first:
        return ()
    once = corrected(text, first)
    return _merge(text, first, once, parse_answer(once, ask(once)))


def _unfinished_words(text: str) -> Iterator[Fault]:
    for pattern, word in _UNFINISHED_WORDS:
        for found in pattern.finditer(text):
            wrong = found[1]
            fix = word.capitalize() if wrong[0].isupper() else word
            key = f"IRIS:{wrong.lower()}"
            yield Fault(
                found.start(1), wrong, fix, _UNFINISHED_WORD_EXPLANATION, key, Severity.MEDIUM
            )


def _lost_apostrophes(text: str) -> Iterator[Fault]:
    for found in _LOST_APOSTROPHE.finditer(text):
        wrong, fix = found[0], f"{found[1]}'{found[2]}"
        key = f"IRIS:{wrong.lower()}"
        yield Fault(found.start(), wrong, fix, _LOST_APOSTROPHE_EXPLANATION, key, Severity.LIGHT)


def _misspelt_enclosed(text: str) -> Iterator[Fault]:
    for found in _ENCLOSED.finditer(text):
        wrong, fix = found[0], f"ci-joint{found['agreement'].lower()}"
        if wrong.lower() == fix:
            continue
        if wrong[0].isupper():
            fix = fix.capitalize()
        severity = Severity.LIGHT if bare(wrong) == bare(fix) else Severity.SERIOUS
        key = f"IRIS:{wrong.lower()}"
        yield Fault(found.start(), wrong, fix, _ENCLOSED_EXPLANATION, key, severity)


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
    except (KeyError, TypeError):
        return None
    if not fixes or not all(
        isinstance(value, str) for value in (rule_id, issue_type, category, message, *fixes)
    ):
        return None  # sans correction proposée, rien d'utile à montrer
    if not (isinstance(first, int) and isinstance(length, int) and 0 <= first < first + length):
        return None
    if first + length >= len(index):
        return None
    start = index[first]
    wrong = text[start : index[first + length]]
    fix = _best_fix(wrong, fixes, is_unknown_word=rule_id == _UNKNOWN_WORD_RULE)
    is_presentation = issue_type in _NOISE_ISSUE_TYPES or category.startswith(
        _NOISE_CATEGORY_PREFIXES
    )
    is_noise = (
        (is_presentation and not _lacks_apostrophe(wrong, fix))
        or rule_id in _NOISE_RULES
        or "\n" in wrong
        or "\n" in fix
        or not fix
        or wrong == fix
        or (rule_id == _VERB_AFTER_JE_RULE and plain(fix)[:1] != plain(wrong)[:1])
        or loses_work_word(wrong, fix)
    )
    if is_noise:
        return None
    if rule_id == _UNKNOWN_WORD_RULE:
        is_name = fix.lower() not in _TITLES and _is_name_or_shorthand(text, start, wrong)
        if is_name or not _looks_like(wrong, fix):
            return None
        message = _UNKNOWN_WORD_EXPLANATION
    message = _EMPTY_QUOTES.sub("", message)
    severity = _severity(wrong, fix, category)
    return Fault(start, wrong, fix, message, f"{rule_id}:{wrong.lower()}", severity)


def _severity(wrong: str, fix: str, category: str) -> Severity:
    if category == _DISPUTED_CATEGORY:
        return Severity.LIGHT
    if bare(wrong) == bare(fix) and category not in _CONFUSED_WORDS_CATEGORIES:
        return Severity.LIGHT
    return Severity.MEDIUM if category == _SPELLING_CATEGORY else Severity.SERIOUS


def _lacks_apostrophe(wrong: str, fix: str) -> bool:
    """« cest » : rangé dans la présentation par le correcteur, mais c'est bien une faute."""
    return wrong.isalpha() and any(sign in fix for sign in _APOSTROPHES)


def _best_fix(wrong: str, fixes: Sequence[str], *, is_unknown_word: bool) -> str:
    """La meilleure proposition du correcteur : ce n'est pas toujours la première."""
    if wrong in _FORGOTTEN_ACCENTS:
        return _FORGOTTEN_ACCENTS[wrong]
    if "(" not in wrong:
        # Il met entre parenthèses un mot qu'il ne sait pas conjuguer : « m'a (plu) ».
        fixes = [fix.replace("(", "").replace(")", "") for fix in fixes]
    for fix in fixes:
        # « ma plu » : « m'a plu » vient après « me plaire ».
        if any(sign in fix for sign in _APOSTROPHES) and bare(fix) == bare(wrong):
            return fix
    if is_unknown_word:
        return _with_apostrophe(wrong, fixes) or _first_likely(wrong, fixes)
    if " " not in wrong:
        return fixes[0]
    # « les client » : un « s » oublié est plus probable qu'un « s » en trop.
    best = next((fix for fix in fixes if fix.startswith(wrong) and fix != wrong), fixes[0])
    # « quelque soit » : il propose « Quelle que soit », même au milieu d'une phrase.
    return best[:1].lower() + best[1:] if wrong[0].islower() else best


def _with_apostrophe(word: str, fixes: Sequence[str]) -> str | None:
    """« jespere » : le correcteur propose « espère », et perdrait le « j »."""
    first, rest = word[0], bare(word[1:])
    if first.lower() not in _ELIDED_LETTERS or rest[:1] not in _VOWELS:
        return None
    return next((f"{first}'{fix}" for fix in fixes if bare(fix) == rest), None)


def _first_likely(word: str, fixes: Sequence[str]) -> str:
    """La première proposition qui n'invente ni coupure ni nom propre, ou rien.

    « appellle » : il propose « appelle-le » avant « appelle ». « parceque » reste coupé.
    """
    for fix in fixes:
        is_other_name = word.islower() and fix[:1].isupper()
        if bare(fix) == bare(word) or not (is_other_name or _CUT.search(fix)):
            return fix
    return ""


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
    if set(plain(word)) == set(plain(fix)) and abs(len(word) - len(fix)) <= 1:
        return True  # lettres inversées ou double oubliée : « Monisuer », « aceuil »
    likeness = SequenceMatcher(None, plain(word), plain(fix)).ratio()
    is_short = len(word) <= _SHORT_WORD_CHARS
    return likeness >= (_MIN_SHORT_WORD_LIKENESS if is_short else _MIN_LIKENESS)


def bare(words: str) -> str:
    """Les lettres seules : ni accents, ni traits d'union, ni apostrophes, ni espaces."""
    return "".join(char for char in plain(words) if char.isalnum())


def _merge(
    text: str, first: tuple[Fault, ...], once: str, second: tuple[Fault, ...]
) -> tuple[Fault, ...]:
    """Réunit les deux lectures, dans le texte d'origine."""
    kept: list[Fault] = []
    retouches: list[Fault] = []
    # Fin de chaque correction dans le texte corrigé, et décalage du texte qui la suit.
    shifts: list[tuple[int, int]] = []
    shift = 0
    for fault in first:
        # Place de cette correction dans le texte déjà corrigé.
        start = fault.start + shift
        end = start + len(fault.fix)
        shift += len(fault.fix) - len(fault.wrong)
        touching = [other for other in second if other.start < end and other.end > start]
        retouches.extend(touching)
        shifts.append((end, shift))
        if not touching:
            kept.append(fault)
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
            or (kept and original_start < kept[-1].end)
        )
        if reaches_another_fix:
            kept.append(fault)
        elif fix != wrong:
            worst = max(fault.severity, *(other.severity for other in touching))
            kept.append(replace(fault, start=original_start, wrong=wrong, fix=fix, severity=worst))
    hidden = (
        other.shifted(-next((by for end, by in reversed(shifts) if end <= other.start), 0))
        for other in second
        if other not in retouches
    )
    return merged(kept, hidden)
