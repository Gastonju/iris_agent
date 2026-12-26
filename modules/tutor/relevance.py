"""Écarte ce qui n'apprend rien : la dernière barrière après les consignes données à l'IA.

Une IA suit une consigne la plupart du temps, pas toujours. Ces règles, elles, ne se trompent pas
de la même façon : elles lisent la question comme l'élève la lira, seule, dans un mois.
"""

from __future__ import annotations

import re

from shared.plain_text import plain

# Tous ces motifs lisent un texte sans accents ni majuscules (voir `plain`).

# « le cours de l'action » et « au cours de » parlent d'autre chose que du document.
_DOCUMENT = re.compile(
    r"\b(?:(?:ce|ton|votre|notre) cours\b|(?:dans|selon|d'apres|par) le (?:cours|texte)\b(?! d)|"
    r"(?:ces|cette|les|la) (?:pages?|diapos?|diapositives?)\b|(?:ce|le|du|au) (?:document|"
    # « le passage de l'état solide à l'état liquide » : seul « ce passage » est un bout de cours.
    r"polycopie|chapitre)\b|ce (?:passage|extrait)\b|(?:titre|plan|sujet|theme|objectifs?|but) du "
    r"cours\b(?! d)|(?:definition|exemples?) du (?:cours\b(?! d)|texte\b)|"
    # Le texte argumentatif et les clauses citées dans un contrat s'étudient, eux.
    r"ce texte\b|le texte (?:definit|dit|presente|explique|decrit|mentionne|parle|affirme)|"
    r"\b(?:est|sont) (?:mentionne|cite)e?s?\b(?! (?:dans|sur|par) )|"
    r"\bmentionne?e?s? ?\?|\bmentioned ?\?|"
    r"\b(?:is|are) (?:mentioned|cited)\b(?! (?:in|on|by) )|"
    r"(?:this|the) (?:course|lecture|handout|chapter|document|slides?|passage|excerpt)\b(?! of)|"
    r"this text\b|the text (?:define|say|present|explain|describe|mention)|"
    r"these (?:pages|slides)\b|"
    r"(?:auteur|professeur|enseignant)e?s? (?:du|de ce|de cet) |"
    r"(?:author|lecturer|teacher|instructor)s? of (?:the|this) )"
)
# Hors de son cours, « l'exemple 3 » ou « la formule ci-dessus » ne veut rien dire.
_POINTING = re.compile(
    r"\b(?:figure|schema|graphique|tableau|exemple|exercice|theoreme|proposition|definition|"
    r"lemme|equation|section|chapitre|page|diapo|slide|table|example|exercise|theorem|chapter)"
    r"s?\s*(?:n[°o]\s*)?\(?\d|\bci-(?:dessus|dessous|contre)\b|\b(?:shown|given|mentioned|the) "
    r"(?:above|below)\b"
)
_MADE = (
    r"(?:ecrit|publie|invente|introduit|propose|developpe|decouvert|cree|fonde|formule|enonce|"
    r"demontre|popularise|signe|mis au point|travaille|vecu)"
)
_MADE_EN = (
    r"(?:write|wrote|written|publish|invent|introduce|propose|develop|discover|create|found|"
    r"formulate|prove|coin|sign|work)(?:e?d)?"
)
_PERSON = (
    r"(?:auteurs?|economistes?|statisticiens?|mathematiciens?|chercheurs?|scientifiques?|"
    r"savants?|personnes?|physiciens?)"
)
_PERSON_EN = r"(?:authors?|economists?|statisticians?|mathematicians?|researchers?|scientists?)"
# « Quand rejette-t-on H0 ? » et « Qui verse le coupon ? » sont de bonnes questions.
_WHO_OR_WHEN = re.compile(
    rf"\bqu(?:i|and)\b(?=.{{0,40}}\b(?:a|ont|fut|ete)\b.{{0,40}}\b{_MADE}e?s?\b)|"
    rf"\bquel(?:le)?s? (?:est |etait |sont )?(?:l')?(?:le |les |la )?{_PERSON}\b|"
    r"\b(?:en|de|depuis) quelles? (?:annees?|date|decennie|siecle)\b|"
    r"\ba quelles? (?:date|epoque)\b|"
    r"\b(?:pour|dans|chez) quelle (?:brasserie|entreprise|universite|revue|ville)\b.{0,40}\b"
    r"(?:travaillait|publie|enseignait)|\bsous quel (?:nom|pseudonyme)\b|"
    rf"\bwho (?:first )?{_MADE_EN}\b|\b(?:which|what) {_PERSON_EN}\b|"
    r"\b(?:in|since) (?:which|what) (?:year|decade|century)\b|"
    rf"\bwhen (?:was|were|did)\b.{{0,60}}\b{_MADE_EN}\b"
)
_YEAR_ALONE = re.compile(r"\D{0,20}\b(?:1[0-9]|20)\d\d\b\D{0,3}")


def is_worth_asking(question: str, answer: str, *, names_matter: bool) -> bool:
    """Dit si une question fait apprendre la matière.

    Args:
        question: Question, telle que l'élève la lira.
        answer: Sa réponse, vide si elle n'est pas connue.
        names_matter: Vrai quand la matière demande de retenir qui et quand (histoire, droit…).

    Returns:
        Faux si elle porte sur le document lui-même, si elle ne se comprend pas sans lui, ou si
        elle demande un nom ou une date dans une matière où ils ne comptent pas.
    """
    if not is_about_the_subject(question):
        return False
    if names_matter:
        return True
    return not _WHO_OR_WHEN.search(_reduced(question)) and not _YEAR_ALONE.fullmatch(answer)


def is_about_the_subject(text: str) -> bool:
    """Faux si un texte parle du document au lieu de la matière, ou renvoie à une de ses pages."""
    reduced = _reduced(text)
    return not _DOCUMENT.search(reduced) and not _POINTING.search(reduced)


def _reduced(text: str) -> str:
    # L'IA écrit « d\u2019après » et « rejette\u2011t\u2011on », avec d'autres signes qu'un clavier.
    return plain(text).replace("\u2019", "'").replace("\u2011", "-")
