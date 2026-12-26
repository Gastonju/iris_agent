"""Tests du tri d'un cours et des questions : ce qui n'apprend rien ne doit pas passer."""

from __future__ import annotations

import pytest

from modules.tutor.course import Course, part_about, part_from
from modules.tutor.course_text import taught_pages
from modules.tutor.relevance import is_worth_asking
from tests._noisy_course import DRESSING, PAGES

# ─── Tri du cours ─────────────────────────────────────────────────────────────


def test_the_dressing_of_a_course_is_never_sent() -> None:
    kept = "\n".join(taught_pages(PAGES))
    # L'histoire du test t reste : selon la matière, elle peut être à apprendre.
    history = {"Gosset", "1908", "Guinness"}
    assert [word for word in DRESSING if word in kept and word not in history] == []
    assert "Université de Valmont" not in kept


def test_the_lesson_itself_is_kept_whole() -> None:
    kept = taught_pages(PAGES)
    assert len(kept) == len(PAGES)
    assert (kept[0], kept[-1]) == ("", "")
    assert kept[4].startswith("Les deux erreurs possibles")
    assert kept[4].endswith("de réduire les deux à la fois.")
    assert "t = (moyenne observée - valeur de référence)" in kept[6]


@pytest.mark.parametrize(
    "line",
    [
        "Une adresse web commence par https://, suivi du nom du site et du chemin de la page.",
        "Le cours de l'action baisse quand le taux monte.",
        "Le coefficient directeur mesure la pente de la droite.",
        "Image : f(A) est l'ensemble des valeurs prises par f sur A.",
        "La source du courant est un générateur.",
        "En 1929, la crise boursière entraîne une chute de la production.",
    ],
)
def test_a_line_that_teaches_is_never_removed(line: str) -> None:
    pages = (
        "Une première page de cours, sans rien de particulier.",
        f"Une idée\n{line}\nLa suite.",
    )
    assert line in taught_pages(pages)[1]


def test_a_number_inside_a_page_is_not_a_page_number() -> None:
    ideas = "moyenne variance quantile loi test intervalle puissance biais".split()
    middle = "\n".join(["Une phrase."] * 14)
    pages = tuple(
        f"{number}\nLa {idea}\n{idea} : x\n0\n{middle}\n{idea} et suite\nDes {idea}s\nEt {idea}"
        for number, idea in enumerate(ideas, start=1)
    )
    kept = taught_pages(pages)
    assert kept[3].startswith("La loi\nloi : x\n0\n")
    assert kept[3].endswith("Et loi")


def test_a_course_made_only_of_dressing_is_kept() -> None:
    pages = ("Bibliographie\nUn livre.",)
    assert taught_pages(pages) == pages


def test_the_studied_part_skips_the_title_page() -> None:
    part = part_from(Course("clé", "Tests", PAGES, is_numbered=True), 1)
    assert part is not None
    assert (part.first, part.last) == (2, 7)
    assert "Delorme" not in part.text


def test_a_question_about_the_dressing_still_finds_its_page() -> None:
    course = Course("clé", "Tests", PAGES, is_numbered=True)
    part = part_about(course, 1, "Quelle est l'adresse de Claire Delorme ?")
    assert part is not None and "claire.delorme@valmont.example" in part.text


# ─── Tri des questions ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "Qui a publié le test t ?",
        "Qui est l'auteur du cours ?",
        "En quelle année le test t a-t-il été publié ?",
        "Quand le test t a\u2011t\u2011il été introduit ?",
        "Quel statisticien a développé le test t ?",
        "Sous quel pseudonyme Gosset a-t-il signé ?",
        "Pour quelle brasserie Gosset travaillait-il ?",
        "Who introduced the t-test?",
        "In what year was the t-test published?",
        "When was the t-test first published?",
        "Which statistician created the t-test?",
        "De quoi parle ce cours ?",
        "Quel est le titre du chapitre ?",
        "Quel est l'objectif du cours ?",
        "D\u2019après le cours, que mesure alpha ?",
        "What does this lecture explain?",
        "Quel est le résultat de l'exemple 3 ?",
        "Que montre la figure 2 ?",
        "À quoi sert la formule ci-dessus ?",
        "What does Theorem 2.1 say?",
        "Comment le texte définit\u2011il le piège du revenu moyen ?",
        "Qu'est-ce que la recherche de rente selon la définition du cours ?",
        "Quel groupe de pays est mentionné comme illustrant le piège du revenu moyen ?",
        "Quels sont les exemples d'institutions formelles mentionnés ?",
        "How does the text define rent-seeking?",
        "Which countries are mentioned as an example?",
    ],
)
def test_a_question_that_teaches_nothing_is_refused(question: str) -> None:
    assert not is_worth_asking(question, "", names_matter=False)


@pytest.mark.parametrize(
    "question",
    [
        "Quand rejette-t-on l'hypothèse nulle ?",
        "Quand la moyenne observée est loin de la référence, que devient la valeur p ?",
        "Qui verse le coupon d'une obligation ?",
        "Pourquoi le passage de l'état solide à l'état liquide absorbe-t-il de la chaleur ?",
        "Quel est l'effet d'une annonce sur l'évolution du cours de l'action ?",
        "Que devient le cours de l'action quand le taux monte ?",
        "Pourquoi alpha est-il choisi avant de regarder les données ?",
        "Un professeur compare deux classes : quel test choisir ?",
        "Quelles conditions faut-il pour utiliser le test t de Student ?",
        "When do we reject the null hypothesis?",
        "What happens to beta when alpha decreases over the course of a study?",
        "Dans le modèle de Solow, qui décide du taux d'épargne ?",
        "Quelle est la différence entre la valeur p et alpha ?",
        "Quel plan convient à un texte argumentatif ?",
        "Pourquoi le texte de loi l'emporte-t-il sur le contrat ?",
        "Que se passe-t-il si une clause est mentionnée dans un contrat sans être signée ?",
    ],
)
def test_a_question_about_the_subject_is_kept(question: str) -> None:
    assert is_worth_asking(question, "Une réponse.", names_matter=False)


def test_names_and_dates_count_in_a_history_course() -> None:
    question = "En quelle année commence la Révolution française ?"
    assert is_worth_asking(question, "En 1789.", names_matter=True)
    assert not is_worth_asking("Qui est l'auteur du cours ?", "", names_matter=True)


def test_an_answer_that_is_only_a_year_is_refused_outside_history() -> None:
    assert not is_worth_asking("De quand date le test t ?", "En 1908.", names_matter=False)
