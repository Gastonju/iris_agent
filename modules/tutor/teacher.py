"""Ce qu'Iris demande à l'IA : pistes, relecture, fiches, explications, questions.

Bloquant : jamais sur le fil Qt. Le texte de la page n'est qu'une donnée pour
l'IA, et ses réponses sont vérifiées ici avant d'être montrées.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Protocol

from modules.tutor.answer_check import calculate, is_right, read_answer, reveals
from modules.tutor.course import CoursePart
from modules.tutor.lesson import (
    Deck,
    Exchange,
    Explanation,
    ExplanationStep,
    FirstHint,
    Hint,
    NewCard,
    PracticeStep,
    Review,
    StudyMode,
    TimelinePoint,
    Turn,
)
from modules.tutor.study_page import Exercise
from modules.tutor.teacher_rules import (
    CARD_KINDS,
    CARDS_RULES,
    COMMON_RULES,
    COURSE_RULES,
    EXPLAIN_RULES,
    HINT_RULES,
    MAX_STEPS,
    NEXT_HINT_RULES,
    NEXT_QUESTION_RULES,
    PRACTICE_RULES,
    REVIEW_RULES,
    SEVERAL_QUESTIONS_RULES,
    TRY_AGAIN,
    TURN_RULES,
)
from shared.ask_ai import AiError, AiProblem, ask_ai, json_object
from shared.plain_text import plain

PRACTICE_QUESTIONS = 5

_MAX_TOKENS = 4000
_MAX_TEXT_CHARS = 400
_MAX_EXPLANATION_CHARS = 700
# Assez pour comprendre « et pourquoi ? » sans renvoyer toute la conversation.
_REMEMBERED_EXCHANGES = 2
_MAX_NAME_CHARS = 40
_MAX_POINT_CHARS = 24
_MIN_POINTS, _MAX_POINTS = 2, 5
_MAX_KNOWN_NAMES = 30
_MAX_TERMS = 3
# « human capital », mais pas « G(E) ».
_TERM = re.compile(r"[^\W\d_]{4}")

# Début d'une piste sur un exercice à plusieurs questions : « Question a) : … ».
_QUESTION_NAME = re.compile(r"Question \w{1,4}\b", re.IGNORECASE)

_LANGUAGES = {"fr": "français", "en": "anglais"}
_TEXT: dict[str, Any] = {"type": "string"}
_TEXTS: dict[str, Any] = {"type": "array", "items": _TEXT}
_YES_NO: dict[str, Any] = {"type": "boolean"}
_NUMBER: dict[str, Any] = {"type": "integer"}
_POINTS: dict[str, Any] = {
    "type": "array",
    "items": json_object(value=_TEXT, label=_TEXT, note=_TEXT, is_sought=_YES_NO),
}


class Ask(Protocol):
    """Envoie des consignes et un texte à l'IA, rend sa réponse (voir `ask_ai`)."""

    def __call__(
        self, rules: str, text: str, schema: dict[str, Any], *, max_tokens: int
    ) -> dict[str, Any]:
        """Bloquant. Lève `AiError` sans réponse utilisable."""
        ...


