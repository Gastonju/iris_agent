"""Ce que l'adresse d'une page web dit de son genre : accueil, messagerie, vidéo, recherche.

L'adresse ne sert qu'ici, sur l'ordinateur : jamais écrite dans un log ni gardée.
"""

from __future__ import annotations

import re
from urllib.parse import SplitResult, parse_qs, urlsplit

# Messages personnels et réunions.
_PRIVATE_SITES = re.compile(
    r"(^|\.)(mail\.\w+|chat\.google|outlook(\.\w+)?|gmail|web\.whatsapp|whatsapp|messenger|telegram|discord|slack"
    r"|teams(\.\w+)?|meet\.google|zoom|messages\.google|instagram|facebook)\.\w+$",
    re.IGNORECASE,
)
_VIDEO_SITES = re.compile(r"(^|\.)(youtube|vimeo|dailymotion|twitch)\.\w+$", re.IGNORECASE)
_SEARCH_ENGINES = re.compile(
    r"(^|\.)(google|bing|duckduckgo|ecosia|qwant|yahoo|startpage|brave|youtube)\.\w+(\.\w+)?$",
    re.IGNORECASE,
)
_SEARCH_FIELDS = ("q", "search_query", "p")


def split_address(address: str) -> SplitResult:
    """Découpe une adresse, même sans « https:// ». Vide si elle est mal formée."""
    try:
        parts = urlsplit(address if "://" in address else f"https://{address}")
        # Une adresse mal formée ne se voit parfois qu'ici.
        _ = parts.hostname
    except ValueError:
        return urlsplit("")
    return parts


def has_path(parts: SplitResult) -> bool:
    """L'adresse va plus loin que l'accueil du site, ou que son choix de langue."""
    return len(parts.path.strip("/")) > len("fr-fr") or bool(parts.query)


def is_home_page(address: str) -> bool:
    """Page d'accueil d'un site. Faux pour un document sans adresse."""
    parts = split_address(address)
    return bool(parts.hostname) and not has_path(parts)


def is_private(address: str) -> bool:
    """Messagerie, réseau social ou réunion : Iris n'y cherche rien."""
    return _PRIVATE_SITES.search(split_address(address).hostname or "") is not None


def is_video(address: str) -> bool:
    """Page d'un site de vidéos : son texte parle surtout des autres vidéos."""
    return _VIDEO_SITES.search(split_address(address).hostname or "") is not None


def searched_words(address: str) -> str:
    """Mots cherchés dans un moteur de recherche, vide ailleurs."""
    parts = split_address(address)
    if not _SEARCH_ENGINES.search(parts.hostname or ""):
        return ""
    fields = parse_qs(parts.query)
    return next((fields[name][0] for name in _SEARCH_FIELDS if name in fields), "")
