"""Ce que l'adresse d'une page dit de l'envie d'apprendre.

L'adresse ne sert qu'ici, sur l'ordinateur : jamais écrite dans un log ni gardée.
"""

from __future__ import annotations

import re
from urllib.parse import SplitResult, parse_qs, urlsplit

# Site → morceau d'adresse obligatoire. Vide : tout le site sert à apprendre, sauf son accueil.
_LEARNING_SITES = {
    # École et lycée.
    "afterclasse.fr": "",
    "alloprof.qc.ca": "",
    "annabac.com": "",
    "bibmath.net": "",
    "digischool.fr": "",
    "etudes-litteraires.com": "",
    "kartable.fr": "",
    "lelivrescolaire.fr": "",
    "lumni.fr": "",
    "maths-et-tiques.fr": "",
    "maxicours.com": "",
    "nomadeducation.com": "",
    "schoolmouv.fr": "",
    "sujetdebac.fr": "",
    "vikidia.org": "",
    # Université et cours en ligne.
    "brilliant.org": "",
    "chemguide.co.uk": "",
    "coursera.org": "/learn/",
    "cs50.harvard.edu": "",
    "deeplearning.ai": "/courses/",
    "edx.org": "/learn/",
    "fun-mooc.fr": "/cours",
    "futurelearn.com": "/courses/",
    "hyperphysics.phy-astr.gsu.edu": "",
    "khanacademy.org": "",
    "libretexts.org": "",
    "linkedin.com": "/learning/",
    "masterclass.com": "/classes/",
    "mathsisfun.com": "",
    "mathway.com": "",
    "ocw.mit.edu": "/courses/",
    "openclassrooms.com": "/courses/",
    "openstax.org": "/books/",
    "phet.colorado.edu": "",
    "physicsclassroom.com": "",
    "purplemath.com": "",
    "skillshare.com": "/classes/",
    "symbolab.com": "",
    "udacity.com": "/course",
    "udemy.com": "/learn",
    "wikibooks.org": "",
    "wikiversity.org": "",
    # Fiches et questions.
    "ankiweb.net": "",
    "brainscape.com": "",
    "chegg.com": "/homework-help/",
    "cliffsnotes.com": "",
    "coursehero.com": "",
    "knowt.com": "",
    "litcharts.com": "",
    "quizlet.com": "",
    "remnote.com": "",
    "savemyexams.com": "",
    "sparknotes.com": "",
    "studocu.com": "",
    "studydrive.net": "",
    "studysmarter.co.uk": "",
    "studysmarter.fr": "",
    "vaia.com": "",
    # Langues.
    "anglaisfacile.com": "",
    "assimil.com": "",
    "babbel.com": "",
    "bunpro.jp": "",
    "busuu.com": "",
    "duolingo.com": "",
    "francaisfacile.com": "",
    "global-exam.com": "",
    "gymglish.com": "",
    "learnenglish.britishcouncil.org": "",
    "lingq.com": "",
    "memrise.com": "",
    "perfect-english-grammar.com": "",
    "tv5monde.com": "apprendre",
    "wanikani.com": "",
    # Programmation.
    "codecademy.com": "",
    "codewars.com": "/kata/",
    "codingame.com": "/training/",
    "datacamp.com": "",
    "exercism.org": "/exercises/",
    "freecodecamp.org": "/learn",
    "grafikart.fr": "/tutoriels",
    "hackerrank.com": "/challenges/",
    "kaggle.com": "/learn",
    "leetcode.com": "/problems/",
    "learn.microsoft.com": "/training/",
    "projecteuler.net": "problem",
    "sololearn.com": "",
    "sqlzoo.net": "",
    "w3schools.com": "",
    # Permis, concours et examens professionnels.
    "amboss.com": "",
    "analystprep.com": "",
    "codesrousseau.fr": "",
    "envoituresimone.com": "/code",
    "kaptest.com": "",
    "lepermislibre.fr": "/code",
    "magoosh.com": "",
    "ornikar.com": "/code",
    "osmosis.org": "",
    "pix.fr": "",
    "stych.fr": "/code",
    "uworld.com": "",
    # Musique et échecs.
    "musictheory.net": "",
    "chess.com": "/lessons",
    "lichess.org": "/learn",
}
# Plateformes de cours que chaque école installe à sa propre adresse.
_SCHOOL_PLATFORM = re.compile(
    r"moodle|elearning|e-learning|chamilo|ilias|blackboard|brightspace|instructure\.com"
    r"|classroom\.google|itslearning|claroline",
    re.IGNORECASE,
)
_COURSE_PATH = re.compile(
    r"/course/view\.php|/mod/(assign|book|folder|h5pactivity|lesson|page|quiz|resource|scorm)/"
    r"|/courses/\d+/(assignments|files|modules|pages|quizzes)|/ultra/courses/|/d2l/le/",
    re.IGNORECASE,
)
# Quiz en train d'être rempli sur la plateforme de l'école : il est souvent noté.
_QUIZ_ATTEMPT = re.compile(r"/mod/quiz/attempt\.php|/quizzes/\d+/take", re.IGNORECASE)
# Compte, connexion, achat : on n'y apprend rien.
_NOT_A_LESSON = re.compile(
    r"/(login|log-in|signin|sign-in|signup|sign-up|register|connexion|inscription|my|account"
    r"|compte|profile?|users?|settings|preferences|parametres|pricing|tarifs|premium|abonnements?"
    r"|cart|panier|checkout|messages?|calendar|about|contact|help|aide|blog)([/.?]|$)",
    re.IGNORECASE,
)
# « /exercices/… », « /tutorial/… » : un indice, qui ne suffit pas (« /cours/ » d'une action).
_LEARNING_PATH = re.compile(
    r"[/_-](annales|cours|courses?|exercices?|exercises?|homework|lecons?|lectures?|lessons?"
    r"|problem-?sets?|psets?|revisions?|td|tp|teaching|tutorials?|tutoriels?|tutos?)\d*([/_.-]|$)",
    re.IGNORECASE,
)
_UNIVERSITY = re.compile(r"\.edu$|\.edu\.\w\w$|\.ac\.\w\w$|(^|\.)univ-|\.university$")

