"""Tests du découpage d'un cours, et du choix des pages qui répondent à une question."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from modules.tutor.course import (
    Course,
    course_from_pdf,
    course_from_text,
    course_from_web,
    pages_around,
    part_about,
    part_from,
    pdf_key,
    pdf_pages,
    text_key,
    with_figures,
)
from shared.ask_ai import AiError, AiProblem
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from tests._figure_ai import use_figure_ai
from tests._pdf_files import curve, sentence, write_pdf
from tests._web_site import diagram_png, use_web_site

# Le numéro de page est écrit sur l'image d'un schéma.
pytestmark = pytest.mark.usefixtures("qt_app")

_FILLER = "Un paragraphe ordinaire du cours. "


def _course(*pages: str) -> Course:
    return Course("clé", "Croissance", pages, is_numbered=True)


# ─── Lecture ──────────────────────────────────────────────────────────────────


def test_a_pdf_becomes_a_course_with_real_page_numbers(tmp_path: Path) -> None:
    pages = (sentence("The first page of the course."), sentence("The second page of it."))
    path = write_pdf(tmp_path / "Macro_Lecture__4.pdf", *pages)
    course = course_from_pdf(pdf_key(path), path)
    assert course.title == "Macro Lecture 4"
    assert course.pages == ("The first page of the course.", "The second page of it.")
    assert course.is_numbered


def test_the_same_file_is_recognized_and_a_new_version_is_not(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "cours.pdf", sentence("Version 1"))
    key = pdf_key(path)
    assert pdf_key(path) == key
    write_pdf(path, sentence("Version 2, plus longue"))
    assert pdf_key(path) != key


def _course_with_figures(tmp_path: Path) -> Course:
    """Trois pages : la première remplit une partie, les deux autres portent une courbe."""
    text = sentence("The Solow model explains growth. " * 220)
    path = write_pdf(tmp_path / "cours.pdf", text, curve(), f"{sentence('Fin')}\n{curve()}")
    return course_from_pdf(pdf_key(path), path)


def test_only_the_figures_of_the_studied_part_are_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = use_figure_ai(monkeypatch)
    course = _course_with_figures(tmp_path)
    part = part_from(course, 1)
    assert part is not None and part.last == 1
    assert with_figures(course, 1).pages == course.pages
    assert ai.asked == []
    explained = with_figures(course, 2)
    assert ai.asked == [[2, 3]]
    following = part_from(explained, 2)
    # Une page faite d'un seul dessin fait maintenant partie du cours.
    assert following is not None and following.first == 2
    assert "[Page 2]\n⟦Schéma : La courbe 2 monte puis redescend.⟧" in following.text


def test_a_course_keeps_its_text_when_its_figures_cannot_be_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    course = _course_with_figures(tmp_path)
    # Sans réponse de l'IA.
    assert with_figures(course, 2) == course
    ai = use_figure_ai(monkeypatch)
    path = Path(course.pdf)
    write_pdf(path, curve())
    assert with_figures(course, 2) == course
    path.unlink()
    assert with_figures(course, 2) == course
    assert with_figures(_course("Un texte"), 1) == _course("Un texte")
    assert ai.asked == []


def test_a_student_who_waits_does_not_wait_for_the_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = use_figure_ai(monkeypatch, AiError(AiProblem.LIMIT_REACHED, retry_after_s=20))
    course = _course_with_figures(tmp_path)
    started = time.monotonic()
    assert with_figures(course, 2, patience_s=0) == course
    assert time.monotonic() - started < 10
    # La lecture du cours entier, plus tard, les regarde.
    assert "La courbe 2 monte" in with_figures(course, 2).pages[1]
    assert ai.asked == [[2, 3]]


def test_a_pdf_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    read: list[Path] = []

    def read_pdf(path: Path, *, cancelled: Event | None) -> tuple[str, ...]:
        del cancelled
        read.append(path)
        return ("Un",)

    monkeypatch.setattr("modules.tutor.course.read_pdf_safely", read_pdf)
    path = tmp_path / "cours.pdf"
    path.write_bytes(b"un")
    assert pdf_pages(path) == pdf_pages(path) == ("Un",)
    assert len(read) == 1
    # Enregistré de nouveau : c'est un autre texte.
    path.write_bytes(b"deux")
    pdf_pages(path)
    assert len(read) == 2


def test_a_pdf_that_cannot_be_read_is_waited_for_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Iris l'a déjà lu d'avance jusqu'à la limite : l'élève n'attend pas cinq minutes de plus."""
    read: list[Path] = []

    def read_pdf(path: Path, *, cancelled: Event | None) -> tuple[str, ...]:
        del cancelled
        read.append(path)
        raise PdfError(PdfProblem.TOO_LONG)

    monkeypatch.setattr("modules.tutor.course.read_pdf_safely", read_pdf)
    path = tmp_path / "cours.pdf"
    path.write_bytes(b"un")
    for readings in (1, 1, 2):
        with pytest.raises(PdfError) as caught:
            pdf_pages(path)
        assert (caught.value.problem, len(read)) == (PdfProblem.TOO_LONG, readings)
    # Une lecture abandonnée ne dit rien du fichier.
    given_up = Event()
    given_up.set()
    path.write_bytes(b"deux")
    for readings in (3, 4):
        with pytest.raises(PdfError):
            pdf_pages(path, given_up)
        assert len(read) == readings


_WEB_COURSE = "https://cours.test/chapitre-4"


