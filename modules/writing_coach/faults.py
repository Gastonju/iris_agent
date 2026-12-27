"""Fautes d'un texte : lecture de la réponse du correcteur, tri du bruit, corrections."""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from enum import IntEnum
from typing import Any

from modules.writing_coach.own_rules import OwnCorrection, own_corrections
from modules.writing_coach.text_language import Language, is_english_word, written_language
from modules.writing_coach.work_words import harms_work_word
from shared.plain_text import plain

# Il prend une phrase française sur dix pour du breton, sans le moindre doute
# (« Vous avez vu le match de hier soir »), et parfois une anglaise.
_READ_AS = {Language.FRENCH: ("fr", "br"), Language.ENGLISH: ("en", "br")}
# En dessous, la langue d'un texte ne se devine pas de façon fiable
# (« Salut ca va » est pris pour du catalan).
_MIN_CHARS_TO_KNOW_LANGUAGE = 25
_SURE_CONFIDENCE = 0.99

# Présentation, pas orthographe : une majuscule ou une espace oubliée dans un
# message ne mérite pas d'alerter.
_NOISE_ISSUE_TYPES = frozenset(
    {"typographical", "whitespace", "style", "register", "locale-violation"}
)
_NOISE_CATEGORY_PREFIXES = (
    "PONCTUATION",
    "PUNCTUATION",
    "CAT_TYPOGRAPHIE",
    "TYPOGRAPHY",
    "CASING",
)
# « j'ai pas » pour « je n'ai pas », « t'es » pour « tu es », « y a pas » : du langage parlé.
# Les dernières se trompent : « quand vous seriez libre » et « c'est de ma faute » sont
# justes, et « 3 à 0 » y perdrait son zéro. `YOU_R` : « u r late », voulu lui aussi.
_NOISE_RULES = frozenset(
    {
        "FRENCH_WHITESPACE",
        "P_V_PAS",
        "BARBARISME_TU",
        "IL_Y_A",
        "CONFUSION_FUTUR_CON",
        "DETERMINER_SENT_END",
        "DE_MA_FAUTE",
        "YOU_R",
    }
)
_APOSTROPHES = "'’"
_DIGITS = re.compile(r"\d+")
_CUT = re.compile(rf"[ \-{_APOSTROPHES}]")
# Petits mots réduits à une lettre devant une voyelle : « jespere », « lami ».
_ELIDED_LETTERS = "cdjlmnst"
_VOWELS = "aeiouyh"

_SPELLING_CATEGORY = "TYPOS"
_GRAMMAR_CATEGORY = "CAT_GRAMMAIRE"
# Tournures que certains acceptent (« se rappeler de »).
_DISPUTED_CATEGORY = "CAT_TOURS_CRITIQUES"
# Un seul accent y change le mot (« a » et « à »), donc le sens.
_CONFUSED_WORDS_CATEGORIES = frozenset({"CAT_HOMONYMES_PARONYMES", "AGREEMENT"})

_UNKNOWN_WORD_RULES = ("FR_SPELLING_RULE", "MORFOLOGIK_RULE_EN_US")
_OWN_KEY = "IRIS"
# Dans la langue du texte, comme les explications du correcteur.
_UNKNOWN_WORD_EXPLANATIONS = {
    Language.FRENCH: "Ce mot n'est pas dans le dictionnaire.",
    Language.ENGLISH: "This word is not in the dictionary.",
}
# « colour », « centre » : justes, même si le correcteur préfère l'anglais américain.
_BRITISH_SPELLING = "is British English"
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
_SAME_WORDS_LIKENESS = 0.5
_SENTENCE_END = ".!?…\n:"
# Le verbe attendu après « je ». Pour « je m'appe », il propose « nappe », « happe »…
_VERB_AFTER_JE_RULE = "JE_VERBE"
# « je vien » : il propose « rien » et « vienne » avant « viens ».
_SILENT_ENDINGS = ("s", "x", "e", "t")
_VERB_RULES = frozenset({_VERB_AFTER_JE_RULE, "PRONSUJ_NONVERBE"})
# « les cours commences » : il propose « commencés » avant « commencent ».
_PARTICIPLE = re.compile(r"ée?s?$")
_SUBJECT_RULES = frozenset({"ACCORD_SUJET_VERBE", "ACCORD_R_PERS_VERBE"})
# On les entend, donc ils sont voulus : c'est la suite, muette, qui est fautive. « Vous
# trouveras » donne « vous trouverez », pas « il vous trouvera » ; « ma fautes », « ma faute ».
_HEARD_WORDS = frozenset(
    "je tu on nous vous un une le la les du des au aux ce ces mon ma mes ton ta tes son sa ses"
    " notre nos votre vos deux trois quatre cinq six dix".split()
)
# « Il » et « ils » s'entendent pareil : là, c'est le verbe qui dit lequel est le bon.
_UNSURE_SUBJECTS = frozenset({"il", "ils", "elle", "elles"})
# Il propose « entre » : après « je », sa règle passe avant le dictionnaire.
_FORGOTTEN_ACCENTS = {"etre": "être"}
# Au milieu d'une phrase, un mot inconnu avec une majuscule est un nom, sauf ceux-là.
_TITLES = frozenset({"monsieur", "madame", "mademoiselle"})

