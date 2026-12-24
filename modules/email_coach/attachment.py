"""Pièce jointe : le message en annonce-t-il une ?"""

from __future__ import annotations

import re

from shared.plain_text import plain

# « joint » et ses fautes courantes : « si join », « pièce joins ». L'alerte ne doit pas
# attendre que le mot soit corrigé.
_JOINED = r"joint?e?s?\b"
# Cherché dans un texte sans accents ni majuscules.
_ANNOUNCES = re.compile(
    r"\ben pj\b"
    rf"|\b(?:en|voir|cf|dans) (?:la |les |ma |mes )?pieces?[ -]{_JOINED}"
    rf"|\b[cs]i[ -]?{_JOINED}"
    r"|\b(?:voir|voici|dans) (?:le |les |mon |mes )?(?:fichier|document)s? joints?\b"
    r"|^\s*pieces?[ -]jointes? ?:"
    r"|\ben attache\b|\ben annexe\b(?! (?:a|de|des|du)\b)"
    r"|\bjoint(?:e|s|es)? a (?:ce|cet|mon) (?:e-?mail|mail|message|courriel|envoi)\b"
    r"|\bje (?:te |vous |lui |leur )?join[st]?\b(?! les deux bouts)"
    r"|\b(?:j'ai|je (?:t'|vous |lui |leur )ai|nous avons|on a) joint\b"
    r"|\b(?:i|we)(?:'ve| have|'m| am)? attach(?:ed|ing)?\b"
    r"|\b(?:find|see|is|are) (?:the |my )?(?:attached|attachments?)\b"
    r"|(?:^|, )attached (?:is|are|you|please|the|my)\b"
)
# « Le document que vous m'avez envoyé en pièce jointe » : c'est le fichier de l'autre.
_IS_THEIRS = re.compile(
    r"\brecue?s?\b|\b(?:tu m'as|vous m'avez|il m'a|elle m'a|ils m'ont)\b"
    # « Peux-tu m'envoyer le devis en pièce jointe ? » : c'est l'autre qui joindra.
    r"|\b(?:m'|me |nous |(?:merci|priere) d(?:'|e ))(?:r?envoyer|transmettre|faire parvenir)\b"
    r"|\b(?:r?envoies?|r?envoyez|transmets|transmettez)[- ](?:moi|nous)\b"
    r"|\b(?:received|you sent|you've sent|you attached)\b|\bpar telephone\b"
)
_SENTENCE_END = re.compile(r"[.!?;\n]+")
_PICTURE = re.compile(r"\b(?:photo|image|capture|screenshot|picture)s?\b")


def announces_attachment(text: str) -> bool:
    """`True` si l'auteur de `text` dit qu'il joint un fichier."""
    for sentence in _SENTENCE_END.split(plain(text).replace("’", "'")):
        announced = _ANNOUNCES.search(sentence)
        if announced and not _IS_THEIRS.search(sentence[: announced.end()]):
            return True
    return False


def mentions_picture(text: str) -> bool:
    """`True` si `text` parle d'une image.

    « Voici la capture ci-jointe » : elle est souvent collée dans le texte. Sans ce mot,
    une image est plutôt le logo de la signature.
    """
    return _PICTURE.search(plain(text)) is not None
