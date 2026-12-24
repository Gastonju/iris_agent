"""Reconnaître un article dans une page web, et en garder le texte.

Le navigateur dit où est l'article dans la page, mais une liste de titres, un tableau de
cours de Bourse ou une fiche produit portent parfois le même repère : seule la quantité de
vraies phrases les distingue. Rien n'est envoyé ni gardé ici.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from shared.web_address import (
    is_home_page,
    is_private,
    is_video,
    searched_words,
    split_address,
)

# Moins de 160 mots se lisent plus vite que leur résumé.
_MIN_PROSE_CHARS = 1000
# Un petit « article » à côté d'un texte bien plus long n'est qu'une annonce.
_TEASER_FACTOR = 3
# Part de vraies phrases exigée : là où le navigateur annonce un article, puis ailleurs. Plus
# basse quand l'adresse nomme une page précise (« /2026/le-titre ») et non une rubrique.
_MIN_SHARE, _MIN_SHARE_IN_SECTION = 0.3, 0.5
_MIN_SHARE_UNMARKED, _MIN_SHARE_UNMARKED_IN_SECTION = 0.5, 0.7

# Accueil, discussions et pages de service d'un wiki ; fichier PDF, dont le navigateur ne
# donne parfois que les premières pages.
_NOT_AN_ARTICLE = re.compile(r"/wiki/[^/]*:(?!_)|/Main_Page$|\.pdf$|/pdf/", re.IGNORECASE)
_PRECISE_NAME = re.compile(r"[-_.]|\d")

# Pas le point d'un nombre ni d'une adresse.
_SENTENCE_END = re.compile(r"[.!?…]+(?!\w)")
_SENTENCE_CHARS = range(40, 601)
_MIN_SENTENCE_WORDS = 8
# « AccueilActualitésSport » : des boutons collés les uns aux autres. Un titre collé à la
# première phrase est courant dans Firefox.
_GLUED_WORDS = re.compile(r"[a-zà-ÿ0-9%€)»][A-ZÀ-Ý]")
_MAX_GLUED_WORDS = 1

# Une image ou un bouton, au milieu du texte.
_OBJECT_MARK = "\ufffc"
# Firefox colle les paragraphes.
_GLUED_SENTENCES = re.compile(
    r"(?<=[a-zà-ÿ0-9)»”\"%€][.!?…])(?=[A-ZÀ-Ý«“])|(?<=[.!?…][”\"»])(?=[A-ZÀ-Ý«“])"
)
_BLANK_LINES = re.compile(r"[ \t\u00a0]*\n\s*")

# Ce que les journaux écrivent là où ils coupent l'article. « Article réservé aux abonnés »
# seul ne compte pas : il accompagne aussi les titres des autres articles.
_CUT_SHORT = re.compile(
    r"il vous reste [\d.,]+\s?% (de cet article )?[àa] (lire|d[ée]couvrir)"
    r"|la suite est r[ée]serv[ée]e (aux|[àa] nos) abonn[ée]s"
    r"|cet article est r[ée]serv[ée] (aux|[àa] nos) abonn[ée]s"
    r"|(pour|envie de) lire la suite( de (cet|l['’]) ?article)?\s?([?,:]|abonnez)"
    r"|abonnez-vous pour (lire|d[ée]couvrir) la suite"
    r"|(this|the rest of this) (post|article|story|content) is (for|reserved for|only available to)"
    r" (paid |our )?(subscribers|members)"
    r"|(subscribe|sign up|create an account|sign in|log in) to (continue|keep|unlock|read the"
    r" (full|rest))\b"
    r"|want all of [^?\n]{1,40}\? subscribe|keep reading with a|to read the full (story|article)"
    r"|continue reading your article",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PageTexts:
    """Textes d'une page : chaque « article », sa partie principale, et la page entière.

    `main` est vide si la page n'indique pas sa partie principale.
    """

    articles: tuple[str, ...] = field(repr=False)
    main: str = field(repr=False)
    whole: str = field(repr=False)


def may_be_article(address: str) -> bool:
    """Faux si l'adresse suffit à écarter la page : accueil, messagerie, vidéo, recherche, PDF."""
    path = unquote(split_address(address).path)
    return not (
        is_home_page(address)
        or is_private(address)
        or is_video(address)
        or searched_words(address)
        or _NOT_AN_ARTICLE.search(path)
    )


def article_text(address: str, texts: PageTexts) -> str:
    """Texte de l'article affiché, vide si la page n'en est pas un.

    Args:
        address: Adresse de la page.
        texts: Ses textes, tels que le navigateur les donne.
    """
    if not may_be_article(address):
        return ""
    precise = _names_one_page(address)
    text, prose = _richest(texts.articles)
    needed = _MIN_SHARE if precise else _MIN_SHARE_IN_SECTION
    around, prose_around = _richest((texts.main or texts.whole,))
    if prose_around > prose * _TEASER_FACTOR:
        text, prose = around, prose_around
        needed = _MIN_SHARE_UNMARKED if precise else _MIN_SHARE_UNMARKED_IN_SECTION
    return text if prose >= max(_MIN_PROSE_CHARS, needed * len(text)) else ""


def is_cut_short(texts: PageTexts) -> bool:
    """Le journal n'affiche que le début de l'article : la suite est réservée aux abonnés."""
    return any(_CUT_SHORT.search(text) for text in (texts.whole, texts.main, *texts.articles))


def _richest(texts: tuple[str, ...]) -> tuple[str, int]:
    """Texte qui contient le plus de vraies phrases, nettoyé, et leur longueur totale."""
    cleaned = ((text, _prose_chars(text)) for text in map(_clean, texts))
    return max(cleaned, key=lambda pair: pair[1], default=("", 0))


def _clean(text: str) -> str:
    text = text.replace("\r", "\n").replace(_OBJECT_MARK, " ")
    return _BLANK_LINES.sub("\n", _GLUED_SENTENCES.sub("\n", text)).strip()


def _prose_chars(text: str) -> int:
    # Le dernier morceau d'une ligne n'a pas de point : un titre, un bouton.
    pieces = (piece for line in text.split("\n") for piece in _SENTENCE_END.split(line)[:-1])
    return sum(len(piece) for piece in pieces if _is_prose(piece.strip()))


def _is_prose(sentence: str) -> bool:
    words = sentence.split()
    if len(sentence) not in _SENTENCE_CHARS or len(words) < _MIN_SENTENCE_WORDS:
        return False
    if len(_GLUED_WORDS.findall(sentence)) > _MAX_GLUED_WORDS:
        return False
    # Une liste de noms, de titres ou de chiffres n'a presque pas de mots en minuscules.
    return sum(word[0].islower() for word in words) * 2 >= len(words)


def _names_one_page(address: str) -> bool:
    """« /2026/le-titre-de-la-page » plutôt que « /economie/ »."""
    last = split_address(address).path.rstrip("/").rpartition("/")[2]
    return _PRECISE_NAME.search(last) is not None