# En-tête d'une réponse : « Le mar. 3 mars 2026 à 10:02, Paul a écrit : », en français, espagnol,
# italien, anglais et allemand. Son début, jusqu'au numéro du jour.
_REPLY_DATE = (
    r"(?:(?:Le|El|Il(?:\s+giorno)?)\s+"
    r"(?:(?:lun(?:di|es|edì)?|mar(?:di|tes|tedì)?|mer(?:credi|coledì)?|mié(?:rcoles)?|jeu(?:di)?"
    r"|jue(?:ves)?|gio(?:vedì)?|ven(?:dredi|erdì)?|vie(?:rnes)?|sam(?:edi)?|sáb(?:ado)?|sab(?:ato)?"
    r"|dim(?:anche)?|dom(?:ingo|enica)?)[.,]{0,2}\s+)?"
    r"|On\s+(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun"
    r"|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*[.,]{0,2}\s+){0,2}"
    r"|Am\s+(?:(?:Mo|Di|Mi|Do|Fr|Sa|So)\w*[.,]{0,2}\s+(?:den\s+)?)?)"
    r"(?:\d{4}-)?\d{1,2}(?!\d)"
)
# La suite de la ligne, sans entrer dans un autre en-tête : « Le 3 mars me va. Le mar. 3… ».
_REST = rf"(?:(?!{_REPLY_DATE})[^\n])"
# « 10:02 », ou « 10 h 02 » au Québec.
_HOUR = r"\d{1,2}\s?[:h]\s?\d{2}"
_YEAR = r"20\d{2}"
# « I wrote », « il a écrit » : une phrase de l'utilisateur. Un en-tête, lui, donne un nom.
_WROTE = (
    r"\s(?:(?<!\bil\s)(?<!\belle\s)(?<!\bon\s)a\s+écrit|escribió|ha\s+scritto"
    r"|(?<!\bI\s)(?<!\bwe\s)(?<!\byou\s)(?<!\bhe\s)(?<!\bshe\s)(?<!\bthey\s)wrote"
    r"|schrieb\s++(?!(?:ich|wir|er|sie)\b)[^:\s][^:]{0,119})\s*+:"
)
# Début d'un mail cité sous la réponse. Sans ancre de début de ligne : certaines
# applis ne rendent pas le saut de ligne qui précède. `++` : sans ça, une longue ligne de
# tirets ou d'espaces dans le mail cité figerait Iris.
_QUOTE_START = re.compile(
    # Avec l'heure, sur une ligne. Sinon, il faut que rien ne suive les deux points : « Le
    # 12 mars 2024, la banque a écrit : les taux… » est une phrase de l'utilisateur.
    rf"{_REPLY_DATE}{_REST}{{0,60}}?(?:{_HOUR}{_REST}{{0,200}}?{_WROTE}"
    rf"|(?:{_HOUR}|{_YEAR}){_REST}{{0,200}}?(?:\n{_REST}{{0,200}}?)?{_WROTE}[^\S\n]*\n)"
    # Avec sa majuscule : « -- original message to send tomorrow » est une note de l'utilisateur.
    r"|(?<!-)-{2,}+\s*+(?:Message (?:d['’]origine|transféré)|(?:Original|Forwarded) [Mm]essage"
    r"|Mensaje (?:original|reenviado)|(?:Ursprüngliche|Weitergeleitete) Nachricht"
    r"|Messaggio (?:originale|inoltrato))"
    r"|(?:^|\n)_{10,}"
    r"|(?:^|\n)(?:De|From|Von|Da)\s?:[^\n]*?\S\s++"
    r"(?:Envoyé|Sent|Enviado(?: el)?|Gesendet|Inviato|Date|Fecha|Datum|Data)\s?:"
    r"|(?:^|\n)>"
)

# (texte, langue) -> réponse JSON du correcteur.
Ask = Callable[[str, Language], object]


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
    language = written_language(text) or _detected_language(ask(text, Language.FRENCH))
    own = own_corrections(text) if language is Language.FRENCH else ()
    found = merged(map(_own_fault, own), parse_answer(text, ask(text, language), language))
    first = _without_doubtful(text, found)
    if not first:
        return ()
    once = corrected(text, first)
    return _merge(text, first, once, parse_answer(once, ask(once, language), language))


