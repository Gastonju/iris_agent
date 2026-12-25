"""Images d'une page web, lues dans son code : leur adresse et leur légende.

Le code vient d'Internet : il n'est que lu, jamais exécuté.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

# Plus petit, c'est une icône, un portrait ou un bouton.
MIN_WIDTH_PX, MIN_HEIGHT_PX = 200, 120
# Assez pour lire un schéma. Certains sites proposent aussi une version bien plus lourde.
_ENOUGH_WIDTH_PX = 1200
# Menus, publicités et liens vers d'autres articles.
_ASIDE_TAGS = frozenset({"nav", "aside", "footer"})
_SCOPE_TAGS = ("article", "main")
_COUNTED_TAGS = _ASIDE_TAGS | {*_SCOPE_TAGS, "figure", "figcaption"}
# Une image qui se charge au défilement garde sa vraie adresse à part.
_SET_ATTRIBUTES = ("data-srcset", "srcset")
_ADDRESS_ATTRIBUTES = ("data-src", "data-original", "data-lazy-src", "src")
_UNREADABLE_SUFFIXES = (".svg", ".ico", ".avif")


@dataclass(frozen=True)
class WebImage:
    """Image d'une page. `caption` est sa légende, ou le texte qui la remplace."""

    address: str = field(repr=False)
    caption: str = field(default="", repr=False)


def images_of(html: str, address: str) -> list[WebImage]:
    """Images de l'article, ou de toute la page si elle n'en indique pas, dans l'ordre.

    Args:
        html: Code de la page.
        address: Son adresse, pour compléter celles des images.
    """
    parser = _ImageParser(address)
    parser.feed(html)
    parser.close()
    for scope in _SCOPE_TAGS:
        inside = [image for image, scopes in parser.images if scope in scopes]
        if inside:
            return _without_repeats(inside)
    return _without_repeats([image for image, _ in parser.images])


def _without_repeats(images: list[WebImage]) -> list[WebImage]:
    return list({image.address: image for image in reversed(images)}.values())[::-1]


class _ImageParser(HTMLParser):
    def __init__(self, address: str) -> None:
        super().__init__()
        self.images: list[tuple[WebImage, frozenset[str]]] = []
        self._address = address
        self._open: Counter[str] = Counter()
        # Images de la `<figure>` en cours, et sa légende.
        self._figure_start = 0
        self._caption: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "figure":
            self._figure_start, self._caption = len(self.images), []
        if tag in _COUNTED_TAGS:
            self._open[tag] += 1
        elif tag == "base":
            self._address = urljoin(self._address, dict(attrs).get("href") or "")
        elif tag == "img" and not any(self._open[aside] for aside in _ASIDE_TAGS):
            values = {name: value or "" for name, value in attrs}
            address = _address_in(values)
            if address and not _is_declared_small(values):
                image = WebImage(urljoin(self._address, address), _one_line(values.get("alt", "")))
                self.images.append((image, frozenset(+self._open)))

    def handle_endtag(self, tag: str) -> None:
        if self._open[tag] > 0:
            self._open[tag] -= 1
        caption = _one_line("".join(self._caption))
        if tag == "figure" and caption:
            for index in range(self._figure_start, len(self.images)):
                image, scopes = self.images[index]
                self.images[index] = replace(image, caption=caption), scopes

    def handle_data(self, data: str) -> None:
        if self._open["figcaption"]:
            self._caption.append(data)


def _address_in(values: Mapping[str, str]) -> str:
    """Adresse de l'image, vide si Iris ne saurait pas la lire."""
    choices = [_best_of(values.get(name, "")) for name in _SET_ATTRIBUTES]
    choices += [values.get(name, "").strip() for name in _ADDRESS_ATTRIBUTES]
    for address in choices:
        try:
            path = urlsplit(address).path.lower()
        except ValueError:
            continue
        if address and not address.startswith("data:") and not path.endswith(_UNREADABLE_SUFFIXES):
            return address
    return ""


def _best_of(srcset: str) -> str:
    """La plus petite image assez large d'une liste « a.png 400w, b.png 1200w »."""
    sizes = []
    for choice in srcset.split(", "):
        address, _, size = choice.strip().rstrip(",").rpartition(" ")
        if address and size.endswith("w") and size[:-1].isdecimal():
            sizes.append((int(size[:-1]), address.strip()))
    enough = [choice for choice in sizes if choice[0] >= _ENOUGH_WIDTH_PX]
    return min(enough)[1] if enough else max(sizes, default=(0, ""))[1]


def _is_declared_small(values: Mapping[str, str]) -> bool:
    width, height = values.get("width", ""), values.get("height", "")
    return (width.isdecimal() and int(width) < MIN_WIDTH_PX) or (
        height.isdecimal() and int(height) < MIN_HEIGHT_PX
    )


def _one_line(text: str) -> str:
    return " ".join(text.split())
