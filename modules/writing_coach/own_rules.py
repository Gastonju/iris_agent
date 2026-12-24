"""Fautes qu'Iris corrige lui-même, là où le correcteur ne voit rien ou se trompe.

« Bonj, » devient « Bonjour, » : le correcteur propose « Bon ». Une règle n'a sa place ici
que si elle ne peut pas abîmer un texte juste ; le reste est pour l'IA.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

_FLAGS = re.IGNORECASE | re.MULTILINE


@dataclass(frozen=True)
class OwnCorrection:
    """Une faute trouvée sans le correcteur.

    Le texte est exclu du `repr` : il ne doit jamais finir dans un log.
    """

    start: int
    wrong: str = field(repr=False)
    fix: str = field(repr=False)
    explanation: str
    is_misspelling: bool


@dataclass(frozen=True)
class _Rule:
    # Le groupe `wrong` est remplacé par `fix`, qui peut citer les autres groupes.
    pattern: re.Pattern[str]
    fix: str
    explanation: str
    # Mot mal écrit, et non mot pris pour un autre.
    is_misspelling: bool = False


def _rule(pattern: str, fix: str, explanation: str, *, is_misspelling: bool = False) -> _Rule:
    return _Rule(re.compile(pattern, _FLAGS), fix, explanation, is_misspelling)


_UNFINISHED = "Ce mot n'est pas terminé."
_NO_APOSTROPHE = "Il manque une apostrophe."
_NO_HYPHEN = "Il manque un trait d'union."
_ENCLOSED = "Un fichier joint au message est « ci-joint »."
_ATTACHMENT = "On écrit « pièce jointe »."
_NOUN = "Ici, c'est un nom, pas un verbe : il s'écrit sans « le » à la fin."
_INFINITIVE = "Après « de », « pour » ou un verbe comme « pouvoir », le verbe reste à l'infinitif."
_PARTICIPLE = (
    "Remplace par « vendre » ou « vendu » : si « vendu » convient, le mot finit par « é »."
)
_BEFORE_INFINITIVE = (
    r"(?:de|pour|sans|peu[xt]|pouvez|pouvons|veu[xt]|voulez|voulons|vais|vas?|allez|allons"
    r"|dois|doit|devez|devons|faut|voudrais|pourrais|pourriez)"
)

_RULES = (
    _rule(r"^[ \t]*(?P<wrong>bonj(?:ou?)?)\b", "bonjour", _UNFINISHED, is_misspelling=True),
    # Seul sur sa ligne : « un accueil cordial » est juste.
    _rule(
        r"^[ \t]*(?P<wrong>cordi(?:a(?:l(?:e(?:m(?:en?)?)?)?)?)?)[ \t]*[,.]?[ \t]*$",
        "cordialement",
        _UNFINISHED,
        is_misspelling=True,
    ),
    _rule(r"\b[mts]['’](?P<wrong>app?e)\b", "appelle", _UNFINISHED, is_misspelling=True),
    # Le correcteur propose « kil », « cil », « ouest »…
    _rule(
        r"\b(?P<wrong>(?P<que>(?:jus|lors|puis)?qu)(?P<who>ils?|on))\b",
        r"\g<que>'\g<who>",
        _NO_APOSTROPHE,
    ),
    _rule(r"\b(?P<wrong>quest[ -]ce)\b", "qu'est-ce", _NO_APOSTROPHE),
    # L'IA propose parfois « si joint ».
    _rule(r"\b(?P<wrong>[cs]i[ -]?joint?(?P<end>e?s?))\b", r"ci-joint\g<end>", _ENCLOSED),
    _rule(r"\b(?P<wrong>pi[eè]ce[ -]joint?e?)\b", "pièce jointe", _ATTACHMENT),
    _rule(r"\b(?P<wrong>pi[eè]ces[ -]joint?e?s?)\b", "pièces jointes", _ATTACHMENT),
    _rule(
        r"\b(?:un|le|ce|mon|ton|son|notre|votre|de|des|les|mes|nos|vos) (?P<wrong>rendez vous)\b",
        "rendez-vous",
        _NO_HYPHEN,
    ),
    _rule(r"\b(?P<wrong>week end(?P<end>s?))\b", r"week-end\g<end>", _NO_HYPHEN),
    # Un verbe pour le correcteur, qui propose « appelle » puis « appeler ».
    _rule(
        r"\b(?:suite [àa]|lors de|pendant|depuis|après) l['’](?P<wrong>app?el+e?r?)\b",
        "appel",
        "« L'appel » est un nom : il s'écrit comme « le rappel ».",
    ),
    # Le nom et le verbe s'entendent pareil. Pas « le travaille » : « il le travaille » est juste.
    _rule(
        r"\b(?:mon|ton|son|notre|votre|ce|du|au) "
        r"(?P<wrong>(?P<noun>travail|conseil|accueil|réveil)le)\b",
        r"\g<noun>",
        _NOUN,
    ),
    _rule(r"\b(?:à|dans|pour|sur|de) l['’](?P<wrong>accueille)\b", "accueil", _NOUN),
    _rule(r"\bc['’](?P<wrong>étais)\b", "était", "Après « c' », le verbe finit par un t."),
    _rule(
        r"\b(?:ai|as|a|avons|avez|ont|avais|avait) (?:(?:pas|jamais|plus|déjà|bien) )?"
        r"(?P<wrong>eut)\b",
        "eu",
        "Après « avoir », on écrit « eu ».",
    ),
    _rule(
        r"\b(?P<wrong>ta) (?:(?:pas|bien|déjà) )?"
        r"(?:vu|reçu|fini|dit|eu|pris|mis|lu|fait|oublié|pensé|mangé)\b",
        "t'as",
        _NO_APOSTROPHE,
    ),
    # Pas « il manquent d'argent » : là, c'est « ils ».
    _rule(
        r"\bil (?P<wrong>manquent) (?:deux|trois|quatre|cinq|six|dix|\d+|des|plusieurs|quelques"
        r"|encore|juste|beaucoup|certaine?s)\b",
        "manque",
        "« Il manque » reste au singulier : ce « il » ne remplace personne.",
    ),
    # « Peu de chose » est juste.
    _rule(
        r"\b(?:beaucoup|plein|trop|assez|tant) de (?P<wrong>chose)\b",
        "choses",
        "Il y en a plusieurs : « choses » prend un s.",
    ),
    _rule(r"^[ \t]*(?P<wrong>ta) raison[ \t]*(?=[,.!]|$)", "t'as", _NO_APOSTROPHE),
    # Le correcteur propose « nous à donner ».
    _rule(
        r"(?<!à )\b(?:nous |vous |lui |leur |m['’]|t['’])a "
        r"(?P<wrong>(?!(?:hier|dîner|déjeuner|goûter|premier|dernier)\b)(?P<stem>[a-zà-ÿ]+)er)\b",
        r"\g<stem>é",
        _PARTICIPLE,
    ),
    _rule(
        r"\b(?:tenir|tiens|tient|tenez|tiendrai)[ -](?:(?:moi|nous) )?(?P<wrong>informer)\b",
        "informé",
        _PARTICIPLE,
    ),
    _rule(
        r"\bqu['’]en (?P<wrong>pense[rz] vous)\b",
        "pensez-vous",
        "Dans une question, un trait d'union relie le verbe et « vous ».",
    ),
    _rule(
        r"\b(?:pouvez|pourriez|voulez|voudriez|devez|devriez)[ -]vous "
        r"(?:m['’]|l['’]|(?:me|nous|les?|la|lui|leur|en|y) )?"
        r"(?P<wrong>(?!(?:chez|assez|nez)\b)(?P<stem>[a-zà-ÿ]+)ez)\b",
        r"\g<stem>er",
        _INFINITIVE,
    ),
    _rule(
        r"\bbonnes? (?P<wrong>(?P<stem>soiré|journé|anné)(?P<end>s?))\b",
        r"\g<stem>e\g<end>",
        "« Soirée », « journée » et « année » finissent par « ée ».",
    ),
    _rule(
        r"\b(?:ai|as|a|avons|avez|ont) (?P<wrong>raisons)\b",
        "raison",
        "« Avoir raison » ne prend jamais de s.",
    ),
    _rule(
        r"(?:^|[.!?] )(?P<wrong>désoler)(?=,| (?:du|de|pour|mais|je)\b)",
        "désolé",
        "« Désolé » décrit quelqu'un : ce n'est pas le verbe « désoler ».",
    ),
    # « Merci de me rappelé », mais pas « en été ». Sans majuscule : « un mot de vous, André ».
    _rule(
        rf"\b(?:{_BEFORE_INFINITIVE} (?:me|te|se|nous|vous|lui|en|y)|de les?) "
        r"(?P<wrong>(?!été\b)(?-i:(?P<stem>[a-zà-ÿ]+)é))(?![\w'’-])",
        r"\g<stem>er",
        _INFINITIVE,
    ),
)


def own_corrections(text: str) -> Iterator[OwnCorrection]:
    """Cherche dans `text` les fautes que connaissent les règles d'Iris."""
    for rule in _RULES:
        for found in rule.pattern.finditer(text):
            wrong, fix = found["wrong"], found.expand(rule.fix)
            if wrong[0].isupper():
                fix = fix[0].upper() + fix[1:].lower()
            if wrong.lower() != fix.lower():
                yield OwnCorrection(
                    found.start("wrong"), wrong, fix, rule.explanation, rule.is_misspelling
                )
