"""Un relevé PDF dont une page est une image : Iris ne dit jamais « juste » à sa place."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from modules.finance_tracker.entities.bank_statement import BalanceCheck, BankStatement
from modules.finance_tracker.use_cases.read_statement import read_statement
from shared.pdf_text import pdf_words
from shared.pdf_text.page_drawing import drawn_page
from shared.pdf_text.pdf_words import pages_without_words
from shared.table_file import read_table_file
from tests._finance import TODAY
from tests._finance_desk import Desk
from tests._finance_screen import found, open_screen, part, statement, two_months
from tests._pdf_files import photo, sentence, table_row, write_pdf
from tests._portfolio import shown_text

_TITLES = table_row(700, (40, "Date"), (110, "Libelle"), (380, "Montant"), (480, "Solde"))
# Une page scannée : du gris là où l'œil lit des lignes.
_PICTURE = photo(60, 500) + "\n" + photo(300, 200)


@pytest.fixture(autouse=True)
def _application(qt_app: QApplication) -> None:
    del qt_app


def _lines(*lines: tuple[str, str, str, str]) -> str:
    """Une page de relevé : jour, libellé, montant, solde."""
    rows = [
        table_row(680 - 14 * rank, (40, day), (110, label), (-420, amount), (-520, balance))
        for rank, (day, label, amount, balance) in enumerate(lines)
    ]
    return "\n".join((_TITLES, *rows))


_FIRST_PAGE = _lines(
    ("03/12/2026", "VIR SALAIRE", "1 850,00", "2 850,00"),
    ("05/12/2026", "PRLV LOYER", "-650,00", "2 200,00"),
    ("08/12/2026", "CARTE BOULANGERIE", "-4,10", "2 195,90"),
    ("12/12/2026", "CARTE CINEMA", "-9,00", "2 186,90"),
)


def _read(path: Path) -> BankStatement:
    rows = read_table_file(path, TODAY)
    return read_statement(rows, TODAY, unread_pages=pages_without_words(path))


def test_a_page_that_shows_something_without_words_is_told(tmp_path: Path) -> None:
    pages = (_FIRST_PAGE, _PICTURE, sentence("Merci de votre confiance."), photo())
    assert pages_without_words(write_pdf(tmp_path / "releve.pdf", *pages)) == (2, 4)


def test_an_empty_page_is_not_a_picture(tmp_path: Path) -> None:
    numbered = write_pdf(tmp_path / "releve.pdf", _FIRST_PAGE, "", sentence("3/3", 40))
    assert pages_without_words(numbered) == ()


def test_a_numbered_picture_is_still_a_picture(tmp_path: Path) -> None:
    numbered = write_pdf(tmp_path / "releve.pdf", _FIRST_PAGE, _PICTURE + "\n" + sentence("2/2", 9))
    assert pages_without_words(numbered) == (2,)


def test_a_page_said_to_be_huge_is_drawn_small(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """À sa taille, l'image d'une page de plusieurs kilomètres remplirait la mémoire."""
    path = write_pdf(tmp_path / "releve.pdf", _PICTURE)
    path.write_bytes(path.read_bytes().replace(b"[0 0 595 842]", b"[0 0 99999 9]"))
    widths = []

    def drawn(document: QPdfDocument, page: int, scale: float) -> QImage:
        image = drawn_page(document, page, scale)
        widths.append(image.width())
        return image

    monkeypatch.setattr(pdf_words, "drawn_page", drawn)
    pages_without_words(path)
    assert widths == [1_000]


def test_a_file_that_does_not_open_has_no_picture(tmp_path: Path) -> None:
    broken = tmp_path / "releve.pdf"
    broken.write_bytes(b"rien d'un PDF")
    assert pages_without_words(broken) == ()


def test_balances_line_by_line_prove_nothing_of_a_picture(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "releve.pdf", _FIRST_PAGE, _PICTURE)
    read = _read(path)
    [only] = read.parts
    assert read.unread_pages == (2,)
    assert len(only.operations) == 4
    # Les lignes lues se suivent, mais rien ne dit que ce sont les dernières.
    assert only.check is BalanceCheck.IMPOSSIBLE
    assert only.closing is None and only.closing_day is None
    assert only.first_day is None and only.last_day is None


def test_written_balances_prove_that_nothing_is_missing(tmp_path: Path) -> None:
    ends = "\n".join(
        (
            sentence("Solde au 30/11/2026 : 1 000,00", 780),
            _FIRST_PAGE,
            sentence("Nouveau solde au 12/12/2026 : 2 186,90", 580),
        )
    )
    read = _read(write_pdf(tmp_path / "releve.pdf", ends, _PICTURE))
    [only] = read.parts
    # L'image est une publicité : le compte tombe juste sans elle.
    assert read.unread_pages == ()
    assert only.check is BalanceCheck.RIGHT
    assert only.closing == Decimal("2186.90")
    assert only.last_day == date(2026, 12, 12)


def test_written_balances_tell_how_much_is_missing(tmp_path: Path) -> None:
    ends = "\n".join(
        (
            sentence("Solde au 30/11/2026 : 1 000,00", 780),
            _FIRST_PAGE,
            sentence("Nouveau solde au 28/12/2026 : 2 100,00", 580),
        )
    )
    read = _read(write_pdf(tmp_path / "releve.pdf", ends, _PICTURE))
    [only] = read.parts
    assert read.unread_pages == (2,)
    assert only.check is BalanceCheck.WRONG
    assert only.gap == Decimal("86.90")


def test_a_statement_without_picture_changes_nothing(tmp_path: Path) -> None:
    read = _read(write_pdf(tmp_path / "releve.pdf", _FIRST_PAGE))
    [only] = read.parts
    assert read.unread_pages == ()
    assert only.check is BalanceCheck.RIGHT
    assert only.closing == Decimal("2186.90")


def test_the_module_looks_for_pictures_by_itself(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    finance = desk.open()
    finance.read_file(write_pdf(tmp_path / "releve.pdf", _FIRST_PAGE, _PICTURE))
    desk.later.go()
    assert finance.statement is not None
    assert finance.statement.unread_pages == (2,)
    # Une autre réponse de la personne ne le fait pas oublier.
    finance.choose_day_order(month_first=False)
    desk.later.go()
    assert finance.statement is not None
    assert finance.statement.unread_pages == (2,)


@pytest.mark.parametrize(
    ("pages", "text"),
    [
        ((2,), "La page 2 de ce fichier est une image : Iris ne l'a pas lue."),
        ((2, 4), "Les pages 2, 4 de ce fichier sont des images : Iris ne les a pas lues."),
    ],
)
def test_the_screen_warns_before_anything_else(pages: tuple[int, ...], text: str) -> None:
    finance = two_months()
    finance.usual[0] = "main"
    screen = open_screen(finance)
    read = statement(part(found(date(2026, 12, 3), "BOULANGERIE", "-3.20")), unread_pages=pages)
    finance.show_statement(read)
    shown = shown_text(screen)
    assert text in shown
    assert shown.index(text) < shown.index("BOULANGERIE")


def test_the_screen_says_nothing_when_every_page_is_read() -> None:
    finance = two_months()
    finance.usual[0] = "main"
    screen = open_screen(finance)
    finance.show_statement(statement(part(found(date(2026, 12, 3), "BOULANGERIE", "-3.20"))))
    assert "image" not in shown_text(screen)
