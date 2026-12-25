"""Tests de la pastille commune : lire, réviser, ou les deux, sur la même page."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.page_corner.corner_card import CardAction
from shared.page_corner.page_corner import PageCorner, PageHelp, Presence, Section
from shared.screen_area import ScreenBox
from shared.side_panel.side_panel import SidePanel

_PDF = (1, "cours.pdf")
_AREA = ScreenBox(0, 0, 1200, 800)


class _Screen:
    """Le coin de la page, et les boutons sur lesquels on a cliqué."""

    def __init__(self) -> None:
        self.clicked: list[str] = []
        self.corner = PageCorner()
        for widget in (self.corner.card, self.corner.pill):
            widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.read = PageHelp(
            _PDF,
            _AREA,
            Presence.PILL,
            (self._action("Résumer"), self._action("Expliquer")),
            text="Je peux résumer ce PDF, ou te l'expliquer.",
            hint="Iris peut lire ce PDF",
            dismiss=self._action("Masquer"),
        )
        self.study = PageHelp(
            _PDF,
            _AREA,
            Presence.PILL,
            (self._action("Un indice"), self._action("Ouvrir le Tutor")),
            text="Je peux t'expliquer cette page et préparer des fiches.",
            hint="Iris t'accompagne sur cette page",
            dismiss=self._action("Ne plus m'accompagner"),
        )
        self.offer = replace(
            self.study,
            presence=Presence.OFFER,
            title="Tu révises « {topic} » ?",
            topic="Macro",
            dismiss=self._action("Pas maintenant"),
        )
        self.on_request = replace(
            self.study,
            presence=Presence.ON_REQUEST,
            actions=(self._action("Réviser avec le Tutor"),),
            dismiss=None,
        )

    def _action(self, label: str) -> CardAction:
        return CardAction(label, lambda: self.clicked.append(label))

    def show(self, *, read: PageHelp | None = None, study: PageHelp | None = None) -> None:
        self.corner.show_help(Section.READ, read)
        self.corner.show_help(Section.STUDY, study)

    @property
    def shown(self) -> str:
        card, pill = self.corner.card.isVisible(), self.corner.pill.isVisible()
        assert not (card and pill)
        return "carte" if card else "pastille" if pill else "rien"

    @property
    def buttons(self) -> list[str]:
        card = self.corner.card
        return [b.text() for b in card.findChildren(QPushButton) if b.isVisibleTo(card)]

    @property
    def texts(self) -> list[str]:
        card = self.corner.card
        labels = (label for label in card.findChildren(QLabel) if label.isVisibleTo(card))
        return [label.text().replace("\u00a0", " ") for label in labels if label.text()]

    def click(self, label: str) -> None:
        card = self.corner.card
        shown = (b for b in card.findChildren(QPushButton) if b.isVisibleTo(card))
        next(button for button in shown if button.text() == label).click()


@pytest.fixture
def screen(qt_app: QApplication) -> Iterator[_Screen]:
    del qt_app
    made = _Screen()
    yield made
    made.show()
    translator.set_language(DEFAULT_LANGUAGE)


def test_a_pdf_that_is_not_a_lesson_only_offers_to_read(screen: _Screen) -> None:
    screen.show(read=screen.read, study=screen.on_request)
    assert screen.shown == "pastille"
    assert screen.corner.pill.toolTip() == "Iris peut lire ce PDF"
    screen.corner.pill.clicked.emit()
    # Réviser reste possible, en plus discret.
    assert screen.buttons == [
        *("Résumer", "Expliquer"),
        *("Réviser avec le Tutor", "Fermer", "Masquer"),
    ]
    assert "Lire" not in screen.texts


def test_a_lesson_on_the_web_only_offers_to_study(screen: _Screen) -> None:
    screen.show(study=screen.study)
    assert screen.corner.pill.toolTip() == "Iris t'accompagne sur cette page"
    screen.corner.pill.clicked.emit()
    assert screen.buttons == [
        *("Un indice", "Ouvrir le Tutor"),
        *("Fermer", "Ne plus m'accompagner"),
    ]


def test_a_lesson_in_pdf_offers_both_under_their_own_title(screen: _Screen) -> None:
    screen.show(read=screen.read, study=screen.study)
    assert screen.shown == "pastille"
    assert screen.corner.pill.toolTip() == "Iris peut t'aider à réviser ou à lire"
    screen.corner.pill.clicked.emit()
    assert screen.texts == [
        "Besoin d'aide ?",
        "Je peux t'aider à réviser cette page, ou à la lire.",
        "Réviser",
        "Lire",
    ]
    assert screen.buttons == [
        *("Un indice", "Ouvrir le Tutor", "Résumer", "Expliquer"),
        *("Fermer", "Masquer"),
    ]


def test_the_offer_to_study_opens_by_itself_and_keeps_the_reading_help(screen: _Screen) -> None:
    screen.show(read=screen.read, study=screen.offer)
    assert screen.shown == "carte"
    assert screen.texts[0] == "Tu révises « Macro » ?"
    assert "Résumer" in screen.buttons
    # « Pas maintenant » ne ferme que l'offre : lire reste possible.
    assert screen.buttons[-1] == "Pas maintenant"
    screen.click("Pas maintenant")
    screen.corner.show_help(Section.STUDY, screen.on_request)
    assert screen.shown == "pastille"


def test_a_question_about_an_exercise_is_asked_alone(screen: _Screen) -> None:
    question = replace(screen.study, presence=Presence.QUESTION, title="Tu bloques ?", dismiss=None)
    screen.show(read=screen.read, study=question)
    assert screen.buttons == ["Un indice", "Ouvrir le Tutor"]
    # Une liste de choix a son refus à part.
    screen.show(study=replace(question, dismiss=screen.offer.dismiss))
    assert screen.buttons == ["Un indice", "Ouvrir le Tutor", "Pas maintenant"]


def test_a_help_on_request_never_shows_anything_alone(screen: _Screen) -> None:
    screen.show(study=screen.on_request)
    assert screen.shown == "rien"


def test_hiding_the_pill_dismisses_both(screen: _Screen) -> None:
    screen.show(read=screen.read, study=screen.study)
    screen.corner.pill.clicked.emit()
    screen.click("Masquer")
    assert screen.clicked == ["Ne plus m'accompagner", "Masquer"]


def test_choosing_closes_the_card(screen: _Screen) -> None:
    screen.show(read=screen.read)
    screen.corner.pill.clicked.emit()
    screen.click("Résumer")
    assert screen.clicked == ["Résumer"]
    assert screen.shown == "pastille"


def test_the_card_closes_by_itself_when_nothing_is_chosen(screen: _Screen) -> None:
    screen.show(read=screen.read)
    screen.corner.pill.clicked.emit()
    screen.corner._menu_timer.stop()
    screen.corner._menu_timer.timeout.emit()
    assert screen.shown == "pastille"


def test_a_help_may_have_quieter_choices(screen: _Screen) -> None:
    links = (screen._action("Expliquer une image"),)
    screen.show(read=replace(screen.read, links=links))
    screen.corner.pill.clicked.emit()
    assert screen.shown == "carte"
    buttons = screen.corner.card.findChildren(QPushButton)
    assert [button.text() for button in buttons] == [
        "Résumer",
        "Expliquer",
        "Expliquer une image",
        "Fermer",
        "Masquer",
    ]
    buttons[2].click()
    assert screen.clicked == ["Expliquer une image"]


@pytest.mark.parametrize("language", ["fr", "en"])
def test_no_link_is_cut(screen: _Screen, language: str) -> None:
    translator.set_language(language)
    links = (screen._action("Expliquer une image"),)
    read = replace(screen.read, links=links)
    for study in (None, screen.on_request, screen.study, screen.offer):
        screen.show(read=read, study=study)
        screen.corner.pill.clicked.emit()
        buttons = screen.corner.card.findChildren(QPushButton)
        # Les grands boutons ont une hauteur fixe, pas les liens.
        shown = [b for b in buttons if b.isVisible() and b.minimumHeight() == 0]
        assert len(shown) >= 2
        assert [b.text() for b in shown if b.width() < b.sizeHint().width()] == []


def test_two_pages_are_never_mixed(screen: _Screen) -> None:
    """Un module remarque le changement de page avant l'autre."""
    screen.show(read=screen.read)
    screen.corner.pill.clicked.emit()
    screen.corner.show_help(Section.STUDY, replace(screen.study, window=(1, "Exercice 1")))
    assert screen.shown == "pastille"
    assert screen.corner.pill.toolTip() == "Iris t'accompagne sur cette page"
    # Retour au PDF, que l'autre module n'a pas eu le temps de quitter.
    screen.corner.show_help(Section.STUDY, None)
    assert screen.corner.pill.toolTip() == "Iris peut lire ce PDF"


def test_an_open_panel_takes_the_place_of_the_pill(screen: _Screen) -> None:
    panel = SidePanel("Aide à la lecture")
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    screen.show(read=screen.read)
    panel.open_on()
    assert screen.shown == "rien"
    panel.dismiss()
    assert screen.shown == "pastille"


def test_everything_is_translated(screen: _Screen) -> None:
    translator.set_language("en")
    screen.show(read=screen.read, study=screen.study)
    assert screen.corner.pill.toolTip() == "Iris can help you study or read"
    screen.corner.pill.clicked.emit()
    shown = [*screen.texts, *screen.buttons]
    assert shown == [
        *("Need help?", "I can help you study this page, or read it.", "Study", "Read"),
        *("A hint", "Open the Tutor", "Summarize", "Explain", "Close", "Hide"),
    ]
