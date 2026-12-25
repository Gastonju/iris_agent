"""Tests des schémas d'une page web : les trouver, écarter les photos, les faire expliquer."""

from __future__ import annotations

from threading import Event

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from shared.ask_ai import AiError, AiProblem
from shared.web_figures import WebFigures, web_figures
from shared.web_images import WebImage, images_of
from tests._figure_ai import use_figure_ai
from tests._web_site import diagram_png, photo_png, use_web_site

_PAGE = "https://cours.test/biologie/cellule"


@pytest.fixture(autouse=True)
def _with_fonts(qt_app: QApplication) -> None:
    """Le numéro de chaque image est écrit dessus."""


# ─── Trouver les images ───────────────────────────────────────────────────────


def _addresses(html: str) -> list[str]:
    return [image.address for image in images_of(html, _PAGE)]


def test_an_image_has_its_full_address_and_its_caption() -> None:
    html = """
    <img src="/a.png" alt="Une  cellule">
    <figure><img src="b.png" alt="b"><figcaption>La <b>mitose</b>,
      en quatre étapes</figcaption></figure>
    <img src="https://images.test/c.png">
    """
    assert images_of(html, _PAGE) == [
        WebImage("https://cours.test/a.png", "Une cellule"),
        WebImage("https://cours.test/biologie/b.png", "La mitose, en quatre étapes"),
        WebImage("https://images.test/c.png"),
    ]


@pytest.mark.parametrize("scope", ["article", "main"])
def test_only_the_images_of_the_article_count(scope: str) -> None:
    html = f"""
    <nav><img src="menu.png"></nav><img src="bandeau.png">
    <{scope}><img src="schema.png"><aside><img src="pub.png"></aside></{scope}>
    <footer><img src="pied.png"></footer>
    """
    assert _addresses(html) == ["https://cours.test/biologie/schema.png"]


@pytest.mark.parametrize(
    ("image", "chosen"),
    [
        ('src="vide.gif" data-src="vraie.png"', "vraie.png"),
        ('src="data:image/gif;base64,R0lG" data-src="vraie.png"', "vraie.png"),
        ('srcset="a.png 400w, b.png 1300w, c.png 3000w" src="a.png"', "b.png"),
        ('srcset="a.png 400w, b.png 900w" src="a.png"', "b.png"),
        ('srcset="a.png 1x, b.png 2x" src="a.png"', "a.png"),
        ('src="dessin.svg"', None),
        ('src="photo.png" width="64" height="64"', None),
        ('src="photo.png" width="100%"', "photo.png"),
        ('src="https://["', None),
        ("alt='rien'", None),
    ],
)
def test_the_address_of_an_image(image: str, chosen: str | None) -> None:
    expected = [] if chosen is None else [f"https://cours.test/biologie/{chosen}"]
    assert _addresses(f"<img {image}>") == expected


def test_an_image_shown_twice_counts_once() -> None:
    assert len(_addresses('<img src="a.png"><img src="b.png"><img src="a.png">')) == 2


def test_the_page_may_change_where_its_addresses_start() -> None:
    assert _addresses('<base href="/v2/"><img src="a.png">') == ["https://cours.test/v2/a.png"]


# ─── Expliquer ────────────────────────────────────────────────────────────────


def _site(
    monkeypatch: pytest.MonkeyPatch, *images: bytes, captions: bool = False
) -> list[httpx.Request]:
    """Page qui montre ces images. Renvoie les demandes reçues par le site."""
    files = {f"https://cours.test/biologie/{n}.png": data for n, data in enumerate(images, 1)}
    html = ""
    for n in range(1, len(images) + 1):
        caption = f"<figcaption>Une longue légende, numéro {n}.</figcaption>" if captions else ""
        html += f'<figure><img src="{n}.png">{caption}</figure>'
    files[_PAGE] = f"<article>{html}</article>".encode()
    return use_web_site(monkeypatch, files)