# Messages personnels et réunions, qui peuvent aussi parler d'un cours.
_PRIVATE_SITES = re.compile(
    r"(^|\.)(mail\.\w+|chat\.google|outlook(\.\w+)?|gmail|web\.whatsapp|whatsapp|messenger|telegram|discord|slack"
    r"|teams(\.\w+)?|meet\.google|zoom|messages\.google|instagram|facebook)\.\w+$",
    re.IGNORECASE,
)
_VIDEO_SITES = re.compile(r"(^|\.)(youtube|vimeo|dailymotion|twitch)\.\w+$", re.IGNORECASE)
_ENCYCLOPEDIAS = re.compile(
    r"(^|\.)(wikipedia|universalis|larousse|britannica|investopedia|plato\.stanford)\.\w+$",
    re.IGNORECASE,
)
_SEARCH_ENGINES = re.compile(
    r"(^|\.)(google|bing|duckduckgo|ecosia|qwant|yahoo|startpage|brave|youtube)\.\w+(\.\w+)?$",
    re.IGNORECASE,
)
_SEARCH_FIELDS = ("q", "search_query", "p")


def is_learning_page(address: str) -> bool:
    """Page d'un site fait pour apprendre, ou d'un cours sur la plateforme d'une école."""
    parts = _split(address)
    if _NOT_A_LESSON.search(parts.path):
        return False
    host = parts.hostname or ""
    if _COURSE_PATH.search(parts.path) or (_SCHOOL_PLATFORM.search(host) and _has_path(parts)):
        return True
    names = host.split(".")
    sites = (".".join(names[start:]) for start in range(len(names)))
    needed = next((_LEARNING_SITES[site] for site in sites if site in _LEARNING_SITES), None)
    if needed is None:
        return False
    return needed in f"{host}{parts.path}" if needed else _has_path(parts)


def is_quiz_attempt(address: str) -> bool:
    """Quiz de l'école en train d'être rempli : il est souvent noté."""
    return _QUIZ_ATTEMPT.search(_split(address).path) is not None


def is_home_page(address: str) -> bool:
    """Page d'accueil d'un site. Faux pour un document sans adresse."""
    parts = _split(address)
    return bool(parts.hostname) and not _has_path(parts)


def looks_like_a_lesson(address: str) -> bool:
    """Indice faible : l'adresse contient « /exercices/ », « /tutorial/ »…"""
    return _LEARNING_PATH.search(_split(address).path) is not None


def is_university(address: str) -> bool:
    """Site d'une université."""
    return _UNIVERSITY.search(_split(address).hostname or "") is not None


def is_private(address: str) -> bool:
    """Messagerie, réseau social ou réunion : Iris n'y cherche rien."""
    return _PRIVATE_SITES.search(_split(address).hostname or "") is not None


def is_video(address: str) -> bool:
    """Page d'un site de vidéos : son texte parle surtout des autres vidéos."""
    return _VIDEO_SITES.search(_split(address).hostname or "") is not None


def is_encyclopedia(address: str) -> bool:
    """Article d'encyclopédie : on le lit pour réviser, ou par simple curiosité."""
    return _ENCYCLOPEDIAS.search(_split(address).hostname or "") is not None


def searched_words(address: str) -> str:
    """Mots cherchés dans un moteur de recherche, vide ailleurs."""
    parts = _split(address)
    if not _SEARCH_ENGINES.search(parts.hostname or ""):
        return ""
    fields = parse_qs(parts.query)
    return next((fields[name][0] for name in _SEARCH_FIELDS if name in fields), "")


def _has_path(parts: SplitResult) -> bool:
    return len(parts.path.strip("/")) > len("fr-fr") or bool(parts.query)


def _split(address: str) -> SplitResult:
    try:
        parts = urlsplit(address if "://" in address else f"https://{address}")
        # Une adresse mal formée ne se voit parfois qu'ici.
        _ = parts.hostname
    except ValueError:
        return urlsplit("")
    return parts
