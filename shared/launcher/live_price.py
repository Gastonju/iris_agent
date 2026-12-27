"""Lien vers le cours en direct d'un titre, sur le site d'une bourse.

Iris n'a que des cours de la veille : montrer ceux du jour demande un accord avec une bourse. Celle
de Tradegate, à Berlin, les montre sur son site, avec le seul code ISIN dans l'adresse.
"""

from __future__ import annotations

import re
from html import escape

from PySide6.QtWidgets import QLabel

from shared.i18n import tr
from shared.launcher.widgets import make_rich_text
from shared.ui_theme.theme import Theme

_PAGE = "https://www.tradegatebsx.com/orderbuch.php?lang=en&isin={isin}"
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def build_live_link(theme: Theme, isin: str) -> QLabel | None:
    """Phrase et lien à cliquer. Rien n'est demandé au site avant.

    Args:
        theme: Thème actif.
        isin: Code du titre.

    Returns:
        `None` si ce n'est pas un code ISIN.
    """
    if not _ISIN.fullmatch(isin):
        return None
    link = (
        f'<a href="{escape(_PAGE.format(isin=isin))}" style="color: {theme.teal}">'
        f"{escape(tr('Voir le cours en direct'))}</a>"
    )
    explained = tr(
        "Ouvre dans ton navigateur la page de la bourse Tradegate, à Berlin : en euros, en "
        "anglais. Elle verra quel titre tu regardes."
    )
    return make_rich_text(f"{link} · {escape(explained)}", theme.slate_500, size=11)
