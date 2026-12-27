"""Tests du suivi de champ : quand relire, quoi montrer, comment corriger."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import Future
from dataclasses import replace

import pytest

from modules.writing_coach.faults import Fault, Severity
from modules.writing_coach.text_field import Mark
from modules.writing_coach.watcher import ATTACHMENT_KEY, TONE_KEY_START, DraftWatcher, Review
from shared.mail_advice import FamiliarWords, MailAdvice
from shared.screen_area import ScreenBox

_AREA = ScreenBox(0, 0, 500, 300)
_BOX = ScreenBox(10, 10, 40, 20)
_FIXES = (("envoi ", "envoie "), ("si ya", "s'il y a"))


class FakeField:
    """Champ dont le test change le texte, comme le ferait l'utilisateur."""

    def __init__(self, key: str, content: str = "") -> None:
        self.key = key
        self.content: str | None = content
        self.located: Sequence[Fault] = ()
        self.cursor_at = -1
        self.refuses: str | None = None

    def text(self) -> str | None:
        return self.content

    def cursor(self) -> int:
        return max(0, self.cursor_at)

    def area(self) -> ScreenBox | None:
        return _AREA

    def locate(self, text: str, faults: Sequence[Fault]) -> None:
        assert text == self.content
        self.located = faults

    def marks(self) -> tuple[Mark, ...]:
        return tuple(Mark(_BOX, fault.severity) for fault in self.located)

    def replace(self, text: str, fault: Fault) -> bool:
        if text != self.content or fault.wrong == self.refuses:
            return False
        assert text[fault.start : fault.end] == fault.wrong
        self.content = text[: fault.start] + fault.fix + text[fault.end :]
        return True

    def put_cursor(self, text: str, position: int) -> None:
        self.cursor_at = position


class Scene:
    """Un ordinateur miniature : champ actif, horloge et correcteur."""

    def __init__(self) -> None:
        self.active: FakeField | None = None
        self.now = 100.0
        self.asked: list[str] = []
        self.hold = False
        self.waiting: list[tuple[str, Future[tuple[Fault, ...]]]] = []
        self.mail = MailAdvice()
        self.checked_mails: list[str] = []
        self.mail_check_s = 0.0
        self.watcher = DraftWatcher(
            self, self._check, lambda: self.now, check_mail=self._check_mail
        )

    def focused(self) -> FakeField | None:
        return self.active

    def _check(self, text: str) -> Future[tuple[Fault, ...]]:
        self.asked.append(text)
        future: Future[tuple[Fault, ...]] = Future()
        self.waiting.append((text, future))
        if not self.hold:
            self.answer()
        return future

    def _check_mail(self, text: str) -> MailAdvice:
        self.now += self.mail_check_s
        self.checked_mails.append(text)
        return self.mail

    def answer(self) -> None:
        for text, future in self.waiting:
            faults = [
                Fault(text.index(wrong), wrong, fix, "Règle.", wrong)
                for wrong, fix in _FIXES
                if wrong in text
            ]
            future.set_result(tuple(sorted(faults, key=lambda fault: fault.start)))
        self.waiting = []

    def wait(self, seconds: float) -> Review | None:
        self.now += seconds
        self.watcher.tick()
        return self.watcher.tick()

    def write(self, text: str) -> Review | None:
        """Tape `text`, puis attend la fin de la relecture."""
        assert self.active is not None
        self.active.content = text
        self.watcher.tick()
        return self.wait(1)


def _corrected(review: Review) -> str:
    return review.passage_with(review.faults)


@pytest.fixture
def scene() -> Scene:
    made = Scene()
    made.active = FakeField("mail")
    made.watcher.tick()
    return made


def test_faults_appear_after_a_pause_and_not_while_typing(scene: Scene) -> None:
    assert scene.active is not None
    scene.active.content = "je vous envoi mon rapport"
    assert scene.watcher.tick() is None
    assert scene.wait(0.3) is None
    assert scene.asked == []
    review = scene.wait(0.5)
    assert review is not None
    assert [fault.wrong for fault in review.faults] == ["envoi "]
    assert review.marks == (Mark(_BOX, Severity.SERIOUS),)
    assert _corrected(review) == "je vous envoie mon rapport"
    scene.active.content += " e"
    assert scene.watcher.tick() is None


