"""Tests du repérage d'un article dans une page web. Textes inventés, rien n'est ouvert."""

from __future__ import annotations

import pytest

from modules.article_reader.web_article import (
    PageTexts,
    article_text,
    is_cut_short,
    may_be_article,
)

ADDRESS = "https://journal.test/2026/12/le-loup-revient"
SECTION = "https://journal.test/monde/"
SENTENCES = (
    "Le loup est revenu dans la vallée après plus de quatre-vingts ans d'absence.",
    "Les bergers demandent des chiens de protection et une aide pour leurs clôtures.",
    "Selon la préfecture, trois meutes vivent maintenant entre les deux massifs.",
    "Une réunion publique doit avoir lieu en janvier dans la salle des fêtes.",
)
STORY = "\n".join(SENTENCES * 5)
# Titres d'une page de rubrique : pas de vraies phrases.
HEADLINES = "\n".join(
    f"Titre numéro {n}\nArticle réservé aux abonnés\nPublié à 10 h {n}" for n in range(60)
)
PRICES = "RENAULT     40,2 €     +1,3 %AIRBUS     170,1 €     +0,9 %SAFRAN     331,2 €     +0,7 %. "


def _page(*articles: str, main: str = "", whole: str = "") -> PageTexts:
    return PageTexts(articles, main, whole or "\n".join((HEADLINES, main, *articles)))


def test_the_article_is_kept_without_the_rest_of_the_page() -> None:
    texts = _page("Une brève sans intérêt.", STORY, main=f"{HEADLINES}\n{STORY}")
    assert article_text(ADDRESS, texts) == STORY


def test_a_page_that_marks_only_its_main_part_is_read() -> None:
    assert article_text(ADDRESS, _page(main=STORY)) == STORY


def test_a_very_simple_page_is_read_whole() -> None:
    assert article_text(ADDRESS, PageTexts((), "", STORY)) == STORY


def test_a_small_related_article_never_hides_the_real_one() -> None:
    related = "\n".join(SENTENCES * 4)
    long_story = "\n".join(SENTENCES * 20)
    assert article_text(ADDRESS, _page(related, main=long_story)) == long_story


@pytest.mark.parametrize(
    "texts",
    [
        _page(HEADLINES, main=HEADLINES),
        _page(PRICES * 40, main=PRICES * 40),
        _page("\n".join(SENTENCES)),
        _page(),
        PageTexts((), "", ""),
    ],
    ids=["titres", "cours de Bourse", "brève", "titres sans repère", "page vide"],
)
def test_an_ordinary_page_is_not_an_article(texts: PageTexts) -> None:
    assert article_text(ADDRESS, texts) == ""


def test_a_section_needs_more_real_sentences_than_a_precise_page() -> None:
    """« /monde/ » mêle des titres et leurs résumés ; un article a parfois autant d'à-côtés."""
    mixed = f"{HEADLINES[:2500]}\n{STORY}"
    assert article_text(ADDRESS, _page(mixed)) != ""
    assert article_text(SECTION, _page(mixed)) == ""


@pytest.mark.parametrize(
    "address",
    [
        "https://journal.test/",
        "https://mail.google.com/mail/u/0/#inbox/abc",
        "https://web.whatsapp.com/send?phone=1",
        "https://www.youtube.com/watch?v=abc",
        "https://www.google.com/search?q=loup",
        "https://fr.wikipedia.org/wiki/Wikip%C3%A9dia:Accueil_principal",
        "https://en.wikipedia.org/wiki/Main_Page",
        "https://en.wikipedia.org/wiki/Talk:Wolf",
        "https://exemple.test/rapport.pdf",
        "https://arxiv.org/pdf/1706.03762",
    ],
)
def test_some_addresses_are_never_articles(address: str) -> None:
    assert not may_be_article(address)
    assert article_text(address, _page(STORY)) == ""


@pytest.mark.parametrize(
    "address",
    [
        "https://fr.wikipedia.org/wiki/Loup",
        "https://en.wikipedia.org/wiki/2001:_A_Space_Odyssey",
        "https://auteur.substack.com/p/le-loup",
    ],
)
def test_other_addresses_may_be_articles(address: str) -> None:
    assert may_be_article(address)


def test_glued_paragraphs_are_separated_again() -> None:
    """Firefox colle les paragraphes ; Iris montre pourtant la phrase d'origine."""
    text = article_text(ADDRESS, _page("Le retour du loup" + "".join(SENTENCES * 5)))
    assert text.split("\n")[1:4] == list(SENTENCES[1:4])


def test_images_leave_no_mark_in_the_text() -> None:
    assert "\ufffc" not in article_text(ADDRESS, _page(STORY.replace("\n", "\n\ufffc\n")))


@pytest.mark.parametrize(
    "notice",
    [
        "Il vous reste 81.32% de cet article à lire. La suite est réservée aux abonnés.",
        "Cet article est réservé aux abonnés.",
        "Pour lire la suite de cet article, abonnez-vous",
        "This post is for paid subscribers",
        "Create an account to read the full story.",
        "Subscribe to continue reading",
        "Want all of The Times? Subscribe.",
    ],
)
def test_a_cut_article_is_recognized(notice: str) -> None:
    assert is_cut_short(PageTexts((STORY,), "", f"{STORY}\n{notice}"))


def test_the_labels_of_other_articles_do_not_count() -> None:
    menu = "S'abonner\nSubscribe\nSign up for our newsletter\nLire la suite\nDéjà abonné ?"
    assert not is_cut_short(_page(STORY, main=f"{HEADLINES}\n{menu}"))


def test_no_text_in_a_repr() -> None:
    assert "loup" not in repr(_page(STORY, main=STORY))
