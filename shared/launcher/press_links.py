"""Liens vers des articles de presse : Iris donne le titre et le site, jamais le texte."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape
from urllib.parse import urlencode

from PySide6.QtWidgets import QLabel

from shared.i18n import long_date, tr
from shared.launcher.news_controls import HeadlineItem
from shared.launcher.widgets import make_rich_text
from shared.ui_theme.theme import Theme

_NEWS_SEARCH = "https://news.google.com/search"


def make_headline(theme: Theme, headline: HeadlineItem) -> QLabel:
    """Titre d'un article, à ouvrir d'un clic, avec son site et son jour.

    Args:
        theme: Thème actif.
        headline: L'article.
    """
    link = _link(theme, headline.title, headline.address)
    origin = escape(f"{headline.site}, {long_date(headline.day)}")
    return make_rich_text(f"{link} · {origin}", theme.slate_500, size=12)


def make_company_press(theme: Theme, name: str, headlines: Iterable[HeadlineItem]) -> list[QLabel]:
    """Articles qui citent une société, puis un lien pour en chercher d'autres.

    Iris lit peu de titres sur les petites sociétés : la recherche s'ouvre dans le navigateur, et
    seulement si la personne clique.

    Args:
        theme: Thème actif.
        name: Nom de la société.
        headlines: Articles trouvés cette semaine.
    """
    address = f"{_NEWS_SEARCH}?{urlencode({'q': name})}"
    search = _link(theme, tr("Chercher des articles sur {name}").format(name=name), address)
    return [
        *(make_headline(theme, headline) for headline in headlines),
        make_rich_text(search, theme.slate_500, size=12),
    ]


def _link(theme: Theme, text: str, address: str) -> str:
    return f'<a href="{escape(address)}" style="color: {theme.teal}">{escape(text)}</a>'
