"""Tests de la pièce jointe : ce que dit le message."""

from __future__ import annotations

import pytest

from modules.email_coach.attachment import announces_attachment, mentions_picture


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
        # Avant même que la faute soit corrigée.
        "Tu trouvera mon cv si join",
        "Voici mon CV en piece joins",
        "Je vous joint mon relevé",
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
        "Si Joinville vous convient, on s'y retrouve",
        "On se joint à vous demain",
        "I received the report you sent in the attachment",
        "She is really attached to her dog",
    ],
)
def test_the_message_announces_nothing(text: str) -> None:
    assert not announces_attachment(text)


def test_the_message_talks_about_a_picture() -> None:
    assert mentions_picture("Voici la capture d'écran ci-jointe")
    assert not mentions_picture("Voici le devis ci-joint")
