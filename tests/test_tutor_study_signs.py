"""Tests de l'envie d'apprendre : toutes les situations où l'on étudie, et celles où non."""

from __future__ import annotations

import pytest

from modules.tutor.page import Page
from modules.tutor.study_signs import (
    Evidence,
    evidence_in,
    is_course_file,
    is_exam,
    is_exercise_file,
    is_study_search,
)

_YOUTUBE = "https://www.youtube.com/watch?v=1"


def _page(title: str, address: str = "", text: str = "") -> Page:
    return Page(f"{title} - Google Chrome", text, (), (0, len(text)), address=address)


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("Obligations", "Cours de finance, chapitre 4\nExercice 1\nQuel prix ?"),
        ("Two Sum - LeetCode", "Given an array of integers…"),
        ("sujet.pdf", "Partiel de probabilités\nExercice 1\nOn lance un dé."),
        ("TD 3", "Énoncé\nOn considère une suite."),
        ("Algebra", "Lesson 4\nProblem 2: solve for x."),
        ("Macro", "Lecture 4\nEconomic growth\nex. 3.14 in the textbook"),
        ("Statistiques", "Semestre 2, 6 ECTS\nChapitre 1 : les lois usuelles"),
        ("Present simple", "Fill in the blanks\nYour answer"),
        ("Les suites", "Définition\nOn dit qu'une suite est bornée\nExercices corrigés"),
        ("Révision partiel macro - ChatGPT", "Fais-moi un QCM sur le chapitre 3"),
        ("TOEIC Listening Practice Test 3", ""),
        ("CFA Level 1 Practice Questions", ""),
        ("Test du code de la route gratuit : série 4", ""),
    ],
)
def test_a_lesson_or_an_exercise_is_recognized(title: str, text: str) -> None:
    assert evidence_in(_page(title, text=text)) is Evidence.CLEAR


@pytest.mark.parametrize(
    ("title", "address"),
    [
        ("Macroéconomie S3", "https://cours.univ-x.fr/course/view.php?id=123"),
        ("Diaporama", "https://moodle.example.fr/mod/resource/view.php?id=9"),
        ("Intro to Finance", "https://canvas.school.edu/courses/4411/assignments/22"),
        ("Devoirs", "https://classroom.google.com/c/NjA2/a/abc"),
        ("Duolingo", "https://www.duolingo.com/lesson"),
        ("Two Sum", "https://leetcode.com/problems/two-sum/"),
        ("Série 12", "https://app.ornikar.com/code/serie/12"),
        ("Vocabulaire anglais", "https://quizlet.com/fr/1234/vocabulaire-flash-cards/"),
        ("Les limites", "https://fr.khanacademy.org/math/limites"),
        ("Python", "https://openclassrooms.com/fr/courses/7168871-python"),
        ("Problems and Answers", "https://pages.nyu.edu/debraj/Courses/Problems/Ans2.pdf"),
    ],
)
def test_the_address_of_a_learning_site_is_enough(title: str, address: str) -> None:
    assert evidence_in(_page(title, address)) is Evidence.CLEAR


@pytest.mark.parametrize(
    ("title", "address"),
    [
        ("Duolingo", "https://www.duolingo.com/"),
        ("Tableau de bord | Moodle", "https://moodle.example.fr/my/"),
        ("Connexion", "https://moodle.example.fr/login/index.php"),
        ("Tarifs", "https://www.kartable.fr/tarifs"),
        ("Python Bootcamp", "https://www.udemy.com/cart/"),
        ("Kaggle", "https://www.kaggle.com/datasets/iris"),
        ("Adresse abîmée", "https://[moodle/course/view.php"),
    ],
)
def test_the_front_door_of_a_learning_site_is_not_a_lesson(title: str, address: str) -> None:
    assert evidence_in(_page(title, address)) is Evidence.NONE