class Teacher:
    """Un précepteur qui parle la langue choisie dans Iris."""

    def __init__(self, language: str, ask: Ask = ask_ai) -> None:
        """Prépare le précepteur.

        Args:
            language: Code de la langue d'Iris (`fr` ou `en`).
            ask: Accès à l'IA (Groq par défaut).
        """
        self._language = _LANGUAGES.get(language, _LANGUAGES["fr"])
        self._ask_ai = ask

    def first_hint(
        self, exercise: Exercise, subjects: Sequence[str], notions: Sequence[str]
    ) -> FirstHint:
        """Première piste sur un exercice.

        Args:
            exercise: Exercice, avec ce que l'élève a déjà écrit.
            subjects: Matières déjà suivies, pour ne pas en créer deux du même nom.
            notions: Notions déjà suivies.
        """
        schema = json_object(
            solution=_TEXT,
            hint=_TEXT,
            points=_POINTS,
            formula=_TEXT,
            subject=_TEXT,
            notion=_TEXT,
        )
        text = "\n\n".join(
            (_quoted("Exercice", exercise.with_answers()), _known_names(subjects, notions))
        )

        first_rules = _with_questions(HINT_RULES, exercise)
        for rules in (first_rules, first_rules + TRY_AGAIN):
            answer = self._ask(rules, text, schema)
            hint = Hint(_text(answer, "hint"), _points(answer))
            expected = calculate(_text(answer, "formula", required=False))
            if not _gives_away(hint, expected, exercise):
                return FirstHint(
                    hint,
                    _text(answer, "subject", _MAX_NAME_CHARS),
                    _text(answer, "notion", _MAX_NAME_CHARS),
                    expected,
                )
        raise AiError(AiProblem.FAILED)

    def next_hint(
        self,
        exercise: Exercise,
        hints: Sequence[Hint],
        expected: float | None,
        *,
        next_question: bool = False,
    ) -> Hint:
        """Piste de plus, qui va un cran plus loin que `hints`.

        Args:
            exercise: Exercice, avec ce que l'élève a déjà écrit.
            hints: Pistes déjà données, dans l'ordre.
            expected: Résultat calculé, à ne pas révéler.
            next_question: Passe à la question qui suit celle de la dernière piste.
        """
        next_rules = _with_questions(
            NEXT_QUESTION_RULES if next_question else NEXT_HINT_RULES, exercise
        )
        schema = json_object(solution=_TEXT, hint=_TEXT, points=_POINTS)
        text = f"{_quoted('Exercice', exercise.with_answers())}\n\n{_given(hints)}"
        if not next_question and hints and (same := _QUESTION_NAME.match(hints[-1].text)):
            # Sinon l'IA passe d'elle-même à la question suivante.
            text += f"\n\nQuestion visée, et aucune autre : {same.group()})"
        for rules in (next_rules, next_rules + TRY_AGAIN):
            answer = self._ask(rules, text, schema)
            hint = Hint(_text(answer, "hint"), _points(answer))
            if not _gives_away(hint, expected, exercise):
                return hint
        raise AiError(AiProblem.FAILED)

    def review(
        self,
        exercise: Exercise,
        attempt: str,
        hints: Sequence[Hint],
        expected: float | None,
        notion: str,
    ) -> Review:
        """Dit si `attempt` est juste, et sinon où est l'erreur, sans donner la réponse."""
        verdict = _verdict(attempt, expected)
        schema = json_object(
            solution=_TEXT,
            is_right=_YES_NO,
            # Séparé de `text` : en une seule phrase, l'IA corrige l'élève et donne la réponse.
            text=_TEXT,
            question=_TEXT,
            points=_POINTS,
            weak_point=_TEXT,
            card_question=_TEXT,
            card_answer=_TEXT,
        )
        text = "\n\n".join(
            (
                _quoted("Exercice", exercise.with_answers()),
                _given(hints),
                _quoted("Réponse de l'élève", attempt),
                _calculation(verdict, expected),
            )
        )
        for rules in (REVIEW_RULES, REVIEW_RULES + TRY_AGAIN):
            answer = self._ask(rules, text, schema)
            # Un calcul exact l'emporte sur l'avis de l'IA quand il confirme la réponse.
            right = verdict is True or answer.get("is_right") is True
            comment, points = _text(answer, "text"), _points(answer)
            if right:
                return Review(True, Hint(comment, points), card=_card(answer, notion))
            hint = Hint(f"{comment} {_text(answer, 'question')}", points)
            if not _gives_away(hint, expected, exercise):
                return Review(False, hint, _text(answer, "weak_point", required=False))
        raise AiError(AiProblem.FAILED)

    def make_cards(
        self, title: str, part: CoursePart, subjects: Sequence[str], notions: Sequence[str]
    ) -> Deck:
        """Prépare quelques fiches sur une partie d'un cours.

        Args:
            title: Titre du cours.
            part: Pages à apprendre.
            subjects: Matières déjà suivies.
            notions: Notions déjà suivies.
        """
        card = json_object(
            question=_TEXT,
            # Pas affiché : recopier d'abord le cours empêche d'en dire plus que lui.
            proof=_TEXT,
            answer=_TEXT,
            course_terms=_TEXTS,
            notion=_TEXT,
            page=_NUMBER,
        )
        schema = json_object(subject=_TEXT, **dict.fromkeys(CARD_KINDS, card))
        text = f"{_pages(title, part)}\n\n{_known_names(subjects, notions)}"
        answer = self._ask(f"{COURSE_RULES}\n\n{CARDS_RULES}", text, schema)
        items = [answer.get(kind) for kind in CARD_KINDS]
        cards = tuple(
            NewCard(
                _text(item, "question"),
                _with_course_terms(_text(item, "answer"), item.get("course_terms"), part),
                _text(item, "notion", _MAX_NAME_CHARS),
                _page(item, part),
            )
            for item in items
            if isinstance(item, dict) and _text(item, "question", required=False)
        )
        if not cards:
            raise AiError(AiProblem.FAILED)
        return Deck(_text(answer, "subject", _MAX_NAME_CHARS), cards)

    def explain(
        self,
        request: str,
        title: str,
        part: CoursePart | None,
        exchanges: Sequence[Exchange] = (),
    ) -> Explanation:
        """Explique un cours, une fiche ou un point que l'élève n'a pas compris.

        Args:
            request: Ce que l'élève demande.
            title: Titre du cours, ou matière s'il n'y a pas de cours.
            part: Pages du cours qui en parlent, `None` s'il n'y en a pas.
            exchanges: Explications déjà données, la plus ancienne d'abord.
        """
        step = json_object(title=_TEXT, everyday=_TEXT, in_course=_TEXT, page=_NUMBER)
        schema = json_object(
            # Pas affiché : le chercher d'abord donne une bien meilleure explication.
            confusion=_TEXT,
            summary=_TEXT,
            steps={"type": "array", "items": step},
            example=_TEXT,
            is_in_course=_YES_NO,
        )
        earlier = "\n".join(
            f"Demande : {exchange.question}\nExplication : {exchange.explanation.summary}"
            for exchange in exchanges[-_REMEMBERED_EXCHANGES:]
        )
        text = "\n\n".join(
            (
                f"Matière : {title}\nAucune page de cours."
                if part is None
                else _pages(title, part),
                _quoted("Déjà expliqué", earlier or "Rien pour l'instant."),
                _quoted("Demande de l'élève", request),
            )
        )
        answer = self._ask(f"{COURSE_RULES}\n\n{EXPLAIN_RULES}", text, schema)
        is_in_course = part is not None and answer.get("is_in_course") is True
        return Explanation(
            summary=_text(answer, "summary", _MAX_EXPLANATION_CHARS),
            steps=tuple(
                ExplanationStep(
                    _text(item, "title"),
                    _text(item, "everyday", _MAX_EXPLANATION_CHARS),
                    _text(item, "in_course", required=False),
                    _page(item, part) if part is not None and is_in_course else 0,
                )
                for item in _items(answer, "steps")[:MAX_STEPS]
            ),
            example=_text(answer, "example", _MAX_EXPLANATION_CHARS, required=False),
            is_in_course=is_in_course,
        )

    def practise(
        self,
        kind: StudyMode,
        subject: str,
        notions: Sequence[str],
        turns: Sequence[Turn],
        part: CoursePart | None = None,
    ) -> PracticeStep:
        """Corrige la dernière réponse et pose la question suivante.

        Args:
            kind: Questions progressives ou oral blanc.
            subject: Matière.
            notions: Notions à travailler, la plus fragile d'abord.
            turns: Questions déjà posées et réponses de l'élève.
            part: Pages du cours à travailler, `None` si l'élève n'en a pas donné.
        """
        schema = json_object(
            # Pas affiché : la bonne réponse d'abord, pour ne pas corriger une erreur par une autre.
            proof=_TEXT,
            is_right=_YES_NO,
            feedback=_TEXT,
            question=_TEXT,
            notion=_TEXT,
        )
        done = len(turns) >= PRACTICE_QUESTIONS
        progress = (
            "Toutes les questions ont été posées : corrige la dernière réponse et fais le bilan."
            if done
            else f"Pose la question {len(turns) + 1} sur {PRACTICE_QUESTIONS}."
        )
        exchanges = "\n".join(f"Question : {t.question}\nRéponse : {t.answer}" for t in turns)
        text = "\n\n".join(
            (
                f"Matière : {subject}",
                f"Notions, la plus fragile d'abord : {', '.join(notions) or 'aucune encore'}",
                "Aucune page de cours." if part is None else _pages(subject, part),
                _quoted("Échanges", exchanges or "Aucun pour l'instant."),
                progress,
            )
        )
        rules = f"{COURSE_RULES}\n\n{PRACTICE_RULES[kind]}\n{TURN_RULES}"
        answer = self._ask(rules, text, schema)
        return PracticeStep(
            is_right=answer.get("is_right") is True,
            feedback=_text(answer, "feedback", required=bool(turns)),
            question="" if done else _text(answer, "question"),
            notion=_text(answer, "notion", _MAX_NAME_CHARS, required=False),
        )

    def _ask(self, rules: str, text: str, schema: dict[str, Any]) -> dict[str, Any]:
        common = COMMON_RULES.format(language=self._language)
        return self._ask_ai(f"{common}\n\n{rules}", text, schema, max_tokens=_MAX_TOKENS)


