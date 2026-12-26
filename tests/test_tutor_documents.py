"""Un seul cours à partir d'un PDF, de ce qui a été dit, de photos et d'un texte."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from modules.tutor import course_documents
from modules.tutor.course import part_from, pdf_key, text_key, with_figures
from modules.tutor.course_documents import (
    CourseDocuments,
    DocumentError,
    course_from_documents,
)
from modules.tutor.teacher import Teacher
from modules.tutor.teacher_rules import SPOKEN_MARK
from shared.ask_ai import AiError, AiProblem
from shared.pdf_text.pdf_file import PdfError
from tests._pdf_files import sentence, write_pdf
from tests._tutor_scene import FakeAi

_SOLOW = "Solow model: capital accumulation, saving rate and depreciation per worker."
_PHILLIPS = "Phillips curve: inflation, unemployment and expectations of households."
_TRADE = "Comparative advantage: exports, imports and tariffs between countries."
_SAID = (
    "Bonjour à tous, on commence.\n"
    "Le capital per worker depends on the saving rate and on depreciation.\n"
    "Une remarque sur rien de précis.\n"
    "When unemployment falls, inflation rises, et les households le savent.\n"
    "Les tariffs freinent les imports et les exports."
)


@pytest.fixture
def pdf(qt_app: QApplication, tmp_path: Path) -> Path:
    del qt_app
    return write_pdf(tmp_path / "Macro_cours.pdf", *map(sentence, (_SOLOW, _PHILLIPS, _TRADE)))


def _photo(path: Path, size: tuple[int, int] = (640, 480)) -> Path:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    assert image.save(str(path))
    return path


def _ai_sees(monkeypatch: pytest.MonkeyPatch, *answers: str | AiError) -> list[int]:
    """Ce que l'IA dit de chaque photo, et le nombre de photos de chaque demande."""
    asked: list[int] = []

    def explain(figures: Any, context: Any, cancelled: Any) -> dict[int, str]:
        del cancelled
        assert len(figures) == len(context)
        asked.append(len(figures))
        for figure in figures:
            assert figure.draw(QSizeF(300, 300)).width() <= 300
        if isinstance(answers[0], AiError):
            raise answers[0]
        return {n: str(text) for n, text in enumerate(answers, start=1)}

    monkeypatch.setattr(course_documents, "explain_figures", explain)
    return asked


def _printed(monkeypatch: pytest.MonkeyPatch, *texts: str) -> None:
    monkeypatch.setattr(
        course_documents, "read_pictures", lambda pictures: [*texts][: len(pictures)]
    )


# ─── Reconnaître le même cours ───────────────────────────────────────────────


def test_a_document_alone_is_the_same_course_as_before(pdf: Path) -> None:
    assert CourseDocuments(pdf=pdf).key == pdf_key(pdf)
    assert CourseDocuments(text="Mon cours").key == text_key("Mon cours")


def test_adding_a_recording_makes_another_course(pdf: Path) -> None:
    alone, heard = CourseDocuments(pdf=pdf), CourseDocuments(pdf=pdf, spoken=("Bonjour.",))
    other = CourseDocuments(pdf=pdf, spoken=("Bonsoir.",))
    assert len({alone.key, heard.key, other.key}) == 3
    assert heard.key == CourseDocuments(pdf=pdf, spoken=("Bonjour.",)).key