def test_a_click_is_enough_on_a_text_that_was_already_there() -> None:
    """Retour de Gaston : il devait écrire pour voir la pastille."""
    scene = Scene()
    scene.active = FakeField("brouillon", "je vous envoi mon rapport")
    assert scene.watcher.tick() is None
    review = scene.wait(1)
    assert review is not None
    assert [fault.wrong for fault in review.faults] == ["envoi "]


def test_a_click_far_into_a_long_document_checks_what_is_around() -> None:
    scene = Scene()
    lines = [f"Ligne numéro {i} du long document." for i in range(1000)]
    lines[500] = "je vous envoi mon rapport"
    scene.active = FakeField("document", "\n".join(lines))
    scene.active.cursor_at = scene.active.content.index("envoi") if scene.active.content else 0
    scene.watcher.tick()
    review = scene.wait(1)
    assert review is not None
    assert len(scene.asked[-1]) < 7000
    assert "je vous envoie mon rapport" in _corrected(review)


def test_a_clean_text_gives_an_empty_review(scene: Scene) -> None:
    review = scene.write("tout va très bien")
    assert review is not None
    assert review.faults == ()


def test_short_texts_are_not_checked(scene: Scene) -> None:
    assert scene.write("envoi Paris") is None
    assert scene.asked == []


def test_an_answer_about_an_older_text_is_dropped(scene: Scene) -> None:
    scene.hold = True
    assert scene.write("je vous envoi mon rapport") is None
    assert scene.active is not None
    scene.active.content = "je vous écris un mot"
    scene.watcher.tick()
    scene.answer()
    assert scene.watcher.tick() is None
    scene.hold = False
    review = scene.wait(1)
    assert review is not None
    assert (review.text, review.faults) == ("je vous écris un mot", ())


def test_a_failed_check_is_logged_without_the_text_and_does_not_block_the_next(
    scene: Scene, caplog: pytest.LogCaptureFixture
) -> None:
    scene.hold = True
    scene.write("je vous envoi mon rapport")
    scene.waiting.pop()[1].set_exception(RuntimeError("je vous envoi mon rapport"))
    assert scene.watcher.tick() is None
    assert "RuntimeError" in caplog.text
    assert "rapport" not in caplog.text
    scene.hold = False
    review = scene.write("je vous envoi mon beau rapport")
    assert review is not None
    assert len(review.faults) == 1


def test_leaving_the_field_hides_and_coming_back_shows_again(scene: Scene) -> None:
    scene.write("je vous envoi mon rapport")
    mail, scene.active = scene.active, None
    assert scene.watcher.tick() is None
    scene.active = FakeField("objet", "Rapport")
    assert scene.watcher.tick() is None
    assert mail is not None
    # Le lecteur rend un nouvel objet pour le même champ : les fautes y sont relocalisées.
    scene.active = FakeField("mail", mail.content or "")
    review = scene.watcher.tick()
    assert review is not None
    assert review.marks == (Mark(_BOX, Severity.SERIOUS),)
    assert len(scene.asked) == 1


def test_an_unreadable_field_shows_nothing(scene: Scene) -> None:
    scene.write("je vous envoi mon rapport")
    assert scene.active is not None
    scene.active.content = None
    assert scene.watcher.tick() is None


def test_ignored_faults_disappear_here_and_elsewhere(scene: Scene) -> None:
    review = scene.write("je vous envoi ça, dis moi si ya un souci")
    assert review is not None
    assert len(review.faults) == 2
    scene.watcher.ignore("envoi ")
    review = scene.watcher.tick()
    assert review is not None
    assert [fault.wrong for fault in review.faults] == ["si ya"]
    assert _corrected(review) == "je vous envoi ça, dis moi s'il y a un souci"
    assert len(review.marks) == 1
    scene.active = FakeField("autre")
    scene.watcher.tick()
    review = scene.write("je vous envoi autre chose")
    assert review is not None
    assert review.faults == ()


def test_a_fault_ignored_before_or_brought_back(scene: Scene) -> None:
    scene.watcher = DraftWatcher(scene, scene._check, lambda: scene.now, ignored=("envoi ",))
    scene.watcher.tick()
    review = scene.write("je vous envoi mon rapport")
    assert review is not None
    assert review.faults == ()
    scene.watcher.stop_ignoring("envoi ")
    review = scene.watcher.tick()
    assert review is not None
    assert [fault.wrong for fault in review.faults] == ["envoi "]


