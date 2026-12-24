"""Tests des fautes qu'Iris corrige sans le correcteur."""

from __future__ import annotations

import pytest

from modules.writing_coach.own_rules import own_corrections


def _corrected(text: str) -> str:
    for found in sorted(own_corrections(text), key=lambda found: found.start, reverse=True):
        assert text[found.start :].startswith(found.wrong)
        text = text[: found.start] + found.fix + text[found.start + len(found.wrong) :]
    return text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Bonjo Madame", "Bonjour Madame"),
        ("Merci\nCordialemen,", "Merci\nCordialement,"),
        ("je m'appe Paul", "je m'appelle Paul"),
        ("je pense quil vient, puisquon part", "je pense qu'il vient, puisqu'on part"),
        ("Quest ce que tu fais ?", "Qu'est-ce que tu fais ?"),
        ("mon cv si join", "mon cv ci-joint"),
        ("voir la piece joint", "voir la pièce jointe"),
        ("les pieces joint", "les pièces jointes"),
        ("j'ai un rendez vous", "j'ai un rendez-vous"),
        ("bon week end", "bon week-end"),
        ("suite à l'appelle de Paul", "suite à l'appel de Paul"),
        ("j'ai fini mon travaille", "j'ai fini mon travail"),
        ("je suis à l'accueille", "je suis à l'accueil"),
        ("c'étais bien", "c'était bien"),
        ("j'ai pas eut le temps", "j'ai pas eu le temps"),
        ("ta vu le match ?", "t'as vu le match ?"),
        ("ta raison", "t'as raison"),
        ("Il manquent deux pages", "Il manque deux pages"),
        ("il y a beaucoup de chose à voir", "il y a beaucoup de choses à voir"),
        ("il nous a donner un exercice", "il nous a donné un exercice"),
        ("merci de me tenir informer", "merci de me tenir informé"),
        ("qu'en penser vous ?", "qu'en pensez-vous ?"),
        ("pouvez-vous m'aidez ?", "pouvez-vous m'aider ?"),
        ("bonne soiré à tous", "bonne soirée à tous"),
        ("tu as raisons", "tu as raison"),
        ("Désoler pour le retard", "Désolé pour le retard"),
        ("merci de me rappelé demain", "merci de me rappeler demain"),
    ],
)
def test_a_known_fault_is_corrected(text: str, expected: str) -> None:
    assert _corrected(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Un accueil cordial.\nCordial accueil à tous",
        "La quille est tombée",
        "Si Joinville vous convient",
        "Vous rendez vous-même les clés",
        "Il le travaille depuis hier",
        "Il conseille ses clients et accueille les nouveaux",
        "J'appelle après l'appel de Paul",
        "J'étais là, tu étais là",
        "Ta réponse est arrivée, ta raison aussi",
        "Ils manquent deux réunions",
        "Il manquent d'argent",
        "C'est peu de chose",
        "Il nous a hier donné un exercice",
        "C'est à nous à donner l'exemple",
        "Je dois vous informer du retard",
        "Pouvez-vous venir chez nous ?",
        "Avez-vous assez de temps ?",
        "Pour ces raisons, tu as raison",
        "Je ne veux pas vous désoler",
        "Je suis malade de l'été à l'hiver",
        "Un mot de vous, André",
        "Merci de me rappeler, je vous ai appelé",
    ],
)
def test_a_right_text_is_left_alone(text: str) -> None:
    assert _corrected(text) == text


def test_a_correction_never_shows_its_text_in_logs() -> None:
    (found,) = own_corrections("mon cv si join")
    assert "join" not in repr(found).replace(found.explanation, "")
