"""Tests de l'affichage de Writing Coach : vagues, pastille, panneau, thème, langue."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from modules.writing_coach import review_panel
from modules.writing_coach.ai_review import AiState, AiStatus
from modules.writing_coach.faults import Fault, Severity
from modules.writing_coach.severity_look import severity_color
from modules.writing_coach.text_field import Mark
from modules.writing_coach.views import AppliedView, ReviewActions, ReviewView
from modules.writing_coach.watcher import ATTACHMENT_KEY, Review
from modules.writing_coach.writing_coach import WritingCoach, _saved_keys
from shared.app_settings import SettingsStore
from shared.ask_ai import PROBLEM_MESSAGES, AiProblem
from shared.i18n.translator import tr, translator
from shared.mail_advice import MailAdvice
from shared.module_status import ModuleStatus
from shared.screen_area import ScreenBox, to_logical
from shared.ui_theme.theme import LIGHT, THEMES, theme_manager
from tests._writing_coach_scene import (
    CLEAN,
    FAULT,
    REVIEW,
    TEXT,
    MakeCoach,
    SpyWatcher,
    button,
    click_badge,
    labels,
    nothing_was_sent,  # noqa: F401
    run_commands,
    show,
    texts,
)

_FRENCH_WORDS = {
    "l'ia",
    "ton",
    "texte",
    "faute",
    "fautes",
    "réessayer",
    "une",
    "les",
    "avec",
    "trop",
}
_NO_ACTION = ReviewActions(
    apply=lambda _changes: None,
    copy=lambda _text: None,
    ignore=lambda _key: None,
    ask_ai=lambda: None,
    show_rewrite=lambda _shows: None,
)


@pytest.fixture
def coach(make_coach: MakeCoach) -> WritingCoach:
    """L'IA est déjà refusée : elle a ses propres tests (`test_writing_coach_ai.py`)."""
    return make_coach(ai_allowed=False)


