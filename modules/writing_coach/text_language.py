"""Langue d'un texte, même court : français ou anglais, d'après ses petits mots courants.

Le correcteur la devine mal sous une trentaine de lettres : pour lui, « Hello » est de
l'italien et « Bonjour » du breton. « Dear Sir » était alors corrigé comme du français.
"""

from __future__ import annotations

import re
from enum import StrEnum

# Absents exprès, car ils existent dans les deux langues : « on », « me », « or », « as »,
# « but », « a », « an », « plus », « main ». Et « hello », que l'on écrit aussi en français.
_FRENCH_WORDS = frozenset(
    """
    j je tu il elle nous vous ils elles moi toi lui eux qu que qui quoi quand où comment pourquoi
    combien le la les l un une des du de au aux ce cet cette ces cela ça ca mon ma mes ton ta tes
    sa ses notre nos votre vos leur leurs et ou mais donc ni ne pas jamais rien très tres trop peu
    aussi encore déjà deja toujours bien mal à dans sur sous avec sans pour par chez vers entre
    depuis avant après apres pendant contre est es suis sommes êtes etes sont était etait étais
    sera serait être etre été avez avons ont avait avais aura avoir fait faire fais dit
    dire va vais vas peux peut pouvez pourrais pourriez veux veut voulez voudrais dois doit faut
    voir vois sais sait envoie envoi envoyer oui non si merci bonjour bonsoir salut madame monsieur
    cordialement stp svp voici voilà voila ici là demain hier aujourd hui jour journée journee
    matin soir semaine tout tous toute toutes autre autres même meme quelque chose fois
    """.split()
)
_ENGLISH_WORDS = frozenset(
    """
    i you he she it we they him them your his her its our their my mine yours myself yourself the
    this that these those there here what when where who whom whose which why how is am are was were
    be been being have has had having do does did doing done will would can could should shall might
    must isn aren wasn weren don doesn didn won wouldn couldn shouldn hasn haven hadn not and if
    then than because so while until although though of to from with without about into for by at
    in out up down over under after before between through during again always never often very
    just only also too more most much many some any all both each every other another such same
    yes please thank thanks dear sir madam regards sincerely hope let know want need like get got
    give send sent see look find take make come go going good great best better morning afternoon
    evening tonight today tomorrow yesterday week day next last new sorry
    """.split()
)
_WORD = re.compile(r"[^\W\d_]+")


class Language(StrEnum):
    """Langues que le correcteur connaît, sous le nom qu'il leur donne."""

    FRENCH = "fr"
    ENGLISH = "en-US"


def is_english_word(word: str) -> bool:
    """`True` pour un petit mot anglais courant, comme le « Dear » d'un mail en français."""
    return word.lower() in _ENGLISH_WORDS


def written_language(text: str) -> Language | None:
    """Langue de `text`, ou `None` si ses mots n'en disent rien (« Hello Mr Smith »)."""
    words = _WORD.findall(text.lower())
    french = sum(word in _FRENCH_WORDS for word in words)
    english = sum(word in _ENGLISH_WORDS for word in words)
    if french == english:
        return None
    return Language.FRENCH if french > english else Language.ENGLISH
