"""Méthode d'analyse ajoutée par la personne, et ce qu'elle donne sur une société."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class MethodProblem(StrEnum):
    """Pourquoi un fichier ne devient pas une méthode."""

    UNREADABLE = "unreadable"
    EMPTY = "empty"
    TOO_LONG = "too_long"
    ALREADY_THERE = "already_there"
    TOO_MANY = "too_many"
    NOT_SAVED = "not_saved"


class Refusal(StrEnum):
    """Pourquoi une phrase de l'IA n'est pas montrée."""

    UNKNOWN_NUMBER = "unknown_number"
    ADVICE = "advice"
    LINK = "link"
    # Elle parle d'un mot de passe : une méthode piégée peut en demander un.
    ACCESS = "access"


@dataclass(frozen=True)
class Method:
    """Un texte de consignes écrit par quelqu'un d'autre : jamais un ordre pour Iris.

    Attributes:
        key: Empreinte de son texte.
        name: Son nom.
        description: À quoi elle sert, d'après son auteur. Peut être vide.
        licence: Sa licence, d'après son auteur. Peut être vide.
        text: Ses consignes.
        added_on: Jour de son ajout.
        allowed_on: Jour où la personne l'a autorisée, `None` tant qu'elle ne l'a pas fait.
    """

    key: str
    name: str
    description: str
    licence: str
    text: str = field(repr=False)
    added_on: date
    allowed_on: date | None = None


@dataclass(frozen=True)
class AnswerPart:
    """Une partie de la réponse.

    Attributes:
        title: Son titre.
        sentences: Ses phrases, déjà vérifiées.
    """

    title: str
    sentences: tuple[str, ...]


@dataclass(frozen=True)
class MethodAnswer:
    """Ce que l'IA a tiré d'une fiche avec une méthode.

    Attributes:
        parts: Ce qui peut être montré.
        missing: Ce que la méthode demande, et que la fiche ne dit pas.
        refused: Raison de chaque phrase retirée.
    """

    parts: tuple[AnswerPart, ...]
    missing: tuple[str, ...]
    refused: tuple[Refusal, ...]
