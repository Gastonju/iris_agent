"""Reconnaître un lecteur PDF à son nom de programme ou au titre de sa fenêtre."""

from __future__ import annotations

_PDF_TITLE_MARK = ".pdf"
# Lecteurs PDF dont le titre de fenêtre n'affiche pas toujours le nom du fichier.
_PDF_READER_PROCESSES: frozenset[str] = frozenset(
    {
        "acrobat.exe",
        "acrord32.exe",
        "foxitpdfreader.exe",
        "foxitreader.exe",
        "pdfxedit.exe",
        "sumatrapdf.exe",
    }
)
# Lecteur PDF intégré à Chrome et à Edge (identifiant fixe de Chromium).
CHROMIUM_PDF_VIEWER_URL = "chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/"


def is_pdf_window(process_name: str, title: str) -> bool:
    """Indique si la fenêtre est celle d'un lecteur PDF.

    Args:
        process_name: Nom du programme (ex. `Acrobat.exe`).
        title: Titre de la fenêtre.
    """
    return process_name.lower() in _PDF_READER_PROCESSES or _PDF_TITLE_MARK in title.lower()
