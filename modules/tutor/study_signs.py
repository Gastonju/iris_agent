"""Reconnaît l'envie d'apprendre sur une page, sans rien envoyer nulle part.

Cours, exercice, sujet, fiche, leçon en vidéo, langue, code, permis, certification…
Un mot seul ne suffit jamais : un article peut parler d'examen, un bilan d'« exercice 2025 ».
"""

from __future__ import annotations

import re
from enum import IntEnum

from modules.tutor.page import Page
from modules.tutor.study_sites import (
    is_encyclopedia,
    is_learning_page,
    is_quiz_attempt,
    is_university,
    looks_like_a_lesson,
)
from shared.web_address import is_home_page, is_private, is_video, searched_words


class Evidence(IntEnum):
    """Ce que la page dit de l'envie d'apprendre."""

    NONE = 0
    # Ne compte que si la personne est déjà en train d'étudier.
    SOME = 1
    CLEAR = 2


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns), re.IGNORECASE | re.MULTILINE)


# Le cours d'une action, de l'or, d'une journée, « cours du soir » : pas une leçon.
_NOT_MARKET = (
    r"(?!\s*(?:de |du |d['’]|des |en )?(?:l['’]|la |le |les )?(?:actions?|bourses?|or|argent|euro"
    r"|dollar|devises?|p[ée]trole|brent|gaz|bl[ée]|cacao|caf[ée]|cuivre|acier|m[ée]taux|mati[èe]res"
    r"|bitcoin|crypto\w*|CAC|indices?|march[ée]s?|change|cl[ôo]ture|ouverture|jour|soir|ligne"
    r"|direct|temps|eau|journ[ée]e|ann[ée]e)\b)"
)
_CLUES_NEEDED = 2
# Chaque ligne compte une fois, qu'elle soit dans le titre ou dans le texte.
_CLUES = (
    # « Exercice 1 », « exercices corrigés », mais pas « exercice 2025 » ni « exercices physiques ».
    _any(
        r"\bexercices? (n°\s*)?\d{1,2}\b(?! (mois|ans))",
        r"\bexercices? (corrig[ée]s?|d['’]application|d['’]entra[iî]nement|r[ée]solus?"
        r"|interactifs?)",
        r"\b(cours (et|,)|corrig[ée]s? d['’]|faire (les|des)) exercices\b",
        r"\bexercises? \d{1,2}\b",
        r"\b(practice|solved) (exercises|problems|questions)\b|\bex\.\s*\d+\.\d",
    ),
    _any(r"\b(question|probl[èe]me|problem)\s*(n°|#)?\s*\d{1,3}\b"),
    _any(r"\b(chapitre|chapter|le[çc]on|lesson|unit[ée]?|s[ée]ance)\s*(n°|#)?\s*\d{1,2}\b"),
    # En début de ligne : « au cours de » est partout.
    _any(
        rf"^cours (?:de|d['’]|du|sur|en)\b{_NOT_MARKET}",
        r"\blecture (notes|slides)\b|^lecture\s*(n°|#)?\s*\d",
        r"\b(plan|notes|support|fiche)s? (du|de) cours\b",
    ),
    _any(r"\b(TD|TP)\s*(n°)?\s*\d{1,2}\b", r"\btravaux (dirig[ée]s|pratiques)\b"),
    _any(
        r"\b([ée]noncé|corrigés?|problem sets?|homework|devoirs? maison)\b",
        r"\banswer key\b|\bworked example",
    ),
    _any(
        r"\b(th[ée]or[èe]me|theorem|lemme|lemma|corollaire|corollary)\b",
        r"^\s*(d[ée]finition|propri[ée]t[ée]|d[ée]monstration|proof)\b",
    ),
    _any(
        r"\b(ta|votre|your) (r[ée]ponse|answer)\b",
        r"\b(bonnes?|mauvaises?) r[ée]ponses?\b|\bcorrect answers?\b",
        r"\bcheck (my |your )?answers?\b",
    ),
    _any(
        r"\b(QCM|annales|partiels? (de|d['’])|examens? blancs?|(bac|brevet|concours) blancs?)\b",
        r"\b(multiple[- ]choice|past papers?|mock exams?|practice (tests?|exams?))\b",
        r"\bquiz (de|d['’]|sur|n°|\d)",
    ),
    _any(
        r"\b(fiches?|programme|plan(ning)?) de r[ée]visions?\b",
        r"\br[ée]visions? (du|de|pour le) (bac|brevet|cours|partiels?|code)\b",
        r"\br[ée]vise[rz]? (ton|ta|tes|son|ses|votre|vos|le (bac|code|cours)|pour)\b",
        r"\b(flash ?cards?|study guide|cheat sheet|cram)\b",
    ),
    _any(
        r"\b(syllabus|ECTS|learning (objectives|outcomes)|prerequisites|credit hours)\b",
        r"\bobjectifs (d['’]apprentissage|p[ée]dagogiques)\b|\bpr[ée]requis\b",
        r"^(l['’]essentiel )?[àa] retenir\b|\bkey takeaways\b",
        r"\b(you will|you['’]ll) learn\b|\b(tu vas|vous allez) apprendre\b",
    ),
    _any(
        r"\b(tutoriels?|tutorials?|full course|free course|cours complet|mooc)\b",
        r"\b(this|next|previous) (lesson|chapter|module)\b"
        r"|\b(cette|prochaine) le[çc]on\b|\ble[çc]on (suivante|pr[ée]c[ée]dente)\b",
    ),
    _any(
        r"\b(fill in the (blanks?|gaps?)|complete the (sentences?|table)|solve for)\b",
        r"\b(conjugue|traduis|compl[èe]te|calculer?|d[ée]montrer?|r[ée]soudre) "
        r"(les?|la|l['’]|que|ces?) ?(phrases?|verbes?|[ée]quations?|int[ée]grales?|tableau|texte)",
        r"\bon consid[èe]re (la|le|une?) (fonction|suite|variable|matrice|espace|triangle)\b",
        r"\b(soit|soient) [a-z]\b.{0,40}\b(fonction|suite|entier|r[ée]el|matrice|variable)",
        r"\bgiven an? (array|string|integer|list) of\b",
    ),
)
# Matière et niveau : partout dans les journaux, parlants seulement dans un titre.
_TITLE_CLUES = (
    _any(
        r"\b(maths?|math[ée]mati(ques?|cs)|alg[èe]bre|algebra|calculus|g[ée]om[ée]trie|geometry"
        r"|trigonom[ée]trie|probabilit[ée]s|statisti(ques|cs)|d[ée]riv[ée]es?|derivatives?"
        r"|int[ée]grales?|integrals?|matrices|[ée]quations?|polyn[ôo]m\w+|quadratics?)\b",
        r"\b(physique|physics|chimie|chemistry|SVT|biologie|biology|anatom(ie|y)|philo(sophie)?"
        r"|macro([ée]conomi(e|cs))?|micro([ée]conomi(e|cs))|comptabilit[ée]|econometrics"
        r"|[ée]conom[ée]trie|grammaire|grammar|conjugaison|vocabulary|vocabulaire"
        r"|(present|past|future|perfect) tense)\b",
    ),
    _any(
        r"\b(terminale|tle|premi[èe]re (g[ée]n[ée]rale|techno)|seconde|coll[èe]ge|lyc[ée]e|bac"
        r"|brevet|CM[12]|CE[12]|[3-6][èe]me|licence \d|master \d|L[123]|BTS|BUT|pr[ée]pa|A-?levels?"
        r"|GCSE|SAT|undergraduate)\b",
    ),
    _any(
        r"\b(learn|apprendre|apprenez|lesson|le[çc]on|cours|course|lecture|tutorial|exercices?"
        rf"|exercises?|explained|expliqu[ée]e?s?)\b{_NOT_MARKET}",
        r"\b(for beginners|pour d[ée]butants?|with examples|introduction (to|[àa]))\b",
    ),
)
# Un titre qui suffit à lui seul, même pour une vidéo dont Iris ne lit pas le contenu.
_CLEAR_TITLES = _any(
    r"\bexercices? (corrig[ée]s?|r[ée]solus?)\b|\bcorrig[ée]s? (du|de|des|d['’]) ?"
    r"(bac|brevet|sujet|exercice|partiel|TD|examen)",
    r"\b(fiches?|programme) de r[ée]visions?\b|\bfiches? de cours\b",
    r"\br[ée]visions? (du |de |pour le )?(bac|brevet|partiels?|concours|code de la route)\b",
    r"\br[ée]vise[rz] (le |son |ton |ses |pour )",
    r"\b(problem set|lecture notes|study guide|practice (test|exam|questions))\b",
    r"\b(TD|TP|lec|lecture)\s*(n°|#)?\s*\d{1,2}\b",
    r"\b(full|crash|beginners?|complete) course\b|\bcours complet\b",
    r"\b(TOEIC|TOEFL|IELTS|GMAT|GRE|LSAT|MCAT|TAGE[ -]?MAGE|CFA (level|niveau) \w+)\b.*"
    r"\b(practice|prep(aration)?|pr[ée]paration|test|exercices?|vocab\w*|lessons?|mock)\b",
    r"\b(code de la route)\b.*\b(tests?|s[ée]ries?|cours|r[ée]vis\w+|le[çc]on|exam\w+)\b",
)
# Quand l'adresse n'est pas lisible, le nom du site est souvent dans le titre.
_STUDY_SITES = _any(
    r"\b(khan academy|coursera|openclassrooms|leetcode|moodle|edx|udemy|quizlet|brilliant"
    r"|kartable|codewars|hackerrank|schoolmouv|duolingo|codecademy|exercism|wikiversit[ée])\b"
)
_MESSAGING = _any(
    r"\b(gmail|outlook|courrier|proton mail|yahoo mail|messenger|whatsapp|telegram|discord|slack"
    r"|teams)\b"
)
# « Temps restant 0:42:10 ». Un lecteur vidéo, lui, écrit « Temps restant -5:32 ».
_TIMED_TEST = _any(r"\b(temps restant|time left)\s*:?\s*\d")