def _without_doubtful(text: str, faults: Sequence[Fault]) -> tuple[Fault, ...]:
    """Laisse à la seconde lecture une faute de grammaire qui en suit une autre.

    « Je les vu » : il propose « l'ai » puis « vis », trompé par « les ». Une fois « les »
    corrigé, il ne trouve plus rien à redire à « vu ».
    """
    kept: list[Fault] = []
    for fault in faults:
        follows = bool(kept) and text[kept[-1].end : fault.start].isspace()
        if not follows or fault.key.startswith((*_UNKNOWN_WORD_RULES, _OWN_KEY)):
            kept.append(fault)
    return tuple(kept)


def _own_fault(found: OwnCorrection) -> Fault:
    category = _SPELLING_CATEGORY if found.is_misspelling else _GRAMMAR_CATEGORY
    severity = _severity(found.wrong, found.fix, category)
    key = f"{_OWN_KEY}:{found.wrong.lower()}"
    return Fault(found.start, found.wrong, found.fix, found.explanation, key, severity)


def parse_answer(
    text: str, answer: object, language: Language = Language.FRENCH
) -> tuple[Fault, ...]:
    """Traduit la réponse du correcteur, sans rien supposer de sa forme.

    Args:
        text: Texte relu.
        answer: Réponse JSON.
        language: Langue dans laquelle il a relu `text`.
    """
    if not isinstance(answer, dict) or _is_foreign(text, answer, language):
        return ()
    matches = answer.get("matches")
    index = _utf16_index(text)
    faults: list[Fault] = []
    for match in matches if isinstance(matches, list) else []:
        fault = _parse_match(text, index, match, language)
        if fault is not None and (not faults or fault.start >= faults[-1].end):
            faults.append(fault)
    return tuple(faults)


def _is_foreign(text: str, answer: dict[str, Any], language: Language) -> bool:
    code = _sure_language_code(answer)
    is_long_enough = len(text) >= _MIN_CHARS_TO_KNOW_LANGUAGE
    return is_long_enough and bool(code) and not code.startswith(_READ_AS[language])


def _detected_language(answer: object) -> Language:
    """Langue selon le correcteur, pour un texte sans petit mot courant : le français au doute."""
    is_english = isinstance(answer, dict) and _sure_language_code(answer).startswith("en")
    return Language.ENGLISH if is_english else Language.FRENCH


def _sure_language_code(answer: dict[str, Any]) -> str:
    """Langue dont le correcteur est sûr, vide sinon."""
    language = answer.get("language")
    detected = language.get("detectedLanguage") if isinstance(language, dict) else None
    if not isinstance(detected, dict):
        return ""
    code, confidence = detected.get("code"), detected.get("confidence")
    is_sure = isinstance(confidence, float) and confidence >= _SURE_CONFIDENCE
    return code if is_sure and isinstance(code, str) else ""


def _utf16_index(text: str) -> list[int]:
    """Position Python de chaque position du correcteur, qui compte un emoji pour deux."""
    index: list[int] = []
    for position, char in enumerate(text):
        index.extend([position] * (2 if ord(char) > 0xFFFF else 1))
    index.append(len(text))
    return index


def _parse_match(text: str, index: list[int], match: Any, language: Language) -> Fault | None:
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
    is_french = language is Language.FRENCH
    is_unknown_word = rule_id in _UNKNOWN_WORD_RULES
    # En anglais, sa première proposition est la bonne.
    fix = _best_fix(wrong, fixes, rule_id) if is_french else fixes[0]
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
        # « ils veule » : il propose « meulent ».
        or (rule_id in _VERB_RULES and plain(fix)[:1] != plain(wrong)[:1])
        # « voir le match » : il préfère « regarder ». C'est un choix, pas une faute.
        or (category == _DISPUTED_CATEGORY and _likeness(wrong, fix) < _SAME_WORDS_LIKENESS)
        # En anglais, « he trade » doit pouvoir devenir « he trades ».
        or ((is_french or is_unknown_word) and harms_work_word(wrong, fix))
        or _BRITISH_SPELLING in message
        or _DIGITS.findall(wrong) != _DIGITS.findall(fix)
    )
    if is_noise:
        return None
    if is_unknown_word:
        is_name = fix.lower() not in _TITLES and _is_name_or_shorthand(text, start, wrong)
        is_borrowed = is_french and is_english_word(wrong)
        if is_name or is_borrowed or not _looks_like(wrong, fix):
            return None
        message = _UNKNOWN_WORD_EXPLANATIONS[language]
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


