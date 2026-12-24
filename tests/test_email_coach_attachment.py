"""Tests de la pièce jointe oubliée : ce que dit le message, et quand Iris alerte."""

from __future__ import annotations

import pytest

from modules.email_coach.attachment import announces_attachment, lacks_attachment


class FakeFinder:
    """Fenêtre de mail dont le test choisit le contenu."""

    def __init__(self, answer: bool | None) -> None:
        self.answer = answer
        self.asked: list[bool] = []

    def has_attachment(self, *, pictures_count: bool) -> bool | None:
        self.asked.append(pictures_count)
        return self.answer


@pytest.mark.parametrize(
    "text",
    [
        "Bonjour, je vous envoie mon rapport en pièce jointe.",
        "Voici le devis en piece jointe",
        "Tu trouveras les photos en pièces jointes !",
        "Le détail est en PJ.",
        "Veuillez trouver ci-joint mon CV",
        "ci joint les documents demandés",
        "Merci pour votre retour. Vous trouverez la facture ci-jointe.",
        "Je vous joins le planning de la semaine",
        "Je joins mon relevé de notes.",
        "J'ai joint le fichier Excel",
        "Je t’ai joint le compte rendu",
        "Pour le prix, voir pièce jointe",
        "Voir le fichier joint pour le détail",
        "Please find attached my report.",
        "I've attached the invoice",
        "See the attachment for details",
        "Attached is the file you asked for",
        "J'ai bien reçu ton mail. Mon rapport est en pièce jointe.",
    ],
)
def test_the_message_announces_a_file(text: str) -> None:
    assert announces_attachment(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "On se voit demain à 14 h ?",
        "Merci pour votre pièce jointe.",
        "J'ai bien reçu le document en pièce jointe",
        "Le contrat que vous m'avez envoyé en pièce jointe est parfait",
        "Je n'arrive pas à ouvrir ta pièce jointe",
        "Je ne mets pas de pièce jointe cette fois",
        "Je n'ai pas réussi à le joindre par téléphone",
        "Je suis très attaché à ce projet",
        "Le compte joint de mes parents",
        "I received the report you sent in the attachment",
        "She is really attached to her dog",
    ],
)
def test_the_message_announces_nothing(text: str) -> None:
    assert not announces_attachment(text)


@pytest.mark.parametrize(("found", "expected"), [(False, True), (True, False), (None, False)])
def test_iris_warns_only_when_sure(found: bool | None, expected: bool) -> None:
    assert lacks_attachment("Voici le devis en pièce jointe", FakeFinder(found)) is expected


def test_the_window_is_not_searched_for_nothing() -> None:
    finder = FakeFinder(False)
    assert not lacks_attachment("On se voit demain ?", finder)
    assert finder.asked == []


def test_a_pasted_picture_counts_only_if_the_message_talks_about_one() -> None:
    finder = FakeFinder(False)
    lacks_attachment("Voici la capture d'écran ci-jointe", finder)
    lacks_attachment("Voici le devis ci-joint", finder)
    assert finder.asked == [True, False]