def _with_questions(rules: str, exercise: Exercise) -> str:
    return rules + SEVERAL_QUESTIONS_RULES if exercise.has_several_questions else rules


def _verdict(attempt: str, expected: float | None) -> bool | None:
    number = read_answer(attempt)
    return None if expected is None or number is None else is_right(number, expected)


def _calculation(verdict: bool | None, expected: float | None) -> str:
    if verdict is None:
        return "Vérifie toi-même si cette réponse est juste."
    if verdict:
        return "Un calcul exact confirme que cette réponse est juste."
    return f"Un calcul exact donne {expected:.6g} : cette réponse semble fausse."


def _gives_away(hint: Hint, expected: float | None, exercise: Exercise) -> bool:
    if expected is None:
        return False
    shown = [hint.text, *(f"{point.value} {point.note}" for point in hint.points)]
    return any(reveals(text, expected, exercise.with_answers()) for text in shown)


def _quoted(name: str, content: str) -> str:
    return f"{name} :\n<<<\n{content}\n>>>"


def _pages(title: str, part: CoursePart) -> str:
    return _quoted(f"Pages du cours « {title} »", part.text)


def _page(item: dict[str, Any], part: CoursePart) -> int:
    page = item.get("page")
    return page if isinstance(page, int) and part.first <= page <= part.last else 0