@pytest.mark.parametrize(
    "title",
    [
        "Exercice corrigé : intégration par parties - YouTube",
        "Révisions du bac de maths : les suites - YouTube",
        "Lecture 4: The Solow Growth Model - YouTube",
        "Dérivation - Terminale spé maths - Cours - YouTube",
        "Learn Python - Full Course for Beginners - YouTube",
    ],
)
def test_the_title_of_a_video_lesson_is_enough(title: str) -> None:
    assert evidence_in(_page(title, _YOUTUBE)) is Evidence.CLEAR


def test_the_other_videos_of_the_page_do_not_count() -> None:
    suggestions = "Exercices corrigés\nChapitre 3\nQCM du brevet\nThéorème de Thalès"
    assert evidence_in(_page("Clip officiel - YouTube", _YOUTUBE, suggestions)) is Evidence.NONE


@pytest.mark.parametrize(
    ("title", "address", "text"),
    [
        ("Le Monde", "", "Au cours de la journée, le cours de l'action a baissé."),
        ("Résultats annuels", "", "Exercice 2025 : le chiffre d'affaires progresse."),
        ("Recette", "", "Ingrédients pour quatre personnes"),
        ("Matières premières", "", "Cours du cuivre\nCours de clôture\nCours de l'or"),
        ("Droit de retrait", "", "L'exercice du droit de retrait\nLe temps partiel"),
        ("Mairie", "", "Cours du soir\nDates à retenir\nRévision du plan d'urbanisme"),
        ("Santé", "", "Faire de l'exercice physique trois fois par semaine"),
        ("Scan 1120 VF", "", "Chapitre 1120"),
        ("Boîte de réception - Gmail", "", "Tu as fait l'exercice 2 du chapitre 4 ?"),
        ("WhatsApp", "", "Chapitre 3, exercice 5, c'est pour demain"),
        ("TD 3", "https://teams.microsoft.com/v2/", "Exercice 2 du chapitre 4"),
        ("Boîte", "https://outlook.office.com/mail/", "Exercice 2 du chapitre 4"),
        ("Messages", "https://mail.google.com/mail/u/0/", "Exercice 2 du chapitre 4"),
    ],
)
def test_an_ordinary_page_is_left_alone(title: str, address: str, text: str) -> None:
    assert evidence_in(_page(title, address, text)) is Evidence.NONE


def test_a_front_page_that_talks_about_everything_is_never_a_lesson() -> None:
    text = "Annales du brevet\nExercices corrigés\nFiches de révision"
    assert evidence_in(_page("Journal", "https://journal.example/", text)) is Evidence.SOME


@pytest.mark.parametrize(
    ("title", "address", "text"),
    [
        ("Modèle de Solow — Wikipédia", "https://fr.wikipedia.org/wiki/Modèle_de_Solow", ""),
        ("The essence of calculus - YouTube", _YOUTUBE, ""),
        ("Le bac 2027 : ce qui change", "https://journal.example/education/a", ""),
        ("Roman", "", "Chapitre 12\nIl était tard."),
    ],
)
def test_a_single_clue_is_kept_for_someone_already_studying(
    title: str, address: str, text: str
) -> None:
    assert evidence_in(_page(title, address, text)) is Evidence.SOME


@pytest.mark.parametrize(
    "address",
    [
        "https://www.google.com/search?q=r%C3%A9vision+bac+philo&hl=fr",
        "https://www.google.fr/search?q=cours+de+macro%C3%A9conomie",
        "https://www.bing.com/search?q=exercices+corrig%C3%A9s+int%C3%A9grales",
        "https://duckduckgo.com/?q=solow+model+explained",
        "https://www.youtube.com/results?search_query=comment+calculer+une+d%C3%A9riv%C3%A9e",
    ],
)
def test_a_search_for_a_lesson_is_noticed_but_is_not_a_lesson(address: str) -> None:
    page = _page("Résultats", address, "Fiche de révision\nExercices corrigés")
    assert is_study_search(page)
    assert evidence_in(page) is Evidence.NONE


