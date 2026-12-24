"""Ton trop familier : « Salut » et « A+ » dans un mail à une enseignante.

Tout se décide sur l'ordinateur, avec le texte et le nom du destinataire. Dans le doute,
Iris ne dit rien : « Salut » convient à presque tout le monde.
"""

from __future__ import annotations

import re

from shared.mail_advice import FamiliarWords, MailAdvice
from shared.plain_text import plain

# Tout est cherché dans un texte sans accents ni majuscules, de même longueur que l'original.
_CASUAL_HELLOS = "salut|slt|coucou|cc|hello|hey|yo|wesh|bjr"
# Le point de « M. Petit » ne finit pas la phrase.
_TO = r"\b(?P<to>\s*(?:(?:m|mme|mlle|mr|dr|pr|prof)\.)?[^\n,.!?:;]*)"
_GREETING = re.compile(rf"\A\s*(?P<hello>{_CASUAL_HELLOS}){_TO}")
_ANY_GREETING = re.compile(rf"\A\s*(?:{_CASUAL_HELLOS}|bonjour|bonsoir){_TO}")
_BYE = re.compile(
    r"(?:^|[.!?,;])[ \t]*"
    r"(?P<bye>(?:a|@)\s?\+|\+\+|a plus(?: tard)?|a toute|tchao|ciao|tchuss"
    r"|(?:gros )?bisous?|bises|biz|la bise)(?:[ \t]*[!.]+)?"
    # Une signature peut suivre sur la même ligne.
    r"(?=[ \t]*,?(?P<name>[ \t]*[\w-]+)?[ \t]*$)",
    re.MULTILINE,
)
_FORMAL_WORDS = {
    "stp": "s'il vous plaît",
    "tkt": "ne vous inquiétez pas",
    "pck": "parce que",
    "pcq": "parce que",
    "psk": "parce que",
    "bcp": "beaucoup",
    "jsp": "je ne sais pas",
    "dsl": "désolé",
    "ouais": "oui",
    "un truc": "un élément",
    "trucs": "éléments",
    "taf": "travail",
    "boulot": "travail",
}
_CASUAL = re.compile(rf"(?<![\w@.-])(?<!\bde )(?:{'|'.join(_FORMAL_WORDS)})(?![\w@-])")
_HELLO, _GOODBYE = "Bonjour", "Bien cordialement"
# « Hello » et « cc » existent aussi en anglais, où les remplacer par « Bonjour » serait absurde.
_IS_FRENCH = re.compile(
    r"\b(?:je|tu|vous|nous|on|le|la|les|un|une|des|du|est|pour|avec|mon|ma|mes|merci|voici)\b"
    r"|\bj'"
)

_TITLE = re.compile(
    r"^\W*(?:(?:a|to|pour)\b\W*)?(?P<title>madame|mme|mlle|monsieur|mr|m\.|professeure?|prof|pr|docteur|dr|maitre)"
    r"(?![\w@])\.?\s*(?P<name>[^\n<(@,;:]*)"
)
_POLITE_TITLES = {
    "madame": "Madame",
    "mme": "Madame",
    "mlle": "Madame",
    "monsieur": "Monsieur",
    "mr": "Monsieur",
    "m.": "Monsieur",
}
# « Salut M Petit ». Seulement dans une salutation : ailleurs, c'est l'initiale d'un prénom.
_BARE_MISTER = re.compile(r"^M(?=\s+\w)", re.IGNORECASE)
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ADDRESS_SEPARATORS = re.compile(r"[._+-]+")
# Derrière ces adresses, il y a un service, pas un ami.
_OFFICE = re.compile(
    r"(?:accueil|administration|admissions?|bourses?|candidatures?|careers|contact|direction|hr"
    r"|info|inscriptions?|jobs|mairie|recrutement|recruitment|rh|scolarite|secretariat|service"
    r"|stages?|support)\b"
)
# Au-delà, c'est une phrase, pas un nom.
_MAX_NAME_WORDS = 4
_NAME_LINKS = frozenset({"de", "du", "des", "la", "le", "van", "von"})

_SAYS_VOUS = re.compile(r"\b(?:vous|votre|vos|veuillez|dites-moi|faites-moi|\w+ez-(?:moi|nous))\b")
_SAYS_TU = re.compile(r"\b(?:tu|toi|ton|ta|tes|te)\b|\bt'")
_VERY_POLITE = re.compile(r"\b(?:veuillez|je vous prie|respectueus|salutations distinguees)")
_GROUP = re.compile(r"\b(?:les|tous|toutes|tout le monde|team|equipe)\b")


def familiar_words(text: str) -> tuple[FamiliarWords, ...]:
    """Cherche les mots familiers de `text`, dans l'ordre, sans juger s'ils conviennent."""
    simple = _simple(text)
    if not _IS_FRENCH.search(simple):
        return ()
    found = []
    greeting = _GREETING.search(simple)
    if greeting:
        # « Salut je vous écris » : la virgule manquait.
        comma = "," if len(greeting["to"].split()) > _MAX_NAME_WORDS else ""
        found.append(_familiar(text, greeting.span("hello"), _HELLO + comma))
    for bye in _BYE.finditer(simple):
        comma = "," if bye["name"] and "," not in simple[bye.end("bye") : bye.end("name")] else ""
        # Après une virgule, la phrase continue : « Merci d'avance, a+ ».
        goes_on = simple[: bye.start("bye")].rstrip(" \t").endswith(",")
        formal = _GOODBYE.lower() if goes_on else _GOODBYE
        found.append(_familiar(text, (bye.start("bye"), bye.end()), formal + comma))
    for casual in _CASUAL.finditer(simple):
        formal = _FORMAL_WORDS[casual[0]]
        if text[casual.start()].isupper():
            formal = formal[0].upper() + formal[1:]
        found.append(_familiar(text, casual.span(), formal))
    return tuple(sorted(found, key=lambda words: words.start))


