"""Tests de la lecture des pages scannées, dont le vrai lecteur de Windows quand il est là."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text import scanned_pages
from shared.pdf_text.scanned_pages import picture_reader, read_scanned_pages
from tests._pdf_files import sentence, write_pdf


class _FakeReader:
    """Donne la taille de l'image, et peut arrêter la lecture."""

    def __init__(self, cancelled: Event | None = None) -> None:
        self._cancelled = cancelled

    def read(self, picture: QImage) -> str:
        if self._cancelled is not None:
            self._cancelled.set()
        return f"{picture.width()} x {picture.height()}"


def _opened(path: Path) -> QPdfDocument:
    document = QPdfDocument()
    document.load(str(path))
    return document


def test_every_page_gets_its_own_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scanned_pages, "picture_reader", _FakeReader)
    monkeypatch.setattr(
        scanned_pages, "_picture_of", lambda _, page: QImage(page, 1, QImage.Format.Format_Mono)
    )
    document = _opened(write_pdf(tmp_path / "scan.pdf", ""))
    pages = [2, 3, 5, 7, 8, 9]
    assert read_scanned_pages(document, pages) == {page: f"{page} x 1" for page in pages}


def test_a_huge_page_is_drawn_small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scanned_pages, "picture_reader", _FakeReader)
    monkeypatch.setattr(scanned_pages, "_MAX_SIDE_PX", 421)
    document = _opened(write_pdf(tmp_path / "scan.pdf", ""))
    # Une page A4 fait 595 x 842 points.
    assert read_scanned_pages(document, [0]) == {0: "298 x 421"}


def test_reading_stops_when_cancelled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cancelled = Event()
    monkeypatch.setattr(scanned_pages, "picture_reader", lambda: _FakeReader(cancelled))
    document = _opened(write_pdf(tmp_path / "livre.pdf", *[""] * 9))
    assert len(read_scanned_pages(document, range(9), cancelled)) < 9


def test_a_computer_without_a_reader_reads_nothing(tmp_path: Path) -> None:
    document = _opened(write_pdf(tmp_path / "scan.pdf", ""))
    assert read_scanned_pages(document, [0]) == {}


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_other_systems_have_no_reader_yet(system: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scanned_pages.platform, "system", lambda: system)
    assert picture_reader() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Lecteur de Windows")
def test_windows_reads_several_pages_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pythoncom

    monkeypatch.setattr(scanned_pages, "picture_reader", picture_reader)
    path = write_pdf(tmp_path / "scan.pdf", *[sentence("The Solow model explains growth.")] * 6)

    def read() -> dict[int, str]:
        # Le fil de l'Aide à la lecture : Windows y refuse les appels qui attendent.
        pythoncom.CoInitialize()
        try:
            return read_scanned_pages(_opened(path), range(6))
        finally:
            pythoncom.CoUninitialize()

    with ThreadPoolExecutor(1) as thread:
        texts = thread.submit(read).result()
    if not texts:
        pytest.skip("Aucune langue de lecture installée sur ce Windows")
    assert texts == dict.fromkeys(range(6), "The Solow model explains growth.")
