"""Page de cours, IA et élève factices : ce que les tests du Tutor partagent."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event
from typing import Any, Protocol

from modules.tutor.page import FIELD_MARK, AnswerField, Page, PageWindow
from modules.tutor.study_page import Exercise, current_exercise, exercises_of
from modules.tutor.teacher_rules import CARD_KINDS
from modules.tutor.tutor import Tutor
from shared.ask_ai import Effort
from shared.screen_area import ScreenBox
from shared.voice.voice import SAMPLE_BYTES, SAMPLE_RATE, Line

TITLE = "Évaluer une obligation - Google Chrome"
AREA = ScreenBox(0, 0, 1200, 800)
WINDOW = PageWindow((1, TITLE), TITLE, AREA)
STATEMENT = (
    "Nominal de 100 €, coupon annuel de 5 %, échéance dans 2 ans. "
    "Le taux du marché est de 4 %. Quel est le prix de cette obligation ?"
)
EXPECTED = 5 / 1.04 + 105 / 1.04**2
# Remplacé par une ligne de la page annoncée : comme la vraie, la fausse IA recopie le cours.
COPIED = "<recopié du cours>"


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
        self,
        rules: str,
        text: str,
        schema: dict[str, Any],
        *,
        max_tokens: int,
        effort: Effort = "medium",
    ) -> dict[str, Any]:
        del effort
        assert max_tokens > 0
        self.rules.append(rules)
        self.texts.append(text)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert set(answer) <= set(schema["properties"]), "réponse hors du format demandé"
        copied: dict[str, Any] = _copying(answer, text)
        return copied


def _copying(answer: Any, text: str) -> Any:
    """Même réponse, où chaque `COPIED` est une vraie ligne de sa page."""
    if isinstance(answer, list):
        return [_copying(item, text) for item in answer]
    if not isinstance(answer, dict):
        return answer
    copied = {name: _copying(value, text) for name, value in answer.items()}
    if copied.get("exact_quote") == COPIED:
        course = text.partition("\n>>>")[0]
        page = course.partition(f"[Page {copied['page']}]")[2].partition("[Page ")[0]
        copied["exact_quote"] = max(page.splitlines(), key=len, default="")
    return copied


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
        "exact_quote": COPIED,
        "answer": answer,
        "course_terms": list(terms),
        "notion": notion,
        "page": page,
    }


def deck(**cards: dict[str, Any]) -> dict[str, Any]:
    """Fiches de l'IA, une par sorte. Par défaut, une seule sur les coupons."""
    chosen = cards or {"main_idea": card("Que verse un coupon ?", "Des intérêts.", "Coupons")}
    return {"subject": "Obligations"} | {kind: chosen.get(kind, card()) for kind in CARD_KINDS}


def idea(title: str, text: str = "", *, page: int = 1, **changes: Any) -> dict[str, Any]:
    """Une idée du plan que fait l'IA."""
    return {
        "exact_quote": COPIED,
        "kind": "definition",
        "title": title,
        "text": text or f"{title} : ce que ça veut dire.",
        "formula": "",
        "question": f"Que signifie « {title} » ?",
        "page": page,
        "importance": "essential",
    } | changes


def outline(**themes: list[dict[str, Any]]) -> dict[str, Any]:
    """Plan de l'IA : le nom de chaque thème et ses idées. Par défaut, un thème et une idée."""
    chosen = themes or {"Coupons": [idea("Coupon")]}
    return {
        "names_matter": False,
        "themes": [
            {"title": title, "goal": f"Savoir expliquer : {title}.", "ideas": ideas}
            for title, ideas in chosen.items()
        ],
    }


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


def quiz_question(number: int, *, is_hard: bool = False) -> dict[str, Any]:
    """Une question de quiz de l'IA. La bonne réponse est la première dans l'ordre alphabétique."""
    wrong = [
        {"text": f"{text} {number}", "confusion": f"Tu confonds le prêteur et {who}."}
        for text, who in (
            ("Au vendeur", "le vendeur"),
            ("Aux impôts", "l'État"),
            ("À un assureur", "l'assureur"),
        )
    ]
    return {
        "idea": number,
        "is_hard": is_hard,
        "question": f"À qui sert l'idée numéro {number}, et pourquoi ?",
        "answer": f"À celui qui prête {number}",
        "reason": "C'est lui qui avance l'argent.",
        "wrong": wrong,
    }


def quiz(*questions: dict[str, Any]) -> dict[str, Any]:
    """Quiz de l'IA."""
    return {"questions": list(questions)}


def quiz_check(*accepted: str) -> dict[str, Any]:
    """Relecture d'un quiz : les lettres que l'IA accepte, question par question."""
    return {
        "checked": [
            {"question": number, "acceptable": list(letters)}
            for number, letters in enumerate(accepted, start=1)
        ]
    }


def lesson(*numbers: int) -> dict[str, Any]:
    """Leçon de l'IA, avec une explication pour chaque idée numérotée."""
    return {
        "confusion": "Croire que le coupon rembourse le prêt.",
        "summary": "Un prêt, et ce qu'il rapporte.",
        "explanations": [
            {
                "idea": number,
                "terms": "Coupon : intérêt.",
                "text": f"Voici pourquoi, numéro {number}.",
                "memory": "Un loyer.",
            }
            for number in numbers
        ],
        "example": "Léa prête 100 € à son amie.",
    }


def podcast(*numbers: int) -> dict[str, Any]:
    """Épisode de l'IA : une scène et une question par idée numérotée."""
    return {
        "hook": "Pourquoi te paie-t-on pour attendre",
        "scenes": [
            {
                "idea": number,
                "why": "Prêter, c'est attendre.",
                "ask": f"C'est quoi, l'idée {number}",
                "picture": "Tu loues ton vélo à un voisin.",
                "guess": "Donc il garde le vélo !",
                "fix": "Non, il paie pour s'en servir",
                "link": "Le loyer paie l'usage.",
                "course": "Le coupon rémunère le prêteur, avec un taux φ.",
            }
            for number in numbers
        ],
        "closing": "Prêter, c'est attendre et être payé.",
        "recall": [
            {
                "idea": number,
                "question": f"Que paie l'idée {number}",
                "answer": f"L'attente, numéro {number}",
            }
            for number in numbers
        ],
    }


class FakeVoice:
    """Voix installée, qui rend une seconde de son par réplique."""

    is_installed = True

    def speaks(self, language: str, *, with_second: bool = False) -> bool:
        del language, with_second
        return self.is_installed

    def say(self, line: Line, language: str, cancelled: Event) -> bytes:
        del line, language, cancelled
        return bytes(SAMPLE_RATE * SAMPLE_BYTES)
