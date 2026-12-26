"""Ce qu'Iris demande à l'IA : pistes, relecture, fiches, plan, leçons, quiz, questions.

Bloquant : jamais sur le fil Qt. Le texte de la page n'est qu'une donnée pour
l'IA, et ses réponses sont vérifiées ici avant d'être montrées.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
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
    IdeaLesson,
    Lesson,
    NewCard,
    PracticeStep,
    Review,
    StudyMode,
    TimelinePoint,
    Turn,
)
from modules.tutor.outline import Idea, IdeaKind, Theme, same_name
from modules.tutor.podcast import Episode, Reply, as_said, without_symbols
from modules.tutor.progress import IdeaProgress, IdeaState
from modules.tutor.quiz import Choice, QuizQuestion
from modules.tutor.relevance import is_about_the_subject, is_worth_asking
from modules.tutor.study_page import Exercise
from modules.tutor.teacher_rules import (
    CARD_KINDS,
    CARDS_RULES,
    COMMON_RULES,
    CONFUSION_STARTS,
    COURSE_RULES,
    EXPLAIN_RULES,
    HINT_RULES,
    LESSON_RULES,
    MAX_STEPS,
    MAX_THEMES,
    NEXT_HINT_RULES,
    NEXT_QUESTION_RULES,
    OUTLINE_RULES,
    PODCAST_RULES,
    PRACTICE_RULES,
    QUIZ_CHECK_RULES,
    QUIZ_RULES,
    REVIEW_RULES,
    SEVERAL_QUESTIONS_RULES,
    SPOKEN_MARK,
    SPOKEN_RULES,
    TRY_AGAIN,
    TURN_RULES,
)
from shared.ask_ai import LANGUAGE_NAMES, AiError, AiProblem, Effort, ask_ai, json_object
from shared.plain_text import plain
from shared.quotes import QuoteFinder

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
# Répliques d'une scène du podcast, dans l'ordre. Vrai pour celles de l'amie qui apprend.
_SCENE_PARTS = {
    "ask": True,
    "picture": False,
    "guess": True,
    "fix": False,
    "link": True,
    "course": False,
}
_MAX_IDEA_TITLE_CHARS = 80
# En dessous, la « phrase » du cours n'est qu'une formule.
_MIN_SENTENCE_WORDS = 4
_WORD = re.compile(r"[^\W\d_]{3,}")
# Assez pour ne pas noter deux fois la même idée, sans alourdir la demande.
_MAX_KNOWN_IDEAS = 40
# Signes que l'IA préfère à ceux d'un cours : « a‑t‑il », « l’épargne ».
PLAIN_SIGNS = str.maketrans({"\u2011": "-", "\u2019": "'"})
_FORMULA_CARD = "formula"
_DETAIL = "detail"
_WRONG_CHOICES = 3
_LETTERS = "ABCD"
_MAX_LENGTH_RATIO = 1.7
_ALL_OR_NONE = re.compile(
    r"(?:toutes? (?:les|ces) (?:reponses|propositions)|aucune (?:de ces|des) |"
    r"all of the above|none of the)"
)
_PAGE_MARK = re.compile(r"\[Page (\d+)\]\n")
# L'IA colle parfois deux phrases du cours en une.
_BETWEEN_QUOTES = re.compile(r"\s*(?:;|…|\.\.\.|\n)\s*")
# « K^{1-α} », que l'élève lit mieux « K^(1-α) ».
_BRACED = re.compile(r"\{([^{}]*)\}")
# « dot K » : la variation de K, écrite K̇ dans un cours.
_DOTTED = re.compile(r"\\?\bdot\s*[{(]?([A-Za-z])(?![A-Za-z])[)}]?")
_INTEGRAL = re.compile(r"\\?\bint(?:egral)?(?=_)")
# L'étiquette de l'idée le dit déjà : « Définition de l'instrument », « Piège : … ».
_REPEATED_KIND = re.compile(
    r"^(?:définitions?\s+(?!et\b|ou\b)(?:de la |de l'|des |de |du |d'(?:une? )?)?|"
    r"definition of (?:an? |the )?|"
    r"(?:piège|erreur (?:courante|commune|fréquente)|résultat observé|pitfall|common mistake)"
    r"\s*:\s*)(?=\w)",
    re.IGNORECASE,
)
# « human capital », mais pas « G(E) ».
_TERM = re.compile(r"[^\W\d_]{4}")

# Début d'une piste sur un exercice à plusieurs questions : « Question a) : … ».
_QUESTION_NAME = re.compile(r"Question \w{1,4}\b", re.IGNORECASE)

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
        self,
        rules: str,
        text: str,
        schema: dict[str, Any],
        *,
        max_tokens: int,
        effort: Effort = "medium",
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
        self._code = language if language in LANGUAGE_NAMES else "fr"
        self._language = LANGUAGE_NAMES[self._code]
        self._confusion_starts = CONFUSION_STARTS.get(language, CONFUSION_STARTS["fr"])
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
            exact_quote=_TEXT,
            answer=_TEXT,
            course_terms=_TEXTS,
            notion=_TEXT,
            page=_NUMBER,
        )
        schema = json_object(
            # Pas affiché : dire d'abord ce qui compte évite les questions sur le reste.
            exam=_TEXT,
            names_matter=_YES_NO,
            subject=_TEXT,
            **dict.fromkeys(CARD_KINDS, card),
        )
        text = f"{_pages(title, part)}\n\n{_known_names(subjects, notions)}"
        # `exam` et `exact_quote` guident l'IA mieux qu'une réflexion, qui prendrait la place des
        # fiches.
        answer = self._ask(f"{COURSE_RULES}\n\n{CARDS_RULES}", text, schema, effort="low")
        names_matter = answer.get("names_matter") is True
        items = {kind: answer.get(kind) for kind in CARD_KINDS}
        cards = tuple(
            NewCard(
                _text(item, "question"),
                _with_course_terms(_text(item, "answer"), item.get("course_terms"), part),
                _text(item, "notion", _MAX_NAME_CHARS),
                _source(item, part)[0],
            )
            for kind, item in items.items()
            if isinstance(item, dict) and _is_good_card(kind, item, part, names_matter)
        )
        if not cards:
            raise AiError(AiProblem.FAILED)
        return Deck(_text(answer, "subject", _MAX_NAME_CHARS), cards)

    def outline(self, title: str, part: CoursePart, known: Sequence[Theme]) -> tuple[Theme, ...]:
        """Thèmes et idées à retenir d'une partie d'un cours, vide si elle n'apprend rien.

        Args:
            title: Titre du cours.
            part: Pages à lire.
            known: Thèmes déjà trouvés dans les pages précédentes.
        """
        # Pas de liste fermée : un seul mot hors d'une liste, et Groq refuse toute la réponse.
        idea = json_object(
            exact_quote=_TEXT,
            kind=_TEXT,
            title=_TEXT,
            text=_TEXT,
            formula=_TEXT,
            question=_TEXT,
            page=_NUMBER,
            importance=_TEXT,
        )
        theme = json_object(title=_TEXT, goal=_TEXT, ideas={"type": "array", "items": idea})
        schema = json_object(
            exam=_TEXT, names_matter=_YES_NO, themes={"type": "array", "items": theme}
        )
        ideas = [idea.title for theme in known for idea in theme.ideas][-_MAX_KNOWN_IDEAS:]
        text = (
            f"{_pages(title, part)}\n\n"
            f"Thèmes déjà ouverts : {' ; '.join(theme.title for theme in known) or 'aucun'}.\n"
            f"Idées déjà notées : {' ; '.join(ideas) or 'aucune'}."
        )
        answer = self._ask(f"{COURSE_RULES}\n\n{OUTLINE_RULES}", text, schema, effort="low")
        names_matter = answer.get("names_matter") is True
        noted = {same_name(title) for title in ideas}
        themes = (
            Theme(
                _text(item, "title", _MAX_IDEA_TITLE_CHARS),
                _text(item, "goal", required=False),
                _ideas(item, part, noted, names_matter=names_matter),
            )
            for item in _items(answer, "themes")[:MAX_THEMES]
        )
        return tuple(theme for theme in themes if theme.ideas)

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

    def teach(self, theme: Theme, mistakes: Sequence[str], part: CoursePart | None) -> Lesson:
        """Explique un thème du début à la fin.

        Args:
            theme: Thème du plan du cours.
            mistakes: Ce que l'élève y a déjà confondu.
            part: Pages du cours d'où viennent ses idées, `None` si Iris ne les connaît pas.
        """
        # `terms` n'est pas affiché : poser d'abord le sens des mots évite de les confondre.
        explanation = json_object(idea=_NUMBER, terms=_TEXT, text=_TEXT, memory=_TEXT)
        schema = json_object(
            confusion=_TEXT,
            summary=_TEXT,
            explanations={"type": "array", "items": explanation},
            example=_TEXT,
        )
        text = _theme_text(theme, mistakes, part)
        answer = self._ask(f"{COURSE_RULES}\n\n{LESSON_RULES}", text, schema)
        ideas = {
            idea.title: IdeaLesson(
                _text(item, "text", _MAX_EXPLANATION_CHARS), _text(item, "memory", required=False)
            )
            for item in _items(answer, "explanations")
            if (idea := _chosen(theme.ideas, item)) is not None
        }
        if not ideas:
            raise AiError(AiProblem.FAILED)
        example = _text(answer, "example", _MAX_EXPLANATION_CHARS, required=False)
        return Lesson(_text(answer, "summary", _MAX_EXPLANATION_CHARS), ideas, example)

    def podcast(self, theme: Theme, mistakes: Sequence[str], part: CoursePart | None) -> Episode:
        """Écrit un épisode de podcast : un dialogue sur un thème, puis des questions à l'élève.

        Args:
            theme: Ce que couvre l'épisode (voir `episodes_of`).
            mistakes: Ce que l'élève y a déjà confondu.
            part: Pages du cours d'où viennent ses idées, `None` si Iris ne les connaît pas.
        """
        # `why` n'est pas dit : posé d'abord, il évite une comparaison qui dirait autre chose.
        scene = json_object(idea=_NUMBER, why=_TEXT, **dict.fromkeys(_SCENE_PARTS, _TEXT))
        asked = json_object(idea=_NUMBER, question=_TEXT, answer=_TEXT)
        schema = json_object(
            hook=_TEXT,
            scenes={"type": "array", "items": scene},
            closing=_TEXT,
            recall={"type": "array", "items": asked},
        )
        # Une formule qu'il a sous les yeux, l'IA la récite : à l'oreille, elle ne sert à rien.
        told_ideas = tuple(
            replace(idea, text=without_symbols(idea.text), formula="") for idea in theme.ideas
        )
        text = _theme_text(replace(theme, ideas=told_ideas), mistakes, part)
        answer = self._ask(f"{COURSE_RULES}\n\n{PODCAST_RULES}", text, schema)
        talk = [Reply(self._as_question(_text(answer, "hook")))]
        for item in _items(answer, "scenes"):
            said = {
                name: _text(item, name, _MAX_EXPLANATION_CHARS, required=False)
                for name in _SCENE_PARTS
            }
            # Sans l'une de ses répliques, la suite n'y répondrait plus.
            if all(said.values()):
                said["ask"] = self._as_question(said["ask"])
                talk += [Reply(_said(said[name]), role) for name, role in _SCENE_PARTS.items()]
        if len(talk) == 1:
            raise AiError(AiProblem.FAILED)
        talk.append(Reply(_said(_text(answer, "closing", _MAX_EXPLANATION_CHARS))))
        names_matter = any(idea.kind is IdeaKind.FACT for idea in theme.ideas)
        recall: list[Reply] = []
        for item in _items(answer, "recall"):
            question, told = (_text(item, name, required=False) for name in ("question", "answer"))
            if question and told and is_worth_asking(question, told, names_matter=names_matter):
                question = self._as_question(question)
                recall += [Reply(question, is_learner=True, is_question=True), Reply(_said(told))]
        return Episode(tuple(talk), tuple(recall), self._code)

    def _as_question(self, text: str) -> str:
        """`text` avec son point d'interrogation : sans lui, la voix ne monte pas à la fin."""
        mark = " ?" if self._code == "fr" else "?"
        text = as_said(text)
        return text if text.endswith("?") else f"{text.rstrip(' .!')}{mark}"

    def write_quiz(self, asked: Sequence[IdeaProgress]) -> tuple[QuizQuestion, ...]:
        """Questions à choix multiples sur des idées du cours, selon ce que l'élève en sait.

        Elles restent à relire avec `check_quiz`. Ce sont deux demandes à part : si l'IA fait
        attendre entre les deux, la première n'est pas à refaire.

        Raises:
            AiError: Aucune question utilisable.
        """
        wrong = json_object(text=_TEXT, confusion=_TEXT)
        question = json_object(
            idea=_NUMBER,
            is_hard=_YES_NO,
            question=_TEXT,
            answer=_TEXT,
            reason=_TEXT,
            wrong={"type": "array", "items": wrong},
        )
        schema = json_object(questions={"type": "array", "items": question})
        ideas = [one.idea for one in asked]
        listed = "\n".join(
            f"{line}\n   {_level(one)}" for line, one in zip(_numbered(ideas), asked, strict=True)
        )
        rules = QUIZ_RULES.format(starts=self._confusion_starts)
        answer = self._ask(rules, _quoted("Idées", listed), schema)
        found = (_quiz_question(item, ideas) for item in _items(answer, "questions"))
        questions = tuple(question for question in found if question is not None)
        if not questions:
            raise AiError(AiProblem.FAILED)
        return questions

    def check_quiz(self, questions: Sequence[QuizQuestion]) -> tuple[QuizQuestion, ...]:
        """Questions qui n'ont qu'une bonne réponse : l'IA les refait sans savoir laquelle."""
        ideas = tuple(dict.fromkeys(question.idea for question in questions))
        checked = json_object(question=_NUMBER, acceptable=_TEXTS)
        schema = json_object(checked={"type": "array", "items": checked})
        # La bonne réponse change de place : sinon l'IA la reconnaîtrait à son rang.
        orders = [
            sorted(question.choices, key=lambda choice: plain(choice.text))
            for question in questions
        ]
        written = "\n\n".join(
            "\n".join(
                (
                    f"{number}. {question.text}",
                    *(f"{letter}) {c.text}" for letter, c in zip(_LETTERS, order, strict=True)),
                )
            )
            for number, (question, order) in enumerate(zip(questions, orders, strict=True), start=1)
        )
        text = f"{_quoted('Idées', chr(10).join(_numbered(ideas)))}\n\n{_quoted('Quiz', written)}"
        answer = self._ask(QUIZ_CHECK_RULES, text, schema)
        accepted = {
            item.get("question"): {str(letter)[:1].upper() for letter in item["acceptable"]}
            for item in _items(answer, "checked")
            if isinstance(item.get("acceptable"), list)
        }
        return tuple(
            question
            for number, (question, order) in enumerate(zip(questions, orders, strict=True), start=1)
            if accepted.get(number)
            == {letter for letter, c in zip(_LETTERS, order, strict=True) if c.is_right}
        )

    def practise(
        self,
        kind: StudyMode,
        subject: str,
        notions: Sequence[str],
        turns: Sequence[Turn],
        part: CoursePart | None = None,
        *,
        total: int = PRACTICE_QUESTIONS,
        mistakes: Sequence[str] = (),
    ) -> PracticeStep:
        """Corrige la dernière réponse et pose la question suivante.

        Args:
            kind: Questions progressives ou oral blanc.
            subject: Matière.
            notions: Notions à travailler, la plus fragile d'abord.
            turns: Questions déjà posées et réponses de l'élève.
            part: Pages du cours à travailler, `None` si l'élève n'en a pas donné.
            total: Questions à poser en tout.
            mistakes: Ce que l'élève a confondu avant cette séance.
        """
        schema = json_object(
            # Pas affiché : la bonne réponse d'abord, pour ne pas corriger une erreur par une autre.
            exact_quote=_TEXT,
            is_right=_YES_NO,
            feedback=_TEXT,
            names_matter=_YES_NO,
            # Deux : si la première n'apprend rien, inutile de redemander à l'IA.
            questions=_TEXTS,
            notion=_TEXT,
        )
        done = len(turns) >= total
        progress = (
            "Toutes les questions ont été posées : corrige la dernière réponse et fais le bilan."
            if done
            else f"Pose la question {len(turns) + 1} sur {total}."
        )
        exchanges = "\n".join(f"Question : {t.question}\nRéponse : {t.answer}" for t in turns)
        text = "\n\n".join(
            (
                f"Matière : {subject}",
                f"Notions, la plus fragile d'abord : {', '.join(notions) or 'aucune encore'}",
                _quoted("Ses erreurs d'avant", "\n".join(mistakes) or "Aucune pour l'instant."),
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
            question="" if done else _good_question(answer),
            notion=_text(answer, "notion", _MAX_NAME_CHARS, required=False),
        )

    def _ask(
        self, rules: str, text: str, schema: dict[str, Any], *, effort: Effort = "medium"
    ) -> dict[str, Any]:
        spoken = [SPOKEN_RULES] if SPOKEN_MARK in text else []
        rules = "\n\n".join([COMMON_RULES.format(language=self._language), *spoken, rules])
        return self._ask_ai(rules, text, schema, max_tokens=_MAX_TOKENS, effort=effort)


def _numbered(ideas: Sequence[Idea]) -> list[str]:
    """Une ligne par idée, telle que l'IA la reçoit."""
    return [
        f"{number}. {idea.title} : {idea.text} {idea.formula}".rstrip()
        for number, idea in enumerate(ideas, start=1)
    ]


def _theme_text(theme: Theme, mistakes: Sequence[str], part: CoursePart | None) -> str:
    """Un thème, ses pages et les erreurs de l'élève, tels que l'IA les reçoit."""
    listed = "\n".join(_numbered(theme.ideas))
    return "\n\n".join(
        (
            "Aucune page de cours." if part is None else _pages(theme.title, part),
            f"Thème : {theme.title}. But : {theme.goal}\n{_quoted('Idées', listed)}",
            _known_mistakes(mistakes),
        )
    )


def _said(text: str) -> str:
    """Une réplique du podcast, avec le point final que l'IA oublie parfois."""
    text = as_said(text)
    return text if text.endswith((".", "!", "?", "…")) else f"{text}."


def _known_mistakes(mistakes: Sequence[str]) -> str:
    return _quoted("Erreurs de l'élève", "\n".join(mistakes) or "Aucune pour l'instant.")


def _chosen(ideas: Sequence[Idea], item: dict[str, Any]) -> Idea | None:
    """Idée dont l'IA a donné le numéro, `None` s'il n'existe pas."""
    number = item.get("idea")
    return ideas[number - 1] if isinstance(number, int) and 1 <= number <= len(ideas) else None


def _level(progress: IdeaProgress) -> str:
    """Ce que l'élève sait d'une idée, pour que l'IA choisisse ses questions."""
    if progress.mistake:
        return f"L'élève s'est trompé : {progress.mistake}"
    if progress.state is IdeaState.WEAK:
        return "L'élève s'est trompé."
    return "Déjà sue." if progress.state is IdeaState.KNOWN else "Pas encore sue."


def _quiz_question(item: dict[str, Any], ideas: Sequence[Idea]) -> QuizQuestion | None:
    """Question de l'IA, `None` si elle n'apprend rien ou si sa réponse se devine."""
    idea = _chosen(ideas, item)
    question, answer = (_text(item, name, required=False) for name in ("question", "answer"))
    names_matter = any(one.kind is IdeaKind.FACT for one in ideas)
    if idea is None or not question or not answer:
        return None
    if not is_worth_asking(question, answer, names_matter=names_matter):
        return None
    wrong = [
        Choice(_text(one, "text", required=False), False, _text(one, "confusion", required=False))
        for one in _items(item, "wrong")[:_WRONG_CHOICES]
    ]
    texts = [answer, *(choice.text for choice in wrong)]
    if len({plain(text) for text in texts if text}) != _WRONG_CHOICES + 1:
        return None
    if any(_ALL_OR_NONE.match(plain(text)) for text in texts):
        return None
    # Une réponse bien plus longue que les autres se reconnaît sans rien savoir.
    if len(answer) > _MAX_LENGTH_RATIO * max(len(choice.text) for choice in wrong):
        return None
    choices = (Choice(answer, is_right=True), *wrong)
    reason = _text(item, "reason", required=False)
    return QuizQuestion(idea, question, choices, reason, item.get("is_hard") is True)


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
    pages = _quoted(f"Pages du cours « {title} »", part.text)
    if not part.abbreviations:
        return pages
    meanings = " ; ".join(f"{name} = {text}" for name, text in part.abbreviations.items())
    return f"{pages}\n{_quoted('Sigles du cours', meanings)}"


def _page(item: dict[str, Any], part: CoursePart) -> int:
    page = item.get("page")
    return page if isinstance(page, int) and part.first <= page <= part.last else 0


def _source(item: dict[str, Any], part: CoursePart) -> tuple[int, str]:
    """Page et phrase du cours d'où vient une réponse, telles qu'elles sont dans le cours.

    L'IA se trompe parfois de page : la phrase qu'elle a recopiée dit où elle est vraiment. Une
    phrase introuvable donne la page annoncée, et une phrase vide.
    """
    proof, finder = _text(item, "exact_quote", required=False), QuoteFinder(part.text)
    pieces = sorted(_BETWEEN_QUOTES.split(proof), key=len, reverse=True)
    span = next(filter(None, map(finder.find, (proof, *pieces))), None)
    if span is None:
        return _page(item, part), ""
    marks = [mark for mark in _PAGE_MARK.finditer(part.text) if mark.start() < span[1]]
    before = [mark for mark in marks if mark.start() <= span[0]]
    page = int(before[-1][1]) if before else _page(item, part)
    return page, " ".join(_PAGE_MARK.sub(" ", part.text[span[0] : span[1]]).split())


def _is_good_card(kind: str, item: dict[str, Any], part: CoursePart, names_matter: bool) -> bool:
    question = _text(item, "question", required=False)
    answer = _text(item, "answer", required=False)
    if not question or not is_worth_asking(question, answer, names_matter=names_matter):
        return False
    # Une formule est souvent réécrite : elle ne se retrouve pas toujours telle quelle.
    return kind == _FORMULA_CARD or bool(_source(item, part)[1])


def _ideas(
    theme: dict[str, Any], part: CoursePart, noted: set[str], *, names_matter: bool
) -> tuple[Idea, ...]:
    """Idées d'un thème qui valent la peine. Ajoute leurs noms à `noted`."""
    ideas: list[Idea] = []
    for item in _items(theme, "ideas"):
        title = _bare_title(_text(item, "title", _MAX_IDEA_TITLE_CHARS, required=False))
        text = _text(item, "text", required=False)
        question = _text(item, "question", required=False)
        page, source = _source(item, part)
        kind = _kind(_text(item, "kind", required=False))
        if not title or not text or same_name(title) in noted:
            continue
        # Une formule est souvent réécrite : sa phrase ne se retrouve pas toujours.
        if not source and kind is not IdeaKind.FORMULA:
            continue
        if item.get("importance") == _DETAIL or (kind is IdeaKind.FACT and not names_matter):
            continue
        if not is_about_the_subject(question):
            # L'idée est bonne, sa question renvoie au document : on se passe de la question.
            question = ""
        elif not is_worth_asking(question, text, names_matter=names_matter):
            continue
        noted.add(same_name(title))
        formula = _text(item, "formula", required=False)
        ideas.append(Idea(title, text, kind, _readable(formula), question, _shown(source), page))
    return tuple(ideas)


def _kind(name: str) -> IdeaKind:
    """Sorte d'une idée. L'IA en invente parfois une : c'est alors une chose à retenir."""
    return IdeaKind(name) if name in set(IdeaKind) else IdeaKind.RESULT


def _bare_title(title: str) -> str:
    """Nom de l'idée, sans l'étiquette que la carte affiche déjà au-dessus."""
    bare = _REPEATED_KIND.sub("", title)
    return bare[:1].upper() + bare[1:]


def _shown(source: str) -> str:
    """Phrase du cours à montrer à l'élève, vide si c'est une formule : la page suffit alors."""
    if "\\" in source or len(_WORD.findall(source)) < _MIN_SENTENCE_WORDS:
        return ""
    return _readable(source.replace("$", ""))


def _readable(formula: str) -> str:
    """Formule sans accolades : « x^{2} » devient « x^2 », « x^{a+b} » devient « x^(a+b) »."""
    formula = _INTEGRAL.sub("∫", _DOTTED.sub("\\1\u0307", formula))
    return _BRACED.sub(lambda m: m[1] if len(m[1]) <= 1 else f"({m[1]})", formula)


def _good_question(answer: dict[str, Any]) -> str:
    """Première question proposée qui fait apprendre quelque chose.

    Raises:
        AiError: Aucune des deux.
    """
    proposed = answer.get("questions")
    names_matter = answer.get("names_matter") is True
    for question in proposed if isinstance(proposed, list) else []:
        text = _text({"question": question}, "question", required=False)
        if text and is_worth_asking(text, "", names_matter=names_matter):
            return text
    raise AiError(AiProblem.FAILED)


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
    text = " ".join(value.translate(PLAIN_SIGNS).split()) if isinstance(value, str) else ""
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