def tone_advice(text: str, header: tuple[str, ...]) -> MailAdvice:
    """Dit si `text` est trop familier pour son destinataire.

    Args:
        text: Texte écrit par l'utilisateur, sans le mail cité.
        header: Textes affichés au-dessus, qui peuvent nommer le destinataire.

    Returns:
        Les mots à changer, ou un conseil vide si le ton convient ou qu'on ne sait pas.
    """
    familiar = familiar_words(text)
    if not familiar:
        return MailAdvice()
    simple = _simple(text)
    greeted_name = _greeted(text, simple)
    greeted = _simple(greeted_name)
    # Sans destinataire lisible, la salutation peut le nommer : « Salut M. Petit, tu… ».
    recipient = _formal_recipient(header) or _titled_name(greeted_name)
    # « Salut Sophie, tu… » : il la connaît bien, quel que soit son titre.
    if recipient and _SAYS_TU.search(simple) and _is_first_name(greeted):
        return MailAdvice()
    if not recipient:
        addresses = {address.lower() for name in header for address in _ADDRESS.findall(name)}
        if not _is_clearly_polite(simple, greeted, alone=len(addresses) == 1):
            return MailAdvice()
        recipient = addresses.pop() if len(addresses) == 1 else ""
    has_title = recipient.startswith(("Madame", "Monsieur"))
    greeting = f"{_HELLO} {recipient}" if has_title else _HELLO
    # « Salut, » ne nomme personne : le nom du destinataire complète la salutation.
    if not greeted:
        familiar = tuple(
            FamiliarWords(words.start, words.words, greeting) if words.formal == _HELLO else words
            for words in familiar
        )
    return MailAdvice(familiar=familiar, recipient=recipient, greeting=greeting)


def _simple(text: str) -> str:
    """`text` sans accents ni majuscules, lettre pour lettre : les positions restent justes."""
    return "".join(plain(letter)[:1] or letter for letter in text).replace("’", "'")


def _familiar(text: str, span: tuple[int, int], formal: str) -> FamiliarWords:
    start, end = span
    return FamiliarWords(start, text[start:end], formal)


def _greeted(text: str, simple: str) -> str:
    """À qui s'adresse la salutation : « Sophie » dans « Salut Sophie, »."""
    greeting = _ANY_GREETING.search(simple)
    if greeting is None:
        return ""
    return _BARE_MISTER.sub("M.", text[slice(*greeting.span("to"))].strip())


def _is_first_name(greeted: str) -> bool:
    return len(greeted.split()) == 1 and not _TITLE.match(greeted)


def _is_clearly_polite(simple: str, greeted: str, *, alone: bool) -> bool:
    """Le texte lui-même vouvoie quelqu'un, sans qu'on sache qui c'est."""
    if _SAYS_TU.search(simple) or _GROUP.search(greeted):
        return False
    if _TITLE.match(greeted) or _VERY_POLITE.search(simple):
        return True
    # À plusieurs, « vous » est un pluriel. Après un prénom, c'est souvent l'entreprise.
    return alone and not _is_first_name(greeted) and _SAYS_VOUS.search(simple) is not None


def _formal_recipient(header: tuple[str, ...]) -> str:
    """Premier nom de `header` qui demande de la politesse, prêt à suivre « Bonjour »."""
    for name in header:
        titled = _titled_name(name)
        if titled:
            return titled
        address = _ADDRESS.search(name)
        if address is None:
            continue
        # « mme.laurent@ecole.example » : le titre est parfois dans l'adresse.
        parts = _ADDRESS_SEPARATORS.sub(" ", address[0].partition("@")[0]).strip()
        if _OFFICE.match(_simple(parts)):
            return address[0]
        titled = _titled_name(parts.title())
        if titled:
            return titled
    return ""


def _titled_name(name: str) -> str:
    """« Mme Laurent » devient « Madame Laurent », un texte sans titre rend une chaîne vide."""
    found = _TITLE.match(_simple(name))
    if found is None:
        return ""
    family_name = name[slice(*found.span("name"))].split()
    is_name = all(word[0].isupper() or word in _NAME_LINKS for word in family_name)
    if not family_name or len(family_name) > _MAX_NAME_WORDS or not is_name:
        return ""
    title = _POLITE_TITLES.get(found["title"], "")
    if not title:
        return " ".join(name[found.start("title") : found.end("name")].split())
    # Avec un prénom en plus, impossible de savoir lequel des mots est le nom.
    is_family_name = len(family_name) == 1 or family_name[0] in _NAME_LINKS
    return " ".join([title, *family_name]) if is_family_name else title