def test_only_the_diagrams_of_a_page_are_shown_to_the_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    requests = _site(monkeypatch, photo_png(), diagram_png(), photo_png(300, 300))
    found = WebFigures(_PAGE)
    assert found.is_missing and len(requests) == 0
    found.explain()
    assert (found.pages, found.seen, ai.asked) == ({2}, {2}, [[2]])
    assert not found.is_missing
    # Résumer, puis expliquer : rien de nouveau, ni au site ni à l'IA.
    found.explain()
    assert (len(requests), len(ai.asked)) == (4, 1)
    # Une question sur une image fait aussi regarder les photos.
    found.explain({0})
    assert ai.asked == [[2], [1, 3]]


def test_a_question_that_is_not_about_an_image_looks_at_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ai = use_figure_ai(monkeypatch)
    requests = _site(monkeypatch, diagram_png())
    WebFigures(_PAGE).explain(set())
    assert (len(requests), ai.asked) == (0, [])


def test_an_explanation_follows_the_caption_of_its_image(monkeypatch: pytest.MonkeyPatch) -> None:
    use_figure_ai(monkeypatch)
    _site(monkeypatch, diagram_png(), diagram_png(500, 300), captions=True)
    found = WebFigures(_PAGE)
    found.explain()
    text = "Le début. Une longue légende, numéro 1. La suite, sans la seconde légende."
    [explained] = found.added_to([text])
    assert explained == (
        "Le début. Une longue légende, numéro 1.\n"
        "⟦Schéma : La courbe 1 monte puis redescend.⟧\n"
        "La suite, sans la seconde légende.\n"
        "⟦Schéma : La courbe 2 monte puis redescend.⟧"
    )
    assert found.added_to([explained]) == (explained,)
    assert found.added_to([]) == ()


def test_a_site_that_refuses_is_asked_again_later(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    use_web_site(monkeypatch, {})
    found = WebFigures(_PAGE)
    found.explain()
    assert found.is_missing and found.pages == frozenset()
    _site(monkeypatch, diagram_png())
    found.explain()
    assert not found.is_missing and ai.asked == [[1]]


def test_a_login_screen_is_not_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    login = "https://cours.test/connexion"
    files = {
        _PAGE: httpx.Response(302, headers={"Location": login}),
        login: b'<img src="logo.png">',
        "https://cours.test/logo.png": diagram_png(),
    }
    requests = use_web_site(monkeypatch, files)
    found = WebFigures(_PAGE)
    found.explain()
    assert (found.is_missing, len(requests), ai.asked) == (True, 2, [])


def test_the_same_page_at_its_secure_address_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    secure = f"{_PAGE}/"
    files = {
        _PAGE.replace("https", "http"): httpx.Response(301, headers={"Location": secure}),
        secure: b'<img src="/a.png">',
        "https://cours.test/a.png": diagram_png(),
    }
    use_web_site(monkeypatch, files)
    WebFigures(_PAGE.replace("https", "http")).explain()
    assert ai.asked == [[1]]


def test_a_page_without_any_image_is_not_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    _site(monkeypatch)
    found = WebFigures(_PAGE)
    found.explain()
    assert (found.is_missing, found.pages, ai.asked) == (False, frozenset(), [])


def test_an_image_that_is_not_one_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    vector = b"<svg xmlns='http://www.w3.org/2000/svg' width='400' height='300'></svg>"
    _site(monkeypatch, b"pas une image", vector, diagram_png(150, 100), b"", diagram_png())
    found = WebFigures(_PAGE)
    found.explain()
    assert ai.asked == [[1]]


def test_the_ai_can_be_asked_again_after_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch, AiError(AiProblem.OFFLINE))
    requests = _site(monkeypatch, diagram_png())
    found = WebFigures(_PAGE)
    with pytest.raises(AiError):
        found.explain()
    found.explain()
    assert (ai.asked, len(requests)) == ([[1]], 2)


def test_nothing_is_kept_of_a_cancelled_search(monkeypatch: pytest.MonkeyPatch) -> None:
    ai = use_figure_ai(monkeypatch)
    _site(monkeypatch, diagram_png())
    found, cancelled = WebFigures(_PAGE), Event()
    cancelled.set()
    found.explain(cancelled=cancelled)
    assert found.is_missing and ai.asked == []


def test_a_page_is_remembered() -> None:
    assert web_figures(_PAGE) is web_figures(_PAGE)
    assert web_figures(_PAGE) is not web_figures(f"{_PAGE}?page=2")