# Le nom d'un document suffit : « QE_Macro_Lecture_chapter4_2026.pdf », « TD3 - Google Docs ».
_FILE_NAME = re.compile(
    r"([^\\/]+)\.(?:pdf|docx?|odt|pptx?|odp|ipynb|epub|tex|md|txt)\b", re.IGNORECASE
)
_DOCUMENT_NAME = re.compile(
    r"^(.+?)\s+[-–—]\s+(?:Google (?:Docs|Slides|Drive)|Word|PowerPoint|OneNote|Notion|Obsidian"
    r"|Overleaf|Colab|Jupyter|LibreOffice)\b",
    re.IGNORECASE,
)
# Une feuille de plusieurs exercices. Au singulier, il faut un numéro : « exercice 2025 » est une
# année de comptes, « TD » le nom d'une banque.
_EXERCISES = (
    r"(d ?)?exercices|exercises|exos?|problem ?sets?|psets?|\d{1,2} (td|tp)"
    r"|(exercice|exercise|tds?|tps?|labs?|seminar)\s*\d{1,2}"
)
_EXERCISE_FILE = re.compile(rf"\b({_EXERCISES})\b", re.IGNORECASE)
_COURSE_FILE = re.compile(
    rf"\b(cours\b{_NOT_MARKET}|(lectures?|lesson|le[çc]on|polycopi[ée]|poly|syllabus|corrig[ée]s?"
    rf"|[ée]nonc[ée]s?|annales|quiz|qcm|{_EXERCISES}|homework|home assignment|midterm"
    r"|final exam|partiels?|r[ée]visions|study guide|flash ?cards|(bac|brevet|concours) blanc"
    r"|fiches? (de |d['’])?(r[ée]visions?|cours|lecture|vocabulaire)"
    r"|(chapitre|chapter|chap|ch|le[çc]on|lec|unit|dm|ds|cm|hw|assignment|exam|examen"
    r"|s[ée]ance|semaine|week|amphi|colle|kh[ôo]lle)\s*\d{1,2})\b)",
    re.IGNORECASE,
)
# Ce qui sépare les mots d'un nom de fichier : ponctuation, « MacroLecture », « chapter4 ».
_WORD_BREAK = re.compile(r"[\W_]+|(?<=[a-zà-ÿ])(?=[A-Z])|(?<=[^\W\d_])(?=\d)")

