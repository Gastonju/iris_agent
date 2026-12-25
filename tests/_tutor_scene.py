"""Page de cours, IA et élève factices : ce que les tests du Tutor partagent."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from modules.tutor.page import FIELD_MARK, AnswerField, Page, PageWindow
from modules.tutor.study_page import Exercise, current_exercise, exercises_of
from modules.tutor.teacher_rules import CARD_KINDS
from modules.tutor.tutor import Tutor
from shared.screen_area import ScreenBox

TITLE = "Évaluer une obligation - Google Chrome"
AREA = ScreenBox(0, 0, 1200, 800)
WINDOW = PageWindow((1, TITLE), TITLE, AREA)
STATEMENT = (
    "Nominal de 100 €, coupon annuel de 5 %, échéance dans 2 ans. "
    "Le taux du marché est de 4 %. Quel est le prix de cette obligation ?"
)
EXPECTED = 5 / 1.04 + 105 / 1.04**2


def bond_page(answer: str = "", *, has_focus: bool = False, verdict: str = "") -> Page:
    """Page de la vidéo : un cours, un exercice et un champ."""
    text = (
        "Cours de finance, chapitre 4\nÉvaluer une obligation\n"
        f"Exercice 1\n{STATEMENT}\nTa réponse\n{FIELD_MARK}\nVérifier\n{verdict}"
    )
    field = AnswerField("Ta réponse", answer, has_focus)
    return Page(TITLE, text, (field,), (0, len(text)))


def exercise_on(page: Page) -> Exercise:
    """Exercice où se trouve l'élève."""
    return current_exercise(page, exercises_of(page))


class FakeReader:
    """Page que le test change à la main."""

    def __init__(self) -> None:
        self.window: PageWindow | None = WINDOW
        self.page: Page | None = bond_page()
        self.reads = 0

    def active(self) -> PageWindow | None:
        return self.window

    def read(self, window: PageWindow) -> Page | None:
        del window
        self.reads += 1
        return self.page


class FakeAi:
    """Répond ce que le test a prévu, et garde ce qui lui a été envoyé."""

    def __init__(self, *answers: dict[str, Any] | Exception) -> None:
        self.answers = list(answers)
        self.rules: list[str] = []
        self.texts: list[str] = []

    def __call__(
        self, rules: str, text: str, schema: dict[str, Any], *, max_tokens: int
    ) -> dict[str, Any]:
        assert max_tokens > 0
        self.rules.append(rules)
        self.texts.append(text)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert set(answer) <= set(schema["properties"]), "réponse hors du format demandé"
        return answer


class MakeTutor(Protocol):
    """Fixture `make_tutor` : `ai_allowed` vaut `None` tant que la question n'est pas posée."""

    def __call__(self, ai: FakeAi | None = ..., *, ai_allowed: bool | None = ...) -> Tutor: ...


class FakeSession:
    """Session dont le test exécute lui-même les commandes."""

    def __init__(self) -> None:
        self.commands: list[Callable[[Any], None]] = []

    def post(self, command: Callable[[Any], None]) -> None:
        self.commands.append(command)

    def stop(self) -> None:
        """Rien à arrêter."""


def points(price: str = "Prix ?", note: str = "") -> list[dict[str, Any]]:
    return [
        {"value": price, "label": "Aujourd'hui", "note": "", "is_sought": True},
        {"value": "+ 5 €", "label": "Année 1", "note": note, "is_sought": False},
    ]


def first_hint(hint: str = "Place les flux dans le temps.") -> dict[str, Any]:
    return {
        "hint": hint,
        "points": points(),
        "formula": "5/1.04 + 105/1.04**2",
        "subject": "Obligations",
        "notion": "Actualiser les flux",
    }


def wrong_review(text: str = "Tu as additionné 5 et 105.") -> dict[str, Any]:
    return {
        "is_right": False,
        "text": text,
        "question": "Par combien diviser ?",
        "points": points(note="÷ ?"),
        "weak_point": "Tu as additionné les flux sans les actualiser.",
        "card_question": "",
        "card_answer": "",
    }


def right_review() -> dict[str, Any]:
    return {
        "is_right": True,
        "text": "Le coupon dépasse le taux du marché.",
        "question": "",
        "points": points("101,89 €", "÷ 1,04 = 4,81"),
        "weak_point": "",
        "card_question": "Pourquoi une obligation cote-t-elle au-dessus de 100 € ?",
        "card_answer": "Son coupon dépasse le taux du marché.",
    }


def card(
    question: str = "", answer: str = "", notion: str = "", page: int = 1, *terms: str
) -> dict[str, Any]:
    """Une fiche de l'IA. Sans question : le cours ne se prêtait pas à cette sorte de fiche."""
    return {
        "question": question,
        "proof": "",
        "answer": answer,
        "course_terms": list(terms),
        "notion": notion,
        "page": page,
    }


def deck(**cards: dict[str, Any]) -> dict[str, Any]:
    """Fiches de l'IA, une par sorte. Par défaut, une seule sur les coupons."""
    chosen = cards or {"main_idea": card("Que verse un coupon ?", "Des intérêts.", "Coupons")}
    return {"subject": "Obligations"} | {kind: chosen.get(kind, card()) for kind in CARD_KINDS}


def explanation(summary: str = "Un coupon est un loyer.", *, page: int = 1) -> dict[str, Any]:
    """Explication de l'IA, en une étape."""
    step = {
        "title": "Un loyer",
        "everyday": "Tu prêtes ton argent, on te paie pour ça.",
        "in_course": "Le coupon rémunère le prêteur.",
        "page": page,
    }
    return {
        "confusion": "Croire que le coupon rembourse le prêt.",
        "summary": summary,
        "steps": [step],
        "example": "Comme un appartement que tu loues.",
        "is_in_course": True,
    }