def test_the_faults_of_the_ai_join_the_others(scene: Scene) -> None:
    review = scene.write("je vous envoi les rapport demain")
    assert review is not None
    found = Fault(18, "rapport", "rapports", "Pluriel.", "IA:rapport")
    scene.watcher.add_faults(review.text, (found,))
    review = scene.watcher.tick()
    assert review is not None
    assert _corrected(review) == "je vous envoie les rapports demain"
    assert len(review.marks) == 2


def test_the_faults_of_the_ai_come_too_late(scene: Scene) -> None:
    review = scene.write("je vous envoi les rapport demain")
    assert review is not None
    late = Fault(18, "rapport", "rapports", "", "IA:rapport")
    scene.write("tout va très bien")
    scene.watcher.add_faults(review.text, (late,))
    review = scene.watcher.tick()
    assert review is not None
    assert review.faults == ()


def test_a_rewriting_is_applied_like_a_correction(scene: Scene) -> None:
    quote = "\n\nLe mar. 3 mars 2026, Paul a écrit :\nmerci"
    review = scene.write(f"Salut Paul,\nje vous envoi ça vite fait{quote}")
    assert review is not None
    line = Fault(12, "je vous envoi ça vite fait", "Je vous envoie ce document.", "", "")
    assert review.passage_with((line,)) == "Salut Paul,\nJe vous envoie ce document."
    assert scene.watcher.apply(review.text, (line,))
    assert scene.active is not None
    assert scene.active.content == f"Salut Paul,\nJe vous envoie ce document.{quote}"


def test_apply_corrects_everything_and_puts_the_cursor_after_our_text(scene: Scene) -> None:
    quote = "\n\nLe mar. 3 mars 2026, Paul a écrit :\nje vous envoi si ya"
    review = scene.write(f"je vous envoi ça, dis moi si ya un souci{quote}")
    assert review is not None
    assert scene.watcher.apply(review.text, review.faults)
    assert scene.active is not None
    wanted = "je vous envoie ça, dis moi s'il y a un souci"
    assert scene.active.content == wanted + quote
    assert scene.active.cursor_at == len(wanted)
    review = scene.wait(1)
    assert review is not None
    assert review.faults == ()


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("je", "je"),
        ("je vous envoi", "je vous envoie "),
        ("je vous envoi ça, dis", "je vous envoie ça, dis"),
        ("je vous envoi ça, dis moi si", "je vous envoie ça, dis moi s'il y a"),
        ("je vous envoi ça, dis moi si ya un", "je vous envoie ça, dis moi s'il y a un"),
    ],
    ids=["avant", "dans la première faute", "entre", "dans la seconde", "après"],
)
def test_the_cursor_stays_where_the_person_was_writing(
    scene: Scene, before: str, after: str
) -> None:
    """Corriger page 12 ne doit pas renvoyer au bout du rapport."""
    review = scene.write("je vous envoi ça, dis moi si ya un souci")
    assert review is not None
    assert scene.active is not None
    scene.active.cursor_at = len(before)
    assert scene.watcher.apply(review.text, review.faults)
    assert (scene.active.content or "")[: scene.active.cursor_at] == after


def test_the_quoted_mail_is_never_sent_to_the_corrector(scene: Scene) -> None:
    scene.write("merci pour tout.\nLe mar. 3 mars 2026, Paul a écrit :\nje vous envoi ça")
    assert scene.asked == ["merci pour tout.\n"]


def test_apply_stops_at_the_first_refusal(scene: Scene) -> None:
    review = scene.write("je vous envoi ça, dis moi si ya un souci")
    assert review is not None
    assert scene.active is not None
    scene.active.refuses = "envoi "
    assert not scene.watcher.apply(review.text, review.faults)
    assert scene.active.content == "je vous envoi ça, dis moi s'il y a un souci"
    left = scene.wait(1)
    assert left is not None
    assert [fault.wrong for fault in left.faults] == ["envoi "]


