"""Tests du ton : quels mots sont familiers, et pour qui ils le sont trop."""

from __future__ import annotations

import pytest

from modules.email_coach.tone import familiar_words, tone_advice
from shared.mail_advice import MailAdvice

_REPORT = "Salut,\nvoici mon rapport de stage, dis-moi si ça va.\nA+\nGaston"


def _polite(text: str, *header: str) -> str:
    """Texte une fois les mots trop familiers remplacés."""
    for words in reversed(tone_advice(text, header).familiar):
        end = words.start + len(words.words)
        assert text[words.start : end] == words.words
        text = text[: words.start] + words.formal + text[end:]
    return text


# ─── Mots familiers ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Salut, je vous écris.\nA+", ["Salut", "A+"]),
        ("coucou, voici le devis. à plus", ["coucou", "à plus"]),
        ("Slt\nJe vous envoie ça\nBisous !", ["Slt", "Bisous !"]),
        ("Je vous l'envoie, @+ Gaston", ["@+"]),
        ("Voici le doc. À plus tard Gaston", ["À plus tard"]),
        ("Je l'ai fait pcq c'est bcp mieux, stp", ["pcq", "bcp", "stp"]),
        ("Il y a des trucs à revoir au boulot", ["trucs", "boulot"]),
        ("Bonjour, dsl pour le retard", ["dsl"]),
    ],
)
def test_familiar_words_are_found_in_order(text: str, expected: list[str]) -> None:
    assert [words.words for words in familiar_words(text)] == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Bonjour Madame, voici mon rapport. Cordialement",
        "Le salut vient de là, dit-on souvent.",
        "Merci pour le cours de C++",
        "Il y en a plus que la semaine dernière",
        "Ma note est A+ en maths",
        "A plus tard dans la journée si vous voulez",
        "Écris-moi à stp@exemple.fr pour le devis",
        "Il me faut plus de trucs",
        "Hello Sarah, please find my report. Ciao",
    ],
)
def test_ordinary_words_are_left_alone(text: str) -> None:
    assert familiar_words(text) == ()


def test_positions_survive_accents_and_odd_letters() -> None:
    text = "İ é e\u0301 œ : je vous l'envoie bcp plus tard"
    [words] = familiar_words(text)
    assert text[words.start :].startswith("bcp plus")


# ─── Pour qui ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("header", "recipient", "greeting"),
    [
        ("mme.laurent@ecole.example", "Madame Laurent", "Bonjour Madame Laurent"),
        ("Mme Laurent <s.laurent@ecole.example>", "Madame Laurent", "Bonjour Madame Laurent"),
        ("À : M. Dupont", "Monsieur Dupont", "Bonjour Monsieur Dupont"),
        ("Mme de La Tour", "Madame de La Tour", "Bonjour Madame de La Tour"),
        # « Sophie » ou « Laurent » : lequel est le nom ?
        ("Madame Sophie Laurent", "Madame", "Bonjour Madame"),
        ("Prof. Martin", "Prof. Martin", "Bonjour"),
        ("secretariat.master@ecole.example", "secretariat.master@ecole.example", "Bonjour"),
        ("RH <rh@entreprise.example>", "rh@entreprise.example", "Bonjour"),
    ],
)
def test_a_formal_recipient_deserves_a_polite_mail(
    header: str, recipient: str, greeting: str
) -> None:
    advice = tone_advice(_REPORT, ("Paul", header))
    assert (advice.recipient, advice.greeting) == (recipient, greeting)
    assert [words.words for words in advice.familiar] == ["Salut", "A+"]


@pytest.mark.parametrize(
    "header",
    [
        (),
        ("paul@exemple.fr",),
        ("Sophie Laurent <s.laurent@ecole.example>",),
        # L'initiale d'un prénom, pas « Monsieur ».
        ("m.dupont@exemple.fr",),
        ("M. Dupont vous appellera demain",),
        ("Madame, Monsieur,",),
        ("information@exemple.fr",),
    ],
)
def test_a_friend_can_be_greeted_with_salut(header: tuple[str, ...]) -> None:
    assert tone_advice(_REPORT, header) == MailAdvice()