def test_a_missing_file_is_told(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        _ = CourseDocuments(photos=(tmp_path / "partie.jpg",)).key


# ─── Ranger à côté de la bonne page ──────────────────────────────────────────


def test_each_paragraph_joins_the_page_it_talks_about(pdf: Path) -> None:
    course = course_from_documents(CourseDocuments(pdf=pdf, spoken=(_SAID,)))
    solow, phillips, trade = course.pages
    assert course.is_numbered and course.title == "Macro cours" and course.pdf == str(pdf)
    assert "saving rate and on depreciation" in solow
    assert "When unemployment falls" in phillips
    assert "Les tariffs freinent" in trade
    # Rien ne se perd, et une remarque sans rapport reste près de ce qui la précède.
    assert "Bonjour à tous" in solow and "Une remarque" in solow + phillips
    assert "\n".join(course.pages).count(SPOKEN_MARK) == 5


def test_the_order_of_the_lecture_is_kept(pdf: Path) -> None:
    """« capital » redit à la fin ne renvoie pas à la première page."""
    said = f"{_SAID}\nOn retrouve ici le capital, vu au début."
    course = course_from_documents(CourseDocuments(pdf=pdf, spoken=(said,)))
    assert "On retrouve ici" in course.pages[2]


def test_the_diagrams_of_a_combined_course_are_still_looked_at(
    pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    course = course_from_documents(CourseDocuments(pdf=pdf, spoken=(_SAID,)))
    opened: list[Any] = []

    class _Figures:
        def explain(self, pages: Any, **_: Any) -> None:
            opened.append(list(pages))

        def added_to(self, texts: Any) -> tuple[str, ...]:
            return tuple(texts)

    monkeypatch.setattr("modules.tutor.course.figures_of", lambda _: _Figures())
    assert with_figures(course, 1) == course
    assert opened == [[1, 2, 3]]


def test_a_long_speech_on_few_pages_is_read_to_the_end(pdf: Path) -> None:
    """Sinon l'IA s'arrêterait au milieu d'une page, sans le dire."""
    # Des lettres, pas des numéros : une ligne qui ne change que de numéro passe pour un en-tête.
    names = [f"{chr(97 + n // 26)}{chr(97 + n % 26)}" for n in range(200)]
    long = "\n".join(f"Phrase {name} : the saving rate and capital, encore." for name in names)
    course = course_from_documents(CourseDocuments(pdf=pdf, spoken=(long,)))
    assert not course.is_numbered and course.pdf == ""
    assert "Phrase hr" in "\n".join(course.pages)
    first, read = 1, ""
    while (part := part_from(course, first)) is not None:
        read, first = read + part.text, part.last + 1
    assert all(f"Phrase {name} " in read for name in names)
    assert "Phillips curve" in read


def test_without_a_pdf_everything_follows_in_order() -> None:
    documents = CourseDocuments(
        title="Conférence", spoken=("Un.\nDeux.", "Trois."), text="Mes notes"
    )
    course = course_from_documents(documents)
    assert course.title == "Conférence" and not course.is_numbered
    assert course.pages == (
        f"Mes notes\n{SPOKEN_MARK} Un.\n{SPOKEN_MARK} Deux.\n{SPOKEN_MARK} Trois.",
    )


def test_an_unreadable_pdf_is_told(qt_app: QApplication, tmp_path: Path) -> None:
    del qt_app
    path = tmp_path / "faux.pdf"
    path.write_bytes(b"pas un PDF")
    with pytest.raises(PdfError):
        course_from_documents(CourseDocuments(pdf=path, spoken=(_SAID,)))


# ─── Photos ──────────────────────────────────────────────────────────────────


def test_a_photo_joins_the_page_it_shows(
    pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = _ai_sees(
        monkeypatch, "Des exports qui dépassent les imports.", "Une courbe : inflation."
    )
    _printed(monkeypatch, "tariffs", "unemployment")
    photos = (_photo(tmp_path / "a.jpg"), _photo(tmp_path / "b.png"))
    course = course_from_documents(CourseDocuments(pdf=pdf, photos=photos))
    assert "⟦Schéma : Une courbe : inflation.⟧" in course.pages[1]
    assert "tariffs\n⟦Schéma : Des exports" in course.pages[2]
    # Une seule demande, quel que soit le nombre de photos.
    assert asked == [2]


def test_photos_alone_make_a_course(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ai_sees(monkeypatch, "Un schéma.", "")
    _printed(monkeypatch, "Le tableau", "")
    photos = (_photo(tmp_path / "a.jpg"), _photo(tmp_path / "b.jpg"))
    course = course_from_documents(CourseDocuments(title="Photos de cours", photos=photos))
    assert course.title == "Photos de cours"
    assert course.pages == ("Le tableau\n⟦Schéma : Un schéma.⟧",)


def test_photos_that_teach_nothing_are_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ai_sees(monkeypatch, "")
    _printed(monkeypatch, "")
    with pytest.raises(DocumentError, match="rien à apprendre"):
        course_from_documents(CourseDocuments(photos=(_photo(tmp_path / "a.jpg"),)))


def test_the_signs_on_a_decorative_photo_do_not_make_a_course(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ai_sees(monkeypatch, "")
    _printed(monkeypatch, "0101101001011010 82 125 % 0110100101101001 Vision du futur 0101101001")
    with pytest.raises(DocumentError, match="rien à apprendre"):
        course_from_documents(CourseDocuments(photos=(_photo(tmp_path / "a.jpg"),)))


def test_a_page_of_text_is_kept_even_if_the_ai_sees_no_diagram(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = "Le prix d'une obligation baisse quand le taux du marché monte, car " + "le coupon " * 9
    _ai_sees(monkeypatch, "")
    _printed(monkeypatch, page)
    documents = CourseDocuments(title="Photo", photos=(_photo(tmp_path / "a.jpg"),))
    assert course_from_documents(documents).pages[0].startswith("Le prix d'une obligation")


def test_a_file_that_is_not_a_photo_is_told(tmp_path: Path) -> None:
    path = tmp_path / "faux.jpg"
    path.write_bytes(b"pas une photo")
    with pytest.raises(DocumentError, match="ouvrir une de tes photos"):
        course_from_documents(CourseDocuments(photos=(path,)))


@pytest.mark.parametrize("printed", ["Une page de livre, où tout est écrit en toutes lettres.", ""])
def test_without_the_ai_the_text_of_a_photo_is_enough(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, printed: str
) -> None:
    _ai_sees(monkeypatch, AiError(AiProblem.OFFLINE))
    _printed(monkeypatch, printed)
    documents = CourseDocuments(title="Photos", photos=(_photo(tmp_path / "a.jpg"),))
    if printed:
        assert course_from_documents(documents).pages == (printed,)
        return
    # Une photo sans texte serait oubliée en silence.
    with pytest.raises(AiError):
        course_from_documents(documents)


# ─── Ce que l'IA doit savoir ─────────────────────────────────────────────────


@pytest.mark.parametrize("is_spoken", [True, False])
def test_the_ai_is_warned_of_misheard_words_only_when_needed(is_spoken: bool) -> None:
    ai = FakeAi({"answer": "x"})
    teacher = Teacher("fr", ai)
    text = f"{SPOKEN_MARK} Le capital." if is_spoken else "Le capital."
    teacher._ask("Règle.", text, {"properties": {"answer": {}}})
    assert ("entend parfois un mot pour un autre" in ai.rules[0]) is is_spoken