def _best_fix(wrong: str, fixes: Sequence[str], rule_id: str) -> str:
    """La meilleure proposition du correcteur : ce n'est pas toujours la première."""
    if wrong in _FORGOTTEN_ACCENTS:
        return _FORGOTTEN_ACCENTS[wrong]
    if "(" not in wrong:
        # Il met entre parenthèses un mot qu'il ne sait pas conjuguer : « m'a (plu) ».
        fixes = [fix.replace("(", "").replace(")", "") for fix in fixes]
    # « decalé » : « décalé », pas « d'écalé ».
    only_accents = (fix for fix in fixes if bare(fix) == bare(wrong) and not _CUT.search(fix))
    is_unknown_word = rule_id in _UNKNOWN_WORD_RULES
    if is_unknown_word and (accented := next(only_accents, "")):
        return accented
    for fix in fixes:
        # « ma plu » : « m'a plu » vient après « me plaire ».
        if any(sign in fix for sign in _APOSTROPHES) and bare(fix) == bare(wrong):
            return fix
    if is_unknown_word:
        return _with_apostrophe(wrong, fixes) or _first_likely(wrong, fixes)
    return _likely_group(wrong, fixes) if " " in wrong else _likely_word(wrong, fixes, rule_id)


def _likely_group(wrong: str, fixes: Sequence[str]) -> str:
    """La meilleure proposition pour plusieurs mots, comme « vous trouveras »."""
    first, _space, rest = wrong.lower().partition(" ")
    if first in _HEARD_WORDS:
        kept = [fix for fix in fixes if fix.lower().startswith(f"{first} ")]
    elif first in _UNSURE_SUBJECTS:
        kept = [fix for fix in fixes if fix.lower().endswith(f" {rest}")]
    else:
        # « tout les client » : un « s » oublié est plus probable qu'un « s » en trop.
        kept = [fix for fix in fixes if fix.startswith(wrong)]
    best = (kept or fixes)[0]
    # « quelque soit » : il propose « Quelle que soit », même au milieu d'une phrase.
    return best[:1].lower() + best[1:] if wrong[0].islower() else best


def _likely_word(wrong: str, fixes: Sequence[str], rule_id: str) -> str:
    """La meilleure proposition pour un mot que le dictionnaire connaît."""
    if rule_id == _VERB_AFTER_JE_RULE:
        # Un mot inconnu : une lettre fausse est plus probable que deux oubliées. « escuse »
        # donne « excuse », pas « esquisse ».
        same_start = [fix for fix in fixes if plain(fix)[:1] == plain(wrong)[:1]]
        letters = set(bare(wrong))
        fixes = sorted(
            same_start or fixes,
            # « tapelle » : « t'appelle » d'abord, qui a les mêmes lettres, pas « tavelle ».
            key=lambda fix: (set(bare(fix)) != letters, abs(len(fix) - len(wrong))),
        )
    if rule_id in _VERB_RULES:
        silent = next(
            (fix for fix in fixes if fix[:-1] == wrong and fix[-1] in _SILENT_ENDINGS), ""
        )
        if silent:
            return silent
    if rule_id in _SUBJECT_RULES:
        fixes = [fix for fix in fixes if not _PARTICIPLE.search(fix)] or fixes
    # « je travail » : il propose « suis travail » avant « travaille ».
    return next((fix for fix in fixes if " " not in fix), fixes[0])


def _with_apostrophe(word: str, fixes: Sequence[str]) -> str | None:
    """« jespere » : le correcteur propose « espère », et perdrait le « j »."""
    first, rest = word[0], bare(word[1:])
    if first.lower() not in _ELIDED_LETTERS or rest[:1] not in _VOWELS:
        return None
    return next((f"{first}'{fix}" for fix in fixes if bare(fix) == rest), None)


def _first_likely(word: str, fixes: Sequence[str]) -> str:
    """La première proposition qui n'invente ni coupure ni nom propre, ou rien.

    « appellle » : il propose « appelle-le » avant « appelle ». « parceque » reste coupé,
    mais pas « apeller » : « appeler » lui ressemble plus que « a peller ».
    """
    whole = [
        fix
        for fix in fixes
        if not _CUT.search(fix)
        and (bare(fix) == bare(word) or not (word.islower() and fix[:1].isupper()))
    ]
    close = (fix for fix in whole if _looks_like(word, fix))
    cut = (fix for fix in fixes if bare(fix) == bare(word))
    return next(close, "") or next(cut, "") or next(iter(whole), "")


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
    is_short = len(word) <= _SHORT_WORD_CHARS
    return _likeness(word, fix) >= (_MIN_SHORT_WORD_LIKENESS if is_short else _MIN_LIKENESS)


def _likeness(word: str, fix: str) -> float:
    return SequenceMatcher(None, plain(word), plain(fix)).ratio()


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
        if fault.key.startswith(_OWN_KEY):
            # Iris est sûr de ses règles : « si je viens, t'as vu » n'est pas « t'aie vu ».
            touching = [other for other in touching if other.start < start or other.end > end]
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
