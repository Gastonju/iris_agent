"""Tests du podcast : ses épisodes, ce que l'IA en écrit, et comment les voix le disent."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtWidgets import QApplication

from modules.tutor import podcast as podcast_module
from modules.tutor.course import CoursePart
from modules.tutor.outline import Idea, IdeaKind, Theme
from modules.tutor.podcast import (
    Episode,
    Reply,
    as_said,
    episodes_of,
    has_voices,
    listening_to,
    without_symbols,
)
from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem
from shared.voice.voice import SAMPLE_BYTES, SAMPLE_RATE
from tests._tutor_scene import FakeAi, FakeVoice, podcast
from tests._writing_coach_scene import wait_for

_THEME = Theme(
    "Bases",
    "Expliquer un coupon.",
    (
        Idea("Coupon", "Les intérêts, avec un taux φ.", formula="C = φN"),
        Idea("Nominal", "La somme prêtée."),
    ),
)


def _theme(count: int) -> Theme:
    return Theme("Bases", "", tuple(Idea(f"Idée {number}", "") for number in range(count)))


def test_a_long_theme_makes_several_episodes_of_the_same_length() -> None:
    short, long = _theme(5), _theme(11)
    assert episodes_of([short]) == (short,)
    parts = episodes_of([short, long])[1:]
    assert [part.title for part in parts] == ["Bases (1/3)", "Bases (2/3)", "Bases (3/3)"]
    assert [len(part.ideas) for part in parts] == [3, 4, 4]
    assert sum((part.ideas for part in parts), ()) == long.ideas
    assert episodes_of([]) == ()


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Il croît avec un taux φ.", "Il croît avec un taux."),
        ("La part α du capital.", "La part du capital."),
        ("L'été à 30 °C.", "L'été à 30 °C."),
    ],
)
def test_no_greek_letter_is_ever_said(text: str, said: str) -> None:
    assert without_symbols(text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Elle pense que les prix montent.", "Les prix montent."),
        ("Il croit qu\u2019on perd tout.", "On perd tout."),
        ("Elle réalise que tout se tient.", "Tout se tient."),
        ("Il faut que tu attendes.", "Il faut que tu attendes."),
        ("She thinks prices go up.", "Prices go up."),
        ("Elle monte, la température.", "Elle monte, la température."),
        ("great reversal", "Great reversal"),
    ],
)
def test_a_reply_is_said_and_not_told(text: str, said: str) -> None:
    assert as_said(text) == said


def test_an_episode_is_a_talk_then_questions() -> None:
    ai = FakeAi(podcast(1, 2))
    part = CoursePart(1, 1, "Le coupon.")
    episode = Teacher("fr", ai).podcast(_THEME, ["Coupon : confondu avec le prix"], part)
    assert episode.language == "fr"
    # L'accroche, deux scènes de six répliques, et la conclusion.
    assert len(episode.talk) == 1 + 2 * 6 + 1
    assert [reply.is_learner for reply in episode.talk[1:7]] == [True, False] * 3
    texts = [reply.text for reply in episode.talk]
    # L'IA oublie parfois la ponctuation : sans elle, la voix ne s'arrête pas.
    assert texts[0] == "Pourquoi te paie-t-on pour attendre ?"
    assert texts[1] == "C'est quoi, l'idée 1 ?"
    assert texts[4] == "Non, il paie pour s'en servir."
    assert texts[6] == "Le coupon rémunère le prêteur, avec un taux."
    assert [reply.is_question for reply in episode.recall] == [True, False, True, False]
    assert episode.replies == episode.talk + episode.recall
    # Ce que l'IA n'a pas sous les yeux, elle ne le récite pas.
    assert "φ" not in ai.texts[0]
    assert "confondu avec le prix" in ai.texts[0]


def test_an_english_question_has_no_space_before_its_mark() -> None:
    episode = Teacher("en", FakeAi(podcast(1))).podcast(_THEME, [], None)
    assert episode.talk[1].text.endswith("idée 1?")


def test_a_scene_with_a_hole_is_left_out() -> None:
    answer = podcast(1, 2)
    answer["scenes"][0]["guess"] = " "
    episode = Teacher("fr", FakeAi(answer)).podcast(_THEME, [], None)
    assert len(episode.talk) == 1 + 6 + 1
    answer = podcast(1)
    answer["scenes"][0]["guess"] = ""
    with pytest.raises(AiError) as raised:
        Teacher("fr", FakeAi(answer)).podcast(_THEME, [], None)
    assert raised.value.problem is AiProblem.FAILED


def test_the_podcast_never_asks_about_the_author_or_a_date() -> None:
    answer = podcast(1, 2)
    answer["recall"][0]["question"] = "En quelle année a été publié ce modèle ?"
    episode = Teacher("fr", FakeAi(answer)).podcast(_THEME, [], None)
    assert [reply.text for reply in episode.recall][0] == "Que paie l'idée 2 ?"
    # En histoire, une date est à savoir.
    fact = replace(_THEME, ideas=(replace(_THEME.ideas[0], kind=IdeaKind.FACT),))
    kept = Teacher("fr", FakeAi(answer)).podcast(fact, [], None)
    assert len(kept.recall) == 4


def test_a_question_leaves_time_to_think(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(podcast_module, "Voice", FakeVoice)
    talk = (Reply("Voici."), Reply("Ah bon ?", is_learner=True))
    recall = (Reply("Combien ?", is_learner=True, is_question=True), Reply("Cinq."))
    listening = listening_to(Episode(talk, recall, "fr"))
    assert listening.ready_share == 0
    listening.prepare()
    wait_for(qt_app, lambda: listening.is_complete)
    # Une seconde par réplique, un court silence après chacune, et un long après la question.
    seconds = len(listening.sound) / (SAMPLE_RATE * SAMPLE_BYTES)
    assert seconds == pytest.approx(4 + 3 * 0.35 + 5, abs=0.01)
    assert listening.ready_share == pytest.approx(1)
    listening.stop()


def test_a_podcast_needs_both_voices(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    class OneVoice(FakeVoice):
        def speaks(self, language: str, *, with_second: bool = False) -> bool:
            asked.append((language, with_second))
            return not with_second

    monkeypatch.setattr(podcast_module, "Voice", OneVoice)
    assert not has_voices("en")
    assert asked == [("en", True)]
