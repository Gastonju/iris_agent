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
        "Vous trouverez le devis en annexe",
        "Vous trouverez le document en attaché",
        "Mon dossier est joint à ce message",
        "Pièce jointe : CV.pdf",
        "Je me permets d'envoyer mon CV en pièce jointe",
        "Voici votre devis en pièce jointe",
        "Please find attached my report.",
        "I've attached the invoice",
        "See the attachment for details",
        "Attached is the file you asked for",
        "Attaching my resume",
        "Enclosed is my application",
        "J'ai bien reçu ton mail. Mon rapport est en pièce jointe.",
    ],
)
def test_the_message_announces_a_file(text: str) -> None:
    assert announces_attachment(text)


@pytest.mark.parametrize(
    "text",
    [
        "Voici mon CV",
        "Bonjour,\nvoici mon rapport.\nCordialement",
        "Voilà le devis demandé",
        "Voici enfin mon dernier rapport de stage",
        "Voici les documents que vous m'avez demandés",
        "Voici le rapport pour la réunion de demain",
        "Je vous envoie mon CV et ma lettre de motivation.",
        "je vous envoi le raport de stage, voila mon cv",
        "Je t’envoie le fichier",
        "J'envoie la facture",
        "Je vous envoie comme convenu le contrat signé",
        "Je vous renvoie la convention signée",
        "Je te transmets l'attestation",
        "Je vous fais parvenir mon dossier de candidature",
        "Je te fais suivre deux documents",
        "Je me permets de vous envoyer mon CV",
        "Voici, comme demandé, le contrat",
        "Voici la version corrigée du mémoire",
        "J'espère que tu vas bien, je t'envoie les photos",
        "Vous trouverez mon relevé de notes",
        "Veuillez trouver ma candidature pour le stage",
        "Hi John,\nhere is my report.",
        "Here's the invoice",
        "Here are the signed contracts",
        "I'm sending you my resume",
        "I am sending the final draft",
        "Hi, sending you the slides",
        "Please find my cover letter",
    ],
)
def test_the_file_is_guessed_without_the_word_joined(text: str) -> None:
    """Retour de Lucas : sans « ci-joint », Iris ne disait rien."""
    assert announces_attachment(text)


@pytest.mark.parametrize(
    "text",
    [
        # Plus tard, ou peut-être.
        "Je t'envoie le rapport demain",
        "Je vous envoie le devis dès que possible",
        "I'm sending you the report tomorrow",
        "Je vous enverrai le contrat",
        "Tu veux que je t'envoie le document ?",
        "Je t'envoie le fichier ?",
        "Dis-moi si je t'envoie le dossier",
        "Je t'envoie pas le rapport",
        # Déjà fait, ou par quelqu'un d'autre.
        "Je vous ai envoyé le rapport hier",
        "I sent you the file yesterday",
        "Tu m'as dit : voici le rapport",
        # Autrement qu'en pièce jointe.
        "Voici le lien vers le document",
        "Voici le document : https://exemple.fr/doc",
        "Voici mon rapport, il est sur le Drive",
        "Here is the link to the file",
        "Vous trouverez le document sur Moodle",
        "Je vous envoie le contrat par courrier",
        # Écrit dans le mail.
        "Voici le planning : lundi réunion, mardi repos",
        "Voici ci-dessous le compte rendu",
        # Autre chose qu'un fichier.
        "Voici mon numéro",
        "Voici ce que dit le rapport",
        "Voici un extrait du rapport",
        "Voici la liste des documents à fournir",
        "Je vous envoie ce mail pour prendre de vos nouvelles",
        "Je vous renvoie à mon rapport",
        "Le rapport est fini",
        "Je travaille sur le dossier",
        "Je passe les photos au montage",
        "Je passe le contrat en revue",
        "Here is what I think about the report",
    ],
)
def test_nothing_is_guessed_when_in_doubt(text: str) -> None:
    assert not announces_attachment(text)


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
        "Je joins les deux bouts",
        "Peux-tu m'envoyer le fichier en pièce jointe ?",
        "Merci d'envoyer votre CV en pièce jointe",
        "Renvoyez-moi le contrat signé en pièce jointe",
        "I received the report you sent in the attachment",
        "She is really attached to her dog",
    ],
)
def test_the_message_announces_nothing(text: str) -> None:
    assert not announces_attachment(text)


def test_the_message_talks_about_a_picture() -> None:
    assert mentions_picture("Voici la capture d'écran ci-jointe")
    assert not mentions_picture("Voici le devis ci-joint")