def test_apply_never_types_when_the_text_or_the_field_changed(scene: Scene) -> None:
    review = scene.write("je vous envoi mon rapport")
    assert review is not None
    mail = scene.active
    assert mail is not None
    mail.content = "je vous envoi mon rapport demain"
    assert not scene.watcher.apply(review.text, review.faults)
    assert mail.content == "je vous envoi mon rapport demain"
    scene.active = FakeField("discussion", "je vous envoi mon rapport")
    assert not scene.watcher.apply(review.text, review.faults)
    scene.active = None
    assert not scene.watcher.apply(review.text, review.faults)


def test_only_the_surroundings_are_checked_in_a_long_document(scene: Scene) -> None:
    lines = [f"Ligne numéro {i} du long document." for i in range(1000)]
    assert scene.active is not None
    scene.active = FakeField("document", "\n".join(lines))
    scene.watcher.tick()
    lines[500] = "je vous envoi mon rapport"
    review = scene.write("\n".join(lines))
    assert review is not None
    assert len(scene.asked[-1]) < 7000
    assert scene.asked[-1].startswith("Ligne")
    assert review.text[review.faults[0].start :].startswith("envoi mon rapport")
    assert "je vous envoie mon rapport" in _corrected(review)
    assert scene.watcher.apply(review.text, review.faults)
    assert "je vous envoie mon rapport" in (scene.active.content or "")


def test_old_fields_are_forgotten(scene: Scene) -> None:
    for i in range(50):
        scene.active = FakeField(f"champ {i}")
        scene.watcher.tick()
    assert len(scene.watcher._drafts) <= 20


def test_a_review_never_shows_the_text_in_logs(scene: Scene) -> None:
    review = scene.write("je vous envoi mon rapport")
    assert review is not None
    assert "envoi" not in repr(review)
    assert "rapport" not in repr(review)


# ─── Conseils sur le mail ─────────────────────────────────────────────────────

_FORGOTTEN = MailAdvice(has_attachment=False)
_TOO_CASUAL = MailAdvice(
    familiar=(FamiliarWords(0, "Salut", "Bonjour Madame Laurent"),),
    recipient="Madame Laurent",
    greeting="Bonjour Madame Laurent",
)


def test_the_warning_goes_away_once_the_file_is_attached(scene: Scene) -> None:
    """Joindre un fichier ne change pas le texte : Iris regarde encore de temps en temps."""
    scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _FORGOTTEN
    review = scene.write("Voici mon rapport ci-joint")
    assert review is not None and review.mail.lacks_attachment

    scene.mail = MailAdvice(has_attachment=True)
    looks = len(scene.checked_mails)
    review = scene.wait(1)
    assert review is not None and review.mail.lacks_attachment
    assert len(scene.checked_mails) == looks
    review = scene.wait(1)
    assert review is not None and review.mail.has_attachment


def test_a_slow_application_is_left_in_peace(scene: Scene) -> None:
    """Regarder un mail fige un peu l'application : jamais plus d'un dixième du temps."""
    scene.mail, scene.mail_check_s = _FORGOTTEN, 1
    scene.write("Voici mon rapport ci-joint")
    looks = len(scene.checked_mails)
    scene.wait(8)
    assert len(scene.checked_mails) == looks
    scene.wait(1)
    assert len(scene.checked_mails) == looks + 1


def _lacks_attachment(review: Review | None) -> bool:
    assert review is not None
    return review.mail.lacks_attachment


def test_a_warning_is_ignored_until_the_end_of_this_mail(scene: Scene) -> None:
    first = scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _FORGOTTEN
    text = "Voici mon rapport ci-joint"
    assert _lacks_attachment(scene.write(text))
    scene.watcher.ignore(ATTACHMENT_KEY)
    assert not _lacks_attachment(scene.wait(3))
    # On continue d'écrire, au début, au milieu ou à la fin : c'est le même mail.
    for text in (f"{text}, avec mes notes", f"Bonjour, {text}, avec mes notes"):
        assert not _lacks_attachment(scene.write(text))

    # Un autre mail ouvert en même temps est prévenu, et revenir au premier ne change rien.
    scene.active = FakeField("autre mail", "Voici la facture ci-joint")
    scene.watcher.tick()
    assert _lacks_attachment(scene.wait(1))
    scene.active = first
    assert not _lacks_attachment(scene.wait(3))