def test_a_pdf_open_in_the_browser_is_read_from_its_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = use_figure_ai(monkeypatch)
    data = Path(_course_with_figures(tmp_path).pdf).read_bytes()
    requests = use_web_site(monkeypatch, {_WEB_COURSE: data})
    course = course_from_web("Chapitre 4", "Le texte du navigateur", _WEB_COURSE)
    assert course.is_numbered and len(course.pages) == 3
    assert (course.key, course.pdf) == ("Chapitre 4", _WEB_COURSE)
    explained = with_figures(course, 2)
    assert ai.asked == [[2, 3]]
    assert "La courbe 2 monte" in explained.pages[1]
    # Le texte puis les schémas : un seul téléchargement.
    assert len(requests) == 1


def test_a_lesson_on_a_web_page_gets_its_diagrams(monkeypatch: pytest.MonkeyPatch) -> None:
    use_figure_ai(monkeypatch)
    image = "https://cours.test/a.png"
    use_web_site(monkeypatch, {_WEB_COURSE: b'<img src="/a.png">', image: diagram_png()})
    course = course_from_web("Chapitre 4", "Le texte de la page.", _WEB_COURSE)
    note = "⟦Schéma : La courbe 1 monte puis redescend.⟧"
    assert course.pages == (f"Le texte de la page.\n{note}",)
    assert not course.is_numbered and course.pdf == ""


def test_a_lesson_behind_a_password_keeps_the_text_of_the_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ai = use_figure_ai(monkeypatch)
    use_web_site(monkeypatch, {})
    course = course_from_web("Chapitre 4", "Le texte de la page.", _WEB_COURSE)
    assert course == course_from_text("Chapitre 4", "Chapitre 4", "Le texte de la page.")
    # Le site ne donne plus un PDF déjà étudié.
    studied = replace(_course("Un texte"), pdf=_WEB_COURSE)
    assert with_figures(studied, 1) == studied
    assert ai.asked == []


def test_a_pasted_text_is_cut_between_two_lines() -> None:
    lines = [f"Ligne {n} : {_FILLER}" for n in range(200)]
    text = "\n".join(lines)
    course = course_from_text(text_key(text), "", text)
    assert course.title == lines[0].strip()
    assert not course.is_numbered
    assert len(course.pages) > 1
    # Rien n'est perdu, et aucune ligne n'est coupée en deux.
    assert [line.strip() for page in course.pages for line in page.split("\n")] == [
        line.strip() for line in lines
    ]


def test_a_text_without_any_line_break_is_still_cut() -> None:
    course = course_from_text("clé", "Titre", "a" * 6000)
    assert "".join(course.pages) == "a" * 6000


# ─── Parties ──────────────────────────────────────────────────────────────────


def test_the_parts_cover_the_whole_course_without_repeating() -> None:
    course = _course(*[f"Page {n}. {_FILLER * 60}" for n in range(1, 11)])
    first, seen = 1, []
    while (part := part_from(course, first)) is not None:
        seen += list(range(part.first, part.last + 1))
        assert len(part.text) < 7200
        first = part.last + 1
    assert seen == list(range(1, 11))


def test_an_empty_page_is_skipped_and_the_others_keep_their_number() -> None:
    part = part_from(_course("", "Le modèle de Solow", "", "La productivité"), 1)
    assert part is not None
    assert (part.first, part.last) == (2, 4)
    assert part.text == "[Page 2]\nLe modèle de Solow\n\n[Page 4]\nLa productivité"


def test_a_page_too_long_for_the_ai_is_shortened() -> None:
    part = part_from(_course("mot " * 5000, "suite"), 1)
    assert part is not None
    assert (part.first, part.last) == (1, 1)
    assert len(part.text) < 7200


@pytest.mark.parametrize("page", [1, 5, 9])
def test_the_page_of_a_card_is_always_among_the_pages_explained(page: int) -> None:
    course = _course(*[f"Page {n}. {_FILLER * 30}" for n in range(1, 10)])
    part = pages_around(course, page)
    assert part is not None
    assert f"[Page {page}]" in part.text
    assert len(part.text) < 4200


# ─── Question de l'élève ──────────────────────────────────────────────────────


def test_a_question_finds_the_page_that_speaks_of_it() -> None:
    pages = [f"{_FILLER * 80}" for _ in range(20)]
    pages[14] = "Rent seeking : gagner sans produire. Le rent seeking freine la croissance."
    part = part_about(_course(*pages), 1, "C'est quoi le « rent seeking » ?")
    assert part is not None
    assert "[Page 15]" in part.text


def test_a_question_finds_a_notation() -> None:
    pages = [f"{_FILLER * 80}" for _ in range(20)]
    pages[11] = "Au niveau $k^{*}$, le capital ne bouge plus. On lit $k^{*}$ sur le graphique."
    part = part_about(_course(*pages), 1, "Pourquoi k* ne bouge plus ?")
    assert part is not None
    assert "[Page 12]" in part.text


def test_a_question_about_the_pages_being_studied_stays_there() -> None:
    pages = [f"{_FILLER * 80}" for _ in range(20)]
    pages[1] = f"L'épargne nourrit le capital, et l'épargne vient du revenu. {_FILLER * 60}"
    pages[17] = f"L'épargne, encore : l'épargne mondiale. {_FILLER * 60}"
    course = _course(*pages)
    assert part_about(course, 1, "À quoi sert l'épargne ?") == part_from(course, 1)


def test_a_question_the_course_does_not_answer_has_no_page() -> None:
    assert part_about(_course("Le modèle de Solow"), 1, "Qui a gagné le match ?") is None