def _with_course_terms(answer: str, terms: object, part: CoursePart) -> str:
    """Ajoute à une réponse les mots de l'examen, quand le cours est dans une autre langue."""
    if not isinstance(terms, list):
        return answer
    already_there, course = plain(answer), plain(part.text)
    # L'IA traduit parfois le mot au lieu de le recopier : il doit être dans le cours.
    kept = [
        term
        for term in dict.fromkeys(term.strip() for term in terms if isinstance(term, str))
        if _TERM.search(term) and plain(term) in course and plain(term) not in already_there
    ]
    return f"{answer}\n→ {', '.join(kept[:_MAX_TERMS])}" if kept else answer


def _known_names(subjects: Sequence[str], notions: Sequence[str]) -> str:
    return (
        f"Matières déjà utilisées : {', '.join(subjects[:_MAX_KNOWN_NAMES]) or 'aucune'}.\n"
        f"Notions déjà utilisées : {', '.join(notions[:_MAX_KNOWN_NAMES]) or 'aucune'}."
    )


def _given(hints: Sequence[Hint]) -> str:
    lines = "\n".join(f"- {hint.text}" for hint in hints)
    return f"Pistes déjà données :\n{lines or '- aucune'}"


def _text(
    answer: dict[str, Any], name: str, max_chars: int = _MAX_TEXT_CHARS, *, required: bool = True
) -> str:
    value = answer.get(name)
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if required and not text:
        raise AiError(AiProblem.FAILED)
    return text if len(text) <= max_chars else f"{text[: max_chars - 1].rstrip()}…"


def _items(answer: dict[str, Any], name: str) -> list[dict[str, Any]]:
    value = answer.get(name)
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _points(answer: dict[str, Any]) -> tuple[TimelinePoint, ...]:
    points = tuple(
        TimelinePoint(
            _text(item, "value", _MAX_POINT_CHARS, required=False),
            _text(item, "label", _MAX_POINT_CHARS, required=False),
            _text(item, "note", _MAX_POINT_CHARS, required=False),
            item.get("is_sought") is True,
        )
        for item in _items(answer, "points")[:_MAX_POINTS]
    )
    return points if len(points) >= _MIN_POINTS else ()


def _card(answer: dict[str, Any], notion: str) -> NewCard | None:
    question = _text(answer, "card_question", required=False)
    back = _text(answer, "card_answer", required=False)
    return NewCard(question, back, notion) if question and back else None
