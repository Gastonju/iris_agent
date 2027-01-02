"""Tests de la lecture d'un fichier PDF, et de l'adresse qui y mène."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text import pdf_file
from shared.pdf_text.pdf_file import PdfError, PdfProblem, local_pdf, read_pdf
from shared.pdf_text.scanned_pages import PrintedText
from tests._pdf_files import sentence, write_pdf


def test_each_page_is_read_and_a_picture_stays_empty(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "cours.pdf",
        sentence("The Solow model explains growth."),
        "",
        sentence("The last page."),
    )
    assert read_pdf(path) == ("The Solow model explains growth.", "", "The last page.")


def test_a_very_long_book_is_only_read_at_its_beginning(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "livre.pdf", *[sentence("A page of this long book.")] * 5)
    assert len(read_pdf(path, max_pages=2)) == 2
    assert len(read_pdf(path, max_pages=None)) == 5


_LONG_TEXT = "Every sentence of this page is real text, and there is far more of it than below " * 2


def _read_as_pictures(monkeypatch: pytest.MonkeyPatch, text: str) -> list[int]:
    """Donne `text` à chaque page lue comme une image, et note lesquelles le sont."""
    read: list[int] = []

    def read_scanned(_: QPdfDocument, pages: Sequence[int]) -> dict[int, PrintedText]:
        read.extend(pages)
        return dict.fromkeys(pages, PrintedText(text))

    monkeypatch.setattr(pdf_file, "read_scanned_pages", read_scanned)
    return read


def test_a_scanned_page_is_read_among_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = _read_as_pictures(monkeypatch, "Table 1.1: Structure of the first pillar\r\n")
    pages = (sentence(_LONG_TEXT), sentence("22"), sentence("A short but real title"))
    first, second, third = read_pdf(write_pdf(tmp_path / "cours.pdf", *pages))
    assert (first, third) == (_LONG_TEXT.strip(), "A short but real title")
    assert second == "Table 1.1: Structure of the first pillar"
    assert read == [1]


def test_a_mark_on_every_page_does_not_hide_a_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _read_as_pictures(monkeypatch, _LONG_TEXT)
    scan = write_pdf(tmp_path / "scan.pdf", *[sentence("Scanned with a phone, page 1")] * 2)
    assert read_pdf(scan) == (_LONG_TEXT.strip(),) * 2


def test_a_scanned_book_never_keeps_all_its_pictures_in_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qt ne les oublie qu'en fermant le fichier : il est rouvert de temps en temps."""
    opened: list[QPdfDocument] = []
    groups: list[list[int]] = []

    def read_scanned(document: QPdfDocument, pages: Sequence[int]) -> dict[int, PrintedText]:
        assert all(known.status() is QPdfDocument.Status.Null for known in opened)
        assert document.status() is QPdfDocument.Status.Ready
        opened.append(document)
        groups.append(list(pages))
        return {page: PrintedText(f"{page} : {_LONG_TEXT}") for page in pages}

    monkeypatch.setattr(pdf_file, "read_scanned_pages", read_scanned)
    monkeypatch.setattr(pdf_file, "_SCANNED_AT_ONCE", 2)
    book = write_pdf(tmp_path / "livre.pdf", *[""] * 5)
    for pdf in (book, book.read_bytes()):
        assert read_pdf(pdf) == tuple(f"{page} : {_LONG_TEXT}".strip() for page in range(5))
        assert groups == [[0, 1], [2, 3], [4]]
        opened.clear()
        groups.clear()


def test_a_real_title_is_better_than_its_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _read_as_pictures(monkeypatch, "Economie de la croissance . 1")
    title = "Economics of long-run growth"
    assert read_pdf(write_pdf(tmp_path / "titre.pdf", sentence(title))) == (title,)


def test_a_scan_without_readable_text_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PdfError) as failure:
        read_pdf(write_pdf(tmp_path / "scan.pdf", "", ""))
    assert failure.value.problem is PdfProblem.SCANNED


@pytest.mark.parametrize("content", [b"", b"pas un PDF", b"%PDF-1.4\n%%EOF"])
def test_a_damaged_file_is_named_without_its_content(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "secret.pdf"
    path.write_bytes(content)
    with pytest.raises(PdfError) as failure:
        read_pdf(path)
    assert failure.value.problem is PdfProblem.UNREADABLE
    assert "secret" not in str(failure.value)


def test_a_missing_file_is_unreadable(tmp_path: Path) -> None:
    with pytest.raises(PdfError) as failure:
        read_pdf(tmp_path / "parti.pdf")
    assert failure.value.problem is PdfProblem.UNREADABLE


def test_a_hyphen_at_the_end_of_a_line_and_odd_signs() -> None:
    assert pdf_file._clean("cross\ufffe\r\ncountry") == "cross-country"
    assert pdf_file._clean(" un\x00deux\r\ntrois ") == "un deux\ntrois"


def test_the_address_of_a_browser_leads_to_the_file(tmp_path: Path) -> None:
    path = tmp_path / "Cours n°4 (été).PDF"
    path.touch()
    if path.drive:
        assert local_pdf(path.as_uri()) == path
        assert local_pdf(f"{path.as_uri()}#page=3") == path


@pytest.mark.parametrize(
    "address",
    [
        "",
        "https://example.org/cours.pdf",
        "file://serveur/partage/cours.pdf",
        "file:///C:/dossier/absent.pdf",
        "chrome-extension://abc/file:///C:/cours.pdf",
    ],
)
def test_any_other_address_is_refused(address: str) -> None:
    assert local_pdf(address) is None


def test_another_kind_of_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.touch()
    assert local_pdf(path.as_uri()) is None