def test_the_dot_of_a_title_does_not_end_the_greeting() -> None:
    advice = tone_advice("Bonjour M. Petit, ouais je suis dispo", ())
    assert [words.words for words in advice.familiar] == ["ouais"]


def test_someone_known_well_keeps_a_casual_tone_despite_the_title() -> None:
    text = "Salut Sophie, tu peux m'envoyer le doc ? A+"
    assert tone_advice(text, ("Mme Laurent",)) == MailAdvice()
    assert tone_advice("Salut Sophie, vous allez bien ? A+", ("Mme Laurent",)).familiar


@pytest.mark.parametrize(
    ("text", "header", "is_too_casual"),
    [
        # Le texte vouvoie une seule personne.
        ("Salut, je vous envoie mon rapport. A+", ("s@ecole.example",), True),
        ("Salut, vous venez samedi ? A+", ("a@b.fr", "c@d.fr"), False),
        ("Salut, vous venez samedi ? A+", (), False),
        ("Salut les gars, vous venez samedi ? A+", ("groupe@b.fr",), False),
        # « Vous » est ici l'entreprise de Paul.
        ("Salut Paul, vous avez reçu le colis ? A+", ("paul@b.fr",), False),
        # Le texte suffit, même sans connaître le destinataire.
        ("Salut Mme Laurent, voici le rapport", (), True),
        ("Bonjour Monsieur, tkt pour le rapport", (), True),
        ("Salut, veuillez trouver mon rapport", (), True),
        # Un titre suivi d'un nom, même tutoyé.
        ("Salut M Petit\n\nTu trouveras mon CV ci-joint", (), True),
        ("Coucou Mme Laurent, tu as reçu mon CV ?", (), True),
        ("Salut m petit, voici mon CV", (), True),
        ("Salut M, tu viens samedi ?", (), False),
        ("Salut prof, tu viens samedi ?", (), False),
        ("Salut Max Petit, tu viens samedi ?", (), False),
    ],
)
def test_the_text_itself_can_show_that_politeness_is_expected(
    text: str, header: tuple[str, ...], is_too_casual: bool
) -> None:
    assert bool(tone_advice(text, header).familiar) is is_too_casual


def test_the_greeting_names_the_recipient_when_the_mail_does_not() -> None:
    """Retour de Gaston : « Salut M Gaston » sans destinataire ne disait rien."""
    text = "Salut M Petit\n\nTu trouvera mon cv si join"
    advice = tone_advice(text, ())
    assert (advice.recipient, advice.greeting) == ("Monsieur Petit", "Bonjour Monsieur Petit")
    assert _polite(text).startswith("Bonjour M Petit\n")


# ─── Version polie ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Salut,\nvoici le rapport.\nA+\nGaston",
            "Bonjour Madame Laurent,\nvoici le rapport.\nBien cordialement\nGaston",
        ),
        # Le nom est déjà dans la salutation.
        ("Salut Madame, voici le rapport", "Bonjour Madame, voici le rapport"),
        (
            "Salut je vous envoie le rapport",
            "Bonjour, je vous envoie le rapport",
        ),
        (
            "Je vous l'envoie. A+ Gaston",
            "Je vous l'envoie. Bien cordialement, Gaston",
        ),
        ("Je vous l'envoie. A+, Gaston", "Je vous l'envoie. Bien cordialement, Gaston"),
        ("Merci d'avance pour le rapport, a+", "Merci d'avance pour le rapport, bien cordialement"),
        ("Stp envoyez-moi le devis", "S'il vous plaît envoyez-moi le devis"),
    ],
)
def test_the_polite_version_reads_well(text: str, expected: str) -> None:
    assert _polite(text, "mme.laurent@ecole.example") == expected


def test_nothing_private_is_shown_in_a_log() -> None:
    advice = tone_advice(_REPORT, ("mme.laurent@ecole.example",))
    assert "Laurent" not in repr(advice)
    assert "Salut" not in repr(advice)