def test_faults_show_the_waves_and_the_badge(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    assert coach.underlines.isVisible()
    assert coach.badge.isVisible()
    assert not coach.panel.window.isVisible()
    assert coach.badge.accessibleName() == "1 faute"
    show(coach, None)
    assert not coach.underlines.isVisible()
    assert not coach.badge.isVisible()


def test_nothing_is_shown_on_a_clean_text(coach: WritingCoach) -> None:
    show(coach, CLEAN)
    assert not coach.underlines.isVisible()
    assert not coach.badge.isVisible()


def test_no_window_takes_the_focus_or_the_clicks(coach: WritingCoach) -> None:
    for window in (coach.underlines, coach.badge, coach.panel.window):
        assert window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert coach.underlines.windowFlags() & Qt.WindowType.WindowTransparentForInput


def test_the_badge_stays_in_the_corner_or_above_a_one_line_field(coach: WritingCoach) -> None:
    coach.badge.show_count(3, Severity.LIGHT, QRectF(100, 100, 500, 300))
    corner = coach.badge.geometry()
    assert 100 < corner.center().x() < 600
    assert 100 < corner.center().y() < 400
    coach.badge.show_count(3, Severity.LIGHT, QRectF(100, 300, 500, 24))
    assert coach.badge.geometry().center().y() < 300


def test_waves_are_drawn_only_under_the_words(coach: WritingCoach) -> None:
    word = (QRectF(110, 120, 60, 20), Severity.SERIOUS)
    coach.underlines.show_under([word], QRectF(100, 100, 200, 80))
    picture = coach.underlines.grab().toImage()
    ratio = picture.devicePixelRatio()
    rows, columns = range(picture.height()), range(picture.width())
    drawn = [
        (x / ratio, y / ratio) for y in rows for x in columns if picture.pixelColor(x, y).alpha()
    ]
    # `grab` rend un fond opaque : seule la couleur distingue alors les vagues.
    if len(drawn) == picture.width() * picture.height():
        drawn = [
            (x / ratio, y / ratio)
            for y in rows
            for x in columns
            if picture.pixelColor(x, y).red() - picture.pixelColor(x, y).green() > 60
        ]
    assert drawn
    assert all(8 <= x <= 72 and 36 <= y <= 44 for x, y in drawn)


def test_a_click_on_the_badge_opens_then_closes_the_panel(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    click_badge(coach)
    assert coach.panel.window.isVisible()
    shown = texts(coach)
    for expected in ("1 faute", "envoi → envoie", "Accord.", "je vous envoie ça"):
        assert expected in shown
    click_badge(coach)
    assert not coach.panel.window.isVisible()


def test_the_panel_is_not_rebuilt_when_only_the_place_changes(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    click_badge(coach)
    before = labels(coach)[0]
    show(coach, Review(TEXT, REVIEW.passage, (FAULT,), (), ScreenBox(0, 0, 500, 300)))
    assert labels(coach)[0] is before
    show(coach, CLEAN)
    assert texts(coach) == ["Aucune faute dans ton texte."]


def test_copy_puts_the_corrected_text_in_the_clipboard(
    coach: WritingCoach, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Jamais le vrai presse-papiers : il contient peut-être quelque chose d'utile.
    copied: list[str] = []
    monkeypatch.setattr(review_panel, "_copy", copied.append)
    show(coach, REVIEW)
    click_badge(coach)
    button(coach, "Copier").click()
    assert copied == ["je vous envoie ça"]
    assert button(coach, "Copié").isEnabled()


def test_apply_corrects_once_and_says_so(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    click_badge(coach)
    apply_button = button(coach, "Appliquer")
    apply_button.click()
    apply_button.click()
    assert not coach.badge.isVisible()
    watcher = SpyWatcher()
    run_commands(coach, watcher)
    assert watcher.applied == [(TEXT, (FAULT,))]
    assert texts(coach) == ["Texte remplacé dans ton brouillon."]
    # La relecture qui suit confirme : le message de réussite reste.
    show(coach, None)
    show(coach, CLEAN)
    assert texts(coach) == ["Texte remplacé dans ton brouillon."]


def test_a_failed_correction_is_explained_and_can_be_retried(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    click_badge(coach)
    button(coach, "Appliquer").click()
    run_commands(coach, SpyWatcher(done=False))
    assert any("n'a pas pu tout corriger" in text for text in texts(coach))
    assert button(coach, "Appliquer").isEnabled()
    assert coach.badge.isVisible()
    show(coach, None)
    button(coach, "Appliquer").click()
    run_commands(coach, SpyWatcher(done=False))
    assert button(coach, "Appliquer").isEnabled()


def test_a_real_click_can_replace_the_button_that_was_clicked(
    qt_app: QApplication, coach: WritingCoach
) -> None:
    """Correcteur en redémarrage : le refus refait le panneau pendant le clic lui-même."""
    show(coach, REVIEW)
    click_badge(coach)
    coach._status = ModuleStatus.STARTING
    QTest.mouseClick(button(coach, "Appliquer"), Qt.MouseButton.LeftButton)
    qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert any("n'a pas pu tout corriger" in text for text in texts(coach))


def test_text_from_other_apps_is_never_read_as_html(coach: WritingCoach) -> None:
    html = "<img src='http://x.invalid/a.png'>"
    fault = Fault(0, html, f"{html}!", html, "k")
    show(coach, Review(html, (0, len(html)), (fault,), (), REVIEW.area))
    click_badge(coach)
    assert {label.textFormat() for label in labels(coach)} == {Qt.TextFormat.PlainText}


def test_physical_pixels_become_logical_pixels(qt_app: QApplication) -> None:
    screen = QGuiApplication.primaryScreen()
    origin, ratio = screen.geometry().topLeft(), screen.devicePixelRatio()
    box = ScreenBox(origin.x() + 100, origin.y() + 60, 200, 40)
    logical = to_logical(box, screen)
    assert logical.x() == pytest.approx(origin.x() + 100 / ratio)
    assert logical.width() == pytest.approx(200 / ratio)


# ─── Gravité ──────────────────────────────────────────────────────────────────


_MISTAKES = [severity for severity in Severity if severity is not Severity.TONE]
_ALL_COLORS = {severity_color(severity, THEMES["light"]).lower() for severity in Severity}


def _colors(picture: QImage) -> set[str]:
    rows, columns = range(picture.height()), range(picture.width())
    return {picture.pixelColor(x, y).name() for y in rows for x in columns}


@pytest.mark.parametrize("name", list(THEMES))
def test_every_severity_has_its_own_color(name: str) -> None:
    assert len({severity_color(severity, THEMES[name]) for severity in Severity}) == len(Severity)


@pytest.mark.parametrize("severity", _MISTAKES)
def test_a_wave_has_the_color_of_its_fault(coach: WritingCoach, severity: Severity) -> None:
    theme_manager.set_theme("dark")
    word = (QRectF(110, 120, 60, 20), severity)
    coach.underlines.show_under([word], QRectF(100, 100, 200, 80))
    expected = severity_color(severity, THEMES["light"]).lower()
    drawn = _colors(coach.underlines.grab().toImage())
    assert drawn & _ALL_COLORS == {expected}


def test_the_badge_and_the_panel_take_the_color_of_the_worst_fault(coach: WritingCoach) -> None:
    theme = theme_manager.current
    light = replace(FAULT, start=3, wrong="vous", fix="vôus", severity=Severity.LIGHT)
    medium = replace(FAULT, severity=Severity.MEDIUM)
    show(coach, replace(REVIEW, faults=(light, medium)))
    medium_color = severity_color(Severity.MEDIUM, theme).lower()
    assert _colors(coach.badge.grab().toImage()) & _ALL_COLORS == {medium_color}
    click_badge(coach)
    styles = {label.text(): label.styleSheet() for label in labels(coach)}
    assert severity_color(Severity.MEDIUM, theme) in styles["2 fautes"]
    assert severity_color(Severity.MEDIUM, theme) in styles["Faute moyenne"]
    assert severity_color(Severity.LIGHT, theme) in styles["Faute légère"]
    show(coach, replace(REVIEW, faults=(light,)))
    light_color = severity_color(Severity.LIGHT, theme).lower()
    assert _colors(coach.badge.grab().toImage()) & _ALL_COLORS == {light_color}


# ─── Pièce jointe oubliée ─────────────────────────────────────────────────────

_MISSING = "Pièce jointe absente"
_ADDED = "Pièce jointe ajoutée. C'est bon."
_FORGOTTEN = MailAdvice(has_attachment=False)


def test_a_forgotten_attachment_shows_a_clip_and_a_card(coach: WritingCoach) -> None:
    orange = theme_manager.current.orange.lower()
    show(coach, REVIEW)
    assert orange not in _colors(coach.badge.grab().toImage())
    show(coach, replace(REVIEW, mail=_FORGOTTEN))
    assert orange in _colors(coach.badge.grab().toImage())
    assert coach.badge.accessibleName() == f"{_MISSING}. 1 faute"
    click_badge(coach)
    assert {_MISSING, "envoi → envoie"} <= set(texts(coach))

    show(coach, REVIEW)
    assert _MISSING not in texts(coach)
    assert orange not in _colors(coach.badge.grab().toImage())


def test_a_forgotten_attachment_is_enough_to_show_the_badge(coach: WritingCoach) -> None:
    """Un message court et sans faute n'a sinon pas de pastille."""
    short = replace(CLEAN, text="ci-joint mon CV", passage=(0, 15))
    show(coach, short)
    assert not coach.badge.isVisible()
    show(coach, replace(short, mail=_FORGOTTEN))
    assert coach.badge.isVisible()
    assert not coach.underlines.isVisible()


def test_the_attachment_warning_is_ignored_for_this_mail_only(coach: WritingCoach) -> None:
    show(coach, replace(CLEAN, mail=_FORGOTTEN))
    click_badge(coach)
    button(coach, "Ignorer pour ce mail").click()
    watcher = SpyWatcher()
    run_commands(coach, watcher)
    assert watcher.ignored == [ATTACHMENT_KEY]
    # Rien de gardé : au prochain lancement, la pièce jointe oubliée est de nouveau signalée.
    assert coach.ignored_faults == ()


def test_a_warning_ignored_for_ever_by_an_older_iris_comes_back(tmp_path: Path) -> None:
    settings = SettingsStore(tmp_path / "settings.json")
    settings.set("writing_coach_ignored", [ATTACHMENT_KEY, "IA:si ya"])
    assert _saved_keys(settings) == ("IA:si ya",)


def test_the_warning_stays_after_the_text_is_corrected(coach: WritingCoach) -> None:
    """Comme dans la vidéo : le texte est remplacé, mais le fichier manque toujours."""
    show(coach, replace(REVIEW, mail=_FORGOTTEN))
    click_badge(coach)
    button(coach, "Appliquer").click()
    run_commands(coach, SpyWatcher())
    corrected = "Texte remplacé dans ton brouillon."
    assert texts(coach)[:2] == [corrected, _MISSING]
    show(coach, replace(CLEAN, mail=_FORGOTTEN))
    assert texts(coach)[:2] == [corrected, _MISSING]
    show(coach, replace(CLEAN, mail=MailAdvice(has_attachment=True)))
    assert texts(coach) == [corrected, _ADDED]


# ─── Ton trop familier ────────────────────────────────────────────────────────

_CASUAL_TEXT = "Salut, je vous envoi ça. A+"
_TONE_KEY = "TON:Madame Laurent"
_HELLO = Fault(0, "Salut", "Bonjour Madame Laurent", "", _TONE_KEY, Severity.TONE)
_BYE = Fault(25, "A+", "Bien cordialement", "", _TONE_KEY, Severity.TONE)
_CASUAL = Review(
    _CASUAL_TEXT,
    (0, len(_CASUAL_TEXT)),
    (_HELLO, Fault(15, "envoi", "envoie", "Accord.", "R:envoi"), _BYE),
    (Mark(ScreenBox(80, 60, 50, 20), Severity.TONE),),
    REVIEW.area,
    MailAdvice(recipient="Madame Laurent", greeting="Bonjour Madame Laurent"),
)


def test_a_tone_too_casual_has_its_own_card(coach: WritingCoach) -> None:
    show(coach, _CASUAL)
    click_badge(coach)
    assert coach.panel.window._title_label.text() == "Email Coach"
    assert texts(coach) == [
        "Ton trop familier",
        "« Salut », « A+ » : trop familier pour Madame Laurent.",
        "1 faute",
        "Faute grave",
        "envoi → envoie",
        "Accord.",
        "Version proposée",
        "Bonjour Madame Laurent, je vous envoie ça. Bien cordialement",
    ]
    button(coach, "Appliquer").click()
    watcher = SpyWatcher()
    run_commands(coach, watcher)
    assert watcher.applied == [(_CASUAL_TEXT, _CASUAL.faults)]


def test_casual_words_are_highlighted_not_underlined(coach: WritingCoach) -> None:
    show(coach, replace(_CASUAL, faults=(_HELLO,)))
    image = coach.underlines.grab().toImage()
    inside = image.pixelColor(85, 30)
    assert 0 < inside.alpha() < 255
    amber = QColor(LIGHT.amber)
    assert abs(inside.hue() - amber.hue()) < 8
    assert theme_manager.current.amber.lower() in _colors(coach.badge.grab().toImage())
    assert coach.badge.accessibleName() == "Ton trop familier"


def test_the_tone_can_be_accepted_for_one_person(coach: WritingCoach) -> None:
    show(coach, replace(_CASUAL, faults=(_HELLO, _BYE)))
    click_badge(coach)
    button(coach, "Ignorer").click()
    assert coach.ignored_faults == (_TONE_KEY,)


def test_the_card_does_not_invent_a_recipient(coach: WritingCoach) -> None:
    show(coach, replace(_CASUAL, mail=MailAdvice(greeting="Bonjour")))
    click_badge(coach)
    assert "« Salut », « A+ » : trop familier pour ce mail." in texts(coach)


def test_the_title_follows_the_text(coach: WritingCoach) -> None:
    show(coach, _CASUAL)
    click_badge(coach)
    show(coach, REVIEW)
    assert coach.panel.window._title_label.text() == "Writing Coach"


# ─── Langue et thème ──────────────────────────────────────────────────────────


def test_every_text_exists_in_english(coach: WritingCoach) -> None:
    translator.set_language("en")
    show(coach, REVIEW)
    click_badge(coach)
    assert "1 mistake" in texts(coach)
    assert coach.panel.window._footer.text().startswith("Checked on your computer")

    limit = AiState(AiStatus.FAILED, problem=AiProblem.LIMIT_REACHED)
    message = AppliedView(lambda _key: None, _FORGOTTEN, limit)
    unknown = replace(_CASUAL, mail=MailAdvice(has_attachment=True))
    shown = [label.text() for label in message.findChildren(QLabel)]
    states = [AiState(status) for status in AiStatus]
    states += [AiState(AiStatus.FAILED, problem=problem) for problem in AiProblem]
    for review in (replace(REVIEW, mail=_FORGOTTEN), CLEAN, _CASUAL, unknown):
        for ai in states:
            for shows_rewrite in (False, True):
                view = ReviewView(
                    review, ai, _NO_ACTION, shows_rewrite=shows_rewrite, apply_failed=True
                )
                shown += [label.text() for label in view.findChildren(QLabel)]
                shown += [item.text() for item in view.findChildren(QPushButton)]
    assert not _FRENCH_WORDS.intersection(" ".join(shown).lower().split())
    assert {
        "The AI is rewriting your text…",
        "Tone too casual",
        "“Salut”, “A+”: too casual for this email.",
        "Attachment added. You're all set.",
    } <= set(shown)
    assert {tr(message) for message in PROBLEM_MESSAGES.values()} <= set(shown)


@pytest.mark.parametrize("name", list(THEMES))
def test_an_open_panel_follows_the_theme_at_once(coach: WritingCoach, name: str) -> None:
    """Demande de Gaston : les panneaux changent en fonction du thème."""
    theme_manager.set_theme(next(other for other in THEMES if other != name))
    show(coach, REVIEW)
    click_badge(coach)
    theme_manager.set_theme(name)
    theme = THEMES[name]

    window = coach.panel.window
    assert window.grab().toImage().pixelColor(window.width() // 2, 14) == QColor(theme.bg_card)
    assert theme.slate_900 in window._title_label.styleSheet()
    assert theme.teal in button(coach, "Appliquer").styleSheet()
    fault = next(label for label in labels(coach) if label.text() == "envoi → envoie")
    assert theme.slate_900 in fault.styleSheet()
    badge = coach.badge.grab().toImage()
    assert badge.pixelColor(badge.width() // 2, 14) == QColor(theme.bg_card)


def test_the_success_message_follows_the_theme_and_the_language(coach: WritingCoach) -> None:
    show(coach, REVIEW)
    click_badge(coach)
    button(coach, "Appliquer").click()
    run_commands(coach, SpyWatcher())
    theme_manager.set_theme("dark")
    translator.set_language("en")
    message = labels(coach)[0]
    assert message.text() == "Text replaced in your draft."
    assert THEMES["dark"].green_dark in message.styleSheet()
