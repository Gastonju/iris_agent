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
    r"|(?:^|, )(?:attached|enclosed) (?:is|are|you|please|the|my)\b"
    r"|\battaching (?:the|my|our|an?)\b"
)

# L'intention, sans le mot « joint » : « voici mon CV », « je t'envoie le devis ».
_FILE = (
    r"(?:cv|lettres? de motivation|lettres? de recommandation|candidature|rapports?|devis"
    r"|factures?|contrats?|conventions?|dossiers?|documents?|docs?|fichiers?|pdfs?|excels?"
    r"|powerpoints?|ppts?|slides?|diapos?|presentations?|comptes?[ -]rendus?|releves?|ribs?"
    r"|justificatifs?|attestations?|certificats?|bons? de commande|plannings?|memoires?|devoirs?"
    r"|dissertations?|copies?|fiches?|formulaires?|bulletins?|photos?|images?|captures?|scans?"
    r"|resumes?|cover letters?|reports?|invoices?|quotes?|contracts?|files?|spreadsheets?|decks?"
    r"|forms?|certificates?|transcripts?|pictures?|screenshots?|essays?|assignments?|homework"
    r"|thesis|papers?|drafts?|proposals?|receipts?"
    r"|versions? (?:finales?|definitives?|corrigees?|modifiees?|signees?)"
    r"|(?:final|corrected|updated|signed) versions?)\b"
)
_OWNER = (
    r"(?:l'|(?:les?|la|un|une|des|du|ce|cet|cette|ces|mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos"
    r"|votre|vos|leurs?|deux|trois|quatre|\d+|the|an?|my|our|your|his|her|their|this|these|two) )"
)
# « voici enfin mon rapport », « je vous envoie comme convenu le devis ».
_ASIDE = (
    r",? ?(?:(?:comme \w+|enfin|donc|aussi|egalement|encore|juste|deja|maintenant|now|also),? )*"
)
# « voici un extrait du rapport », « voici ce que dit le rapport » : pas le fichier lui-même.
_DETAIL = (
    r"(?:(?!(?:de|du|des|les?|la|mon|ma|mes|notre|votre|que|qui|dont|pour|sur|a"
    r"|of|for|to|about|in|on|that)\b)[\w-]+ ){0,2}"
)
_THE_FILE = rf"{_ASIDE}{_OWNER}{_DETAIL}{_FILE}"
_GIVES = re.compile(rf"\b(?:voici|voila|here(?: is| are|'s)){_THE_FILE}")
_SENDS = re.compile(
    # « tu veux que je t'envoie… », « si je t'envoie… » : rien n'est encore envoyé.
    r"(?<!\bque )(?<!\bsi )(?<!\bquand )(?<!\bif )(?<!\bwhen )"
    r"(?:(?:\bj'?|\bje )r?envoi(?:e|s|t)?"
    r"|\bje (?:te |t'?|vous |lui |leur )"
    r"(?:r?envoi(?:e|s|t)?|transmets?|adresse|remets?|passe|fais (?:parvenir|suivre|passer))"
    r"|\b(?:permets|plaisir) de (?:te |t'|vous )"
    r"(?:r?envoyer|transmettre|adresser|faire parvenir)"
    r"|\bi send(?: you)?|\bsending(?: you| over)?)"
    rf"{_THE_FILE}"
)
_FINDS = re.compile(
    rf"\b(?:tu trouveras?|vous trouvere[zs]|veuillez trouver|(?:please|you will|you'll) find)"
    rf"{_THE_FILE}"
)
_LATER = re.compile(
    r"\b(?:demain|ce soir|plus tard|bientot|des que|quand|lorsque|apres|d'ici|prochaine?|dans"
    r"|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|tomorrow|tonight|later|soon|when|once"
    r"|next|by|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
)
_ELSEWHERE = re.compile(r"\b(?:sur|dans|chez|au|on|in|at)\b")
# Le fichier arrive autrement, ou son contenu est dans le mail (« voici le planning : … »).
_NOT_A_FILE = re.compile(
    r"https?:|\bwww\.|\b(?:liens?|links?|drive|dropbox|wetransfer|onedrive|ci-?dessous|ci-?apres"
    r"|below|par (?:la poste|courrier|sms|whatsapp)|by post)\b"
)

# « Le document que vous m'avez envoyé en pièce jointe » : c'est le fichier de l'autre.
_IS_THEIRS = re.compile(
    r"\brecue?s?\b|\b(?:tu m'as|vous m'avez|il m'a|elle m'a|ils m'ont)\b"
    # « Peux-tu m'envoyer le devis en pièce jointe ? » : c'est l'autre qui joindra.
    r"|\b(?:m'|me |nous |(?:merci|priere) d(?:'|e ))(?:r?envoyer|transmettre|faire parvenir)\b"
    r"|\b(?:r?envoies?|r?envoyez|transmets|transmettez)[- ](?:moi|nous)\b"
    r"|\b(?:received|you sent|you've sent|you attached)\b|\bpar telephone\b"
)
# Une phrase, et le signe qui la finit.
_SENTENCE = re.compile(r"([^.!?;\n]+)([.!?;\n]?)")
_PICTURE = re.compile(r"\b(?:photo|image|capture|screenshot|picture)s?\b")


def announces_attachment(text: str) -> bool:
    """`True` si l'auteur de `text` joint un fichier, qu'il le dise ou que ça se devine."""
    message = plain(text).replace("’", "'")
    # Un lien quelque part : le fichier peut être au bout. Dans le doute, ne rien dire.
    may_guess = _NOT_A_FILE.search(message) is None
    for sentence, end in _SENTENCE.findall(message):
        announced = _ANNOUNCES.search(sentence)
        if announced is None and may_guess and end != "?":
            announced = _guessed(sentence)
        if announced and not _IS_THEIRS.search(sentence[: announced.end()]):
            return True
    return False


def _guessed(sentence: str) -> re.Match[str] | None:
    """Les mots qui font attendre un fichier, sans dire qu'il est joint."""
    given, sent, found = (search.search(sentence) for search in (_GIVES, _SENDS, _FINDS))
    # « Voici le planning : lundi… » : il est écrit dans le mail.
    if given and ":" not in sentence[given.end() :]:
        return given
    if sent and not _LATER.search(sentence, sent.end()):
        return sent
    if found and not _ELSEWHERE.search(sentence, found.end()):
        return found
    return None


def mentions_picture(text: str) -> bool:
    """`True` si `text` parle d'une image.

    « Voici la capture ci-jointe » : elle est souvent collée dans le texte. Sans ce mot,
    une image est plutôt le logo de la signature.
    """
    return _PICTURE.search(plain(text)) is not None