@pytest.mark.parametrize(
    "address",
    [
        "https://www.google.com/search?q=cours+action+total",
        "https://www.google.com/search?q=cours+de+l%27or",
        "https://www.google.com/search?q=restaurant+grenoble",
        "https://example.com/?q=exercices",
        "",
    ],
)
def test_an_ordinary_search_says_nothing(address: str) -> None:
    assert not is_study_search(_page("Résultats", address))


def test_a_timed_test_is_told_from_a_video_player() -> None:
    assert is_exam(_page("Partiel", text="Temps restant 0:42:10\nQuestion 3"))
    assert not is_exam(_page("Leçon 2", text="Temps restant -5:32\nLecture"))


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://moodle.example.fr/mod/quiz/attempt.php?attempt=3", True),
        ("https://canvas.example.edu/courses/12/quizzes/7/take", True),
        # Présentation du quiz, ou correction : on peut réviser.
        ("https://moodle.example.fr/mod/quiz/view.php?id=3", False),
        ("https://moodle.example.fr/mod/quiz/review.php?attempt=3", False),
    ],
)
def test_iris_never_helps_with_a_quiz_of_the_school(address: str, expected: bool) -> None:
    assert is_exam(_page("Quiz 2", address)) is expected


@pytest.mark.parametrize(
    "window_title",
    [
        "QE_Macro_Lecture_chapter4_2026.pdf - Google Chrome",
        "QE_Macro_Lecture_chapter4_2026.pdf et 2 pages de plus - Personnel - Microsoft Edge",
        "MacroLecture4.pdf — Mozilla Firefox",
        "TD3-corrigé.pdf - Adobe Acrobat Reader (64-bit)",
        "chap02 suites.docx - Word",
        "Cours de probabilités.pptx - PowerPoint",
        "exam_1.pdf - Brave",
        "Cours macro chapitre 4 - Google Docs - Google Chrome",
        "TD3 - Word",
        "Diaporama PowerPoint  -  Cours4.pptx",
        "Fiche de révision SES - OneNote",
        "TP2.ipynb - Colab - Google Chrome",
        "Chapitre 3 - Coffre - Obsidian v1.6.7",
        "Bac blanc maths.pdf - Google Chrome",
        "Lab1_2019.pdf - Google Chrome",
        "3-TD-algebre-Relationnelle_version-feuille.pdf - Google Chrome",
        "QEMACRO2026Fall_problemset2.pdf - Google Chrome",
        "Livret-dexercices.pdf - Google Chrome",
        "HW03_Take_Home_Assignment_2026.pdf - Google Chrome",
    ],
)
def test_the_name_of_a_document_is_enough(window_title: str) -> None:
    assert is_course_file(window_title)


@pytest.mark.parametrize(
    "window_title",
    [
        "Rapport_exercice_2024.pdf - Google Chrome",
        "contrat-de-location.pdf - Google Chrome",
        "facture_2026_12.pdf - Microsoft Edge",
        "CV_Gaston.docx - Word",
        "chèque.pdf - Google Chrome",
        "Cours de la bourse - Google Chrome",
        "Cours de la bourse.docx - Word",
        "exam results - Google Chrome",
        "Document1 - Word",
        "Révision des prix.docx - Word",
        "2024 TD Ameritrade.pdf - Google Chrome",
        "lab results.pdf - Google Chrome",
        "Assignment agreement.pdf - Google Chrome",
    ],
)
def test_an_ordinary_file_or_a_web_page_must_be_read_first(window_title: str) -> None:
    assert not is_course_file(window_title)


@pytest.mark.parametrize(
    ("window_title", "expected"),
    [
        ("Lab1_2019.pdf - Google Chrome", True),
        ("18-SQL3-Exercices-2024.pdf - Google Chrome", True),
        ("TD3 - Word", True),
        ("Macro_Lecture_chapter4_2026.pdf - Google Chrome", False),
        ("Rapport_exercice_2024.pdf - Google Chrome", False),
        ("Lab 1 - Google Chrome", False),
    ],
)
def test_a_sheet_of_exercises_is_told_from_a_lesson(window_title: str, expected: bool) -> None:
    assert is_exercise_file(window_title) is expected
