"""Plan d'un cours : ses thèmes et les idées à retenir, d'où viennent la carte et le guide."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum

from shared.plain_text import plain


class IdeaKind(StrEnum):
    """Ce qu'une idée apprend à l'élève."""

    DEFINITION = "definition"
    RESULT = "result"
    METHOD = "method"
    FORMULA = "formula"
    CAUSE = "cause"
    CONDITION = "condition"
    PITFALL = "pitfall"
    FACT = "fact"


@dataclass(frozen=True)
class Idea:
    """Une chose à retenir."""

    title: str = field(repr=False)
    text: str = field(repr=False)
    kind: IdeaKind = IdeaKind.DEFINITION
    formula: str = field(default="", repr=False)
    # Question dont `text` est la réponse, vide si l'IA n'en a pas donné de bonne.
    question: str = field(default="", repr=False)
    # Phrase du cours d'où elle vient, recopiée du cours et jamais de l'IA. Page 0 : inconnue.
    source: str = field(default="", repr=False)
    page: int = 0


@dataclass(frozen=True)
class Theme:
    """Branche de la carte : un sujet, ce qu'il faut savoir en faire, et ses idées."""

    title: str = field(repr=False)
    goal: str = field(repr=False)
    ideas: tuple[Idea, ...] = ()


@dataclass(frozen=True)
class Outline:
    """Ce qu'Iris a lu d'un cours jusqu'ici."""

    themes: tuple[Theme, ...] = ()
    # Dernière page lue, 0 si la lecture n'a pas commencé.
    last_page: int = 0


def _subject_of(title: str) -> frozenset[str]:
    """Mots d'un thème, sans leur ordre : « A contre B » et « B contre A » sont le même."""
    return frozenset(same_name(title).split())


def merged(readings: Iterable[Sequence[Theme]]) -> tuple[Theme, ...]:
    """Réunit les lectures d'un cours, dans l'ordre : un thème repris plus loin n'en fait qu'un.

    Args:
        readings: Thèmes trouvés à chaque lecture.
    """
    themes: dict[frozenset[str], Theme] = {}
    known: set[str] = set()
    for theme in (theme for reading in readings for theme in reading):
        ideas = []
        for idea in theme.ideas:
            if same_name(idea.title) not in known:
                known.add(same_name(idea.title))
                ideas.append(idea)
        opened = themes.get(_subject_of(theme.title), replace(theme, ideas=()))
        if ideas:
            themes[_subject_of(theme.title)] = replace(opened, ideas=(*opened.ideas, *ideas))
    return tuple(themes.values())


def same_name(title: str) -> str:
    """Forme commune à deux titres qui disent la même chose, aux accents et aux espaces près."""
    return " ".join(plain(title).split())


def themes_to_json(themes: Sequence[Theme]) -> str:
    """Écrit des thèmes pour le carnet."""
    return json.dumps([asdict(theme) for theme in themes], ensure_ascii=False)


def themes_from_json(content: str) -> tuple[Theme, ...]:
    """Relit ce que `themes_to_json` a écrit."""
    return tuple(
        Theme(
            theme["title"],
            theme["goal"],
            tuple(Idea(**{**idea, "kind": IdeaKind(idea["kind"])}) for idea in theme["ideas"]),
        )
        for theme in json.loads(content)
    )