# Ce qu'on cherche quand on révise. La page de résultats, elle, n'est pas un cours.
_STUDY_SEARCH = _any(
    rf"\bcours\b{_NOT_MARKET}",
    r"\b(exercices?|exercises?|corrig[ée]s?|r[ée]vis\w+|fiches?|annales|bac|brevet|partiels?|qcm|quiz"
    r"|examens?|exam|concours|le[çc]ons?|lessons?|lecture|tuto\w*|tutorials?|homework|flash ?cards?"
    r"|syllabus|dissertation|th[ée]or[èe]me|theorem|formules?|formula|d[ée]finitions?|conjugaison"
    r"|apprendre|learn|study|studying|explication|explained?|expliqu\w+)\b",
    r"\b(comment|how to|how do you) (calcul\w+|r[ée]soudre|d[ée]montrer|d[ée]river|solve|prove"
    r"|compute|factoris\w+)\b",
)


def evidence_in(page: Page) -> Evidence:
    """Ce que cette page dit de l'envie d'apprendre."""
    if is_private(page.address) or _MESSAGING.search(page.title) or searched_words(page.address):
        return Evidence.NONE
    if is_learning_page(page.address) or _CLEAR_TITLES.search(page.title):
        return Evidence.CLEAR
    if not page.address and _STUDY_SITES.search(page.title):
        return Evidence.CLEAR
    content = page.title if is_video(page.address) else f"{page.title}\n{page.text}"
    clues = sum(clue.search(content) is not None for clue in _CLUES)
    clues += sum(clue.search(page.title) is not None for clue in _TITLE_CLUES)
    clues += looks_like_a_lesson(page.address) + is_university(page.address)
    # L'accueil d'un journal ou d'une école parle de tout, et n'enseigne rien.
    if clues >= _CLUES_NEEDED and not is_home_page(page.address):
        return Evidence.CLEAR
    return Evidence.SOME if clues or is_encyclopedia(page.address) else Evidence.NONE


def is_course_file(window_title: str) -> bool:
    """Cette fenêtre montre un document dont le nom annonce un cours ou des exercices."""
    return _COURSE_FILE.search(_document_words(window_title)) is not None


def is_exercise_file(window_title: str) -> bool:
    """Cette fenêtre montre un document dont le nom annonce plusieurs exercices."""
    return _EXERCISE_FILE.search(_document_words(window_title)) is not None


def _document_words(window_title: str) -> str:
    """Nom du document, un espace entre chaque mot. Vide pour une page ordinaire."""
    file = _FILE_NAME.search(window_title) or _DOCUMENT_NAME.search(window_title)
    return "" if file is None else _WORD_BREAK.sub(" ", file.group(1))


def is_exam(page: Page) -> bool:
    """Une épreuve chronométrée ou un quiz de l'école est en cours : aider serait tricher."""
    return is_quiz_attempt(page.address) or _TIMED_TEST.search(page.text) is not None


def is_study_search(page: Page) -> bool:
    """La personne vient de chercher un cours, un exercice ou une explication."""
    return bool(_STUDY_SEARCH.search(searched_words(page.address)))