@pytest.mark.parametrize("emptied", [False, True])
def test_the_next_mail_in_the_same_field_is_warned_again(scene: Scene, emptied: bool) -> None:
    scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _FORGOTTEN
    scene.write("Bonjour,\nVoici mon rapport ci-joint pour la réunion de lundi")
    scene.watcher.ignore(ATTACHMENT_KEY)
    if emptied:
        scene.write("")
    review = scene.write("Bonjour,\nLa facture du mois de mars est en pièce jointe")
    assert _lacks_attachment(review)


def test_a_warning_stays_ignored_after_a_correction(scene: Scene) -> None:
    """« Appliquer » peut remplacer tout le texte : c'est toujours le même mail."""
    scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _FORGOTTEN
    text = "je vous envoi mon CV"
    scene.write(text)
    scene.watcher.ignore(ATTACHMENT_KEY)
    everything = Fault(0, text, "Vous trouverez ci-joint mon parcours", "", "IA")
    assert scene.watcher.apply(text, [everything])
    assert not _lacks_attachment(scene.wait(1))


def test_ignoring_without_an_active_field_changes_nothing(scene: Scene) -> None:
    field = scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _FORGOTTEN
    scene.write("Voici mon rapport ci-joint")
    scene.active = None
    scene.watcher.ignore(ATTACHMENT_KEY)
    scene.active = field
    assert _lacks_attachment(scene.wait(3))


def test_the_quoted_mail_does_not_announce_our_file(scene: Scene) -> None:
    """« Ci-joint la facture », dit le mail auquel on répond : c'est son fichier."""
    scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.write("Merci beaucoup Paul\nLe 3 mars à 10:00, Paul a écrit :\nCi-joint la facture")
    assert set(scene.checked_mails) == {"Merci beaucoup Paul\n"}


def test_casual_words_are_shown_with_the_mistakes(scene: Scene) -> None:
    field = scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _TOO_CASUAL
    review = scene.write("Salut, je vous envoi ça")
    assert review is not None
    assert [(fault.wrong, fault.severity) for fault in review.faults] == [
        ("Salut", Severity.TONE),
        ("envoi ", Severity.SERIOUS),
    ]
    assert [fault.wrong for fault in review.familiar_words] == ["Salut"]
    assert [fault.wrong for fault in review.mistakes] == ["envoi "]
    assert review.polite_greeting == "Bonjour Madame Laurent"
    assert len(field.located) == 2


def test_the_tone_is_right_again_for_another_recipient(scene: Scene) -> None:
    """Changer de destinataire ne change pas le texte. Moins pressé que la pièce jointe."""
    field = scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _TOO_CASUAL
    scene.write("Salut, je vous envoie ça")
    scene.mail = MailAdvice()
    looks = len(scene.checked_mails)
    review = scene.wait(5)
    assert review is not None and review.familiar_words
    assert len(scene.checked_mails) == looks
    review = scene.wait(5)
    assert review is not None and not review.faults
    assert not review.polite_greeting
    assert not field.located


def test_the_tone_is_accepted_for_one_person_only(scene: Scene) -> None:
    scene.active = FakeField("mail")
    scene.watcher.tick()
    scene.mail = _TOO_CASUAL
    scene.watcher.ignore(f"{TONE_KEY_START}:Madame Laurent")
    review = scene.write("Salut, je vous envoie ça")
    assert review is not None and not review.faults and not review.polite_greeting

    scene.mail = replace(_TOO_CASUAL, recipient="Monsieur Dupont")
    review = scene.write("Salut, je vous envoie tout ça")
    assert review is not None and review.familiar_words


def test_casual_words_are_found_far_into_a_long_document(scene: Scene) -> None:
    """Seule la fin d'un long texte est relue : les positions en tiennent compte."""
    scene.active = FakeField("mail")
    scene.watcher.tick()
    before = "Une ligne de plus dans ce long document.\n" * 200
    scene.write(before)
    scene.mail = _TOO_CASUAL
    review = scene.write(before + "Salut, je vous envoie ça")
    assert review is not None and review.passage[0] > 0
    [word] = review.familiar_words
    assert word.start == review.passage[0]
