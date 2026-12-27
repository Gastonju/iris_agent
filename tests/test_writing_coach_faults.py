"""Tests de la lecture des réponses du correcteur, sans correcteur réel."""

from __future__ import annotations

from typing import Any

import pytest

from modules.writing_coach.faults import (
    Ask,
    Fault,
    Severity,
    corrected,
    find_faults,
    own_text,
    parse_answer,
    with_ai_faults,
)
from modules.writing_coach.text_language import Language


def _match(text: str, wrong: str, *fixes: str, **rule: str) -> dict[str, Any]:
    return {
        "offset": text.index(wrong),
        "length": len(wrong),
        "message": rule.get("message", "Une règle."),
        "replacements": [{"value": fix} for fix in fixes],
        "rule": {
            "id": rule.get("rule_id", "ACCORD"),
            "issueType": rule.get("issue_type", "grammar"),
            "category": {"id": rule.get("category", "CAT_GRAMMAIRE")},
        },
    }


def _answer(*matches: dict[str, Any], code: str = "fr", confidence: float = 0.99) -> dict[str, Any]:
    return {
        "language": {"detectedLanguage": {"code": code, "confidence": confidence}},
        "matches": list(matches),
    }


def _from(answers: dict[str, dict[str, Any]]) -> Ask:
    return lambda text, _language: answers[text]


def _pairs(faults: tuple[Fault, ...]) -> list[tuple[str, str]]:
    return [(fault.wrong, fault.fix) for fault in faults]


def test_a_grammar_fault_keeps_its_place_fix_and_rule() -> None:
    text = "je vous envoi mon rapport"
    faults = parse_answer(text, _answer(_match(text, "envoi", "envoie", message="Accord.")))
    assert _pairs(faults) == [("envoi", "envoie")]
    assert (faults[0].start, faults[0].end, faults[0].rule) == (8, 13, "Accord.")
    assert corrected(text, faults) == "je vous envoie mon rapport"


def test_emojis_count_for_two_in_the_corrector() -> None:
    text = "ok 😂👍 je vous envoi ça"
    match = _match(text, "envoi", "envoie")
    match["offset"] += 2
    assert _pairs(parse_answer(text, _answer(match))) == [("envoi", "envoie")]


@pytest.mark.parametrize(
    "rule",
    [
        {"issue_type": "typographical"},
        {"issue_type": "whitespace"},
        {"issue_type": "style"},
        {"category": "CASING"},
        {"category": "PONCTUATION_VIRGULE"},
        {"rule_id": "FRENCH_WHITESPACE"},
        {"rule_id": "P_V_PAS"},
        {"rule_id": "IL_Y_A"},
        {"rule_id": "CONFUSION_FUTUR_CON"},
        {"rule_id": "DE_MA_FAUTE"},
        {"rule_id": "BARBARISME_TU", "category": "CAT_TOURS_CRITIQUES"},
    ],
)
def test_layout_style_and_spoken_language_are_not_faults(rule: dict[str, str]) -> None:
    text = "j'ai pas compris"
    assert parse_answer(text, _answer(_match(text, "j'ai", "je n'ai", **rule))) == ()


@pytest.mark.parametrize(
    ("text", "word", "fix", "kept"),
    [
        ("mon raport est prêt", "raport", "rapport", True),
        ("un juor de plus", "juor", "jour", True),
        ("un evenement prévu", "evenement", "événement", True),
        ("le backtest est prêt", "backtest", "baquettent", False),
        ("avec Kowalczyk demain", "Kowalczyk", "Kowalski", False),
        ("Bonjou à tous", "Bonjou", "Bonjour", True),
        ("la doc PySide est là", "PySide", "Pyside", False),
        ("le lot b12x est là", "b12x", "b12", False),
        ("merci stp voilà", "stp", "step", False),
        # Au milieu d'une phrase, une majuscule annonce un nom, sauf pour « Monsieur ».
        ("Bon Monisuer Petit", "Monisuer", "Monsieur", True),
        ("avec Gaston Junionr", "Junionr", "Junior", False),
        ("la lettre d'aceuil", "aceuil", "accueil", True),
    ],
)
def test_unknown_words_need_a_close_suggestion(text: str, word: str, fix: str, kept: bool) -> None:
    answer = _answer(_match(text, word, fix, rule_id="FR_SPELLING_RULE", issue_type="misspelling"))
    assert bool(parse_answer(text, answer)) is kept


@pytest.mark.parametrize(
    ("text", "wrong", "fix", "category", "expected"),
    [
        ("les clients était là", "était", "étaient", "CAT_GRAMMAIRE", Severity.SERIOUS),
        ("il a manger hier", "manger", "mangé", "CAT_HOMONYMES_PARONYMES", Severity.SERIOUS),
        # Un seul accent, mais un autre mot.
        ("des trucs a changer", "a changer", "à changer", "CAT_HOMONYMES_PARONYMES", 3),
        ("il ma dit oui", "ma dit", "m'a dit", "AGREEMENT", Severity.SERIOUS),
        ("mon raport est là", "raport", "rapport", "TYPOS", Severity.MEDIUM),
        ("une reunion demain", "reunion", "réunion", "TYPOS", Severity.LIGHT),
        ("Dites moi tout", "Dites moi", "Dites-moi", "CAT_GRAMMAIRE", Severity.LIGHT),
        ("je me rappelle de tout", "rappelle de", "rappelle", "CAT_TOURS_CRITIQUES", 1),
    ],
)
def test_the_severity_of_a_fault(
    text: str, wrong: str, fix: str, category: str, expected: Severity
) -> None:
    (fault,) = parse_answer(text, _answer(_match(text, wrong, fix, category=category)))
    assert fault.severity == expected


@pytest.mark.parametrize(
    ("word", "fixes", "expected"),
    [
        ("jespere", ("espère", "espéré"), "j'espère"),
        ("lhistoire", ("l'histoire", "histoire"), "l'histoire"),
        ("Lamie", ("Ramie", "amie"), "L'amie"),
        ("raport", ("rapport", "ra port"), "rapport"),
        ("clavié", ("clavier", "laviez"), "clavier"),
        ("appellle", ("appelle-le", "Appelle-le", "appelle"), "appelle"),
        ("parceque", ("parce que", "parce"), "parce que"),
    ],
)
def test_a_letter_stuck_to_an_unknown_word_is_kept(
    word: str, fixes: tuple[str, ...], expected: str
) -> None:
    text = f"{word} encore une fois"
    answer = _answer(_match(text, word, *fixes, rule_id="FR_SPELLING_RULE", category="TYPOS"))
    assert _pairs(parse_answer(text, answer)) == [(word, expected)]


@pytest.mark.parametrize(
    ("text", "wrong", "fixes", "expected"),
    [
        ("sa ma plu hier", "ma plu", ("me plaire", "m'a (plu)"), [("ma plu", "m'a plu")]),
        ("ça ma fait rire", "ça ma", ("c'est ma", "ça me", "ça m'a"), [("ça ma", "ça m'a")]),
        ("possible de candidaté", "candidaté", ("(candidaté)",), []),
        ("quelque soit la date", "quelque soit", ("Quelle que soit",), None),
        ("je veux etre là", "etre", ("entre", "terre"), [("etre", "être")]),
        (
            "Vous trouveras mon CV",
            "Vous trouveras",
            ("Il vous trouvera", "Vous trouverez"),
            [("Vous trouveras", "Vous trouverez")],
        ),
        (
            "vous peut venir",
            "vous peut",
            ("Il vous peut", "vous pouvez"),
            [("vous peut", "vous pouvez")],
        ),
        ("il sont là", "il sont", ("ils ont", "ils sont"), [("il sont", "ils sont")]),
        (
            "ils vient demain",
            "ils vient",
            ("il vient", "ils viennent"),
            [("ils vient", "il vient")],
        ),
        ("c'est ma fautes", "ma fautes", ("mes fautes", "ma faute"), [("ma fautes", "ma faute")]),
    ],
)
def test_the_first_suggestion_is_not_always_the_best(
    text: str, wrong: str, fixes: tuple[str, ...], expected: list[tuple[str, str]] | None
) -> None:
    faults = parse_answer(text, _answer(_match(text, wrong, *fixes)))
    assert _pairs(faults) == (expected if expected is not None else [(wrong, "quelle que soit")])


@pytest.mark.parametrize(
    ("text", "wrong", "fixes", "rule_id", "expected"),
    [
        ("le rendu est decalé", "decalé", ("d'écalé", "décalé"), "FR_SPELLING_RULE", "décalé"),
        ("je vais apeller", "apeller", ("a peller", "appeler"), "FR_SPELLING_RULE", "appeler"),
        ("je travail ici", "travail", ("suis travail", "travaille"), "JE_VERBE", "travaille"),
        ("je vien demain", "vien", ("rien", "vienne", "viens"), "JE_VERBE", "viens"),
        ("je m'escuse", "escuse", ("esquisse", "excuse"), "JE_VERBE", "excuse"),
        ("je m'apelle Hugo", "apelle", ("appelle", "épelle"), "JE_VERBE", "appelle"),
        ("je tapelle", "tapelle", ("tavelle", "t'appelle"), "JE_VERBE", "t'appelle"),
        (
            "les cours commences",
            "commences",
            ("commencés", "commencent"),
            "ACCORD_SUJET_VERBE",
            "commencent",
        ),
    ],
)
def test_one_word_receives_its_most_likely_correction(
    text: str, wrong: str, fixes: tuple[str, ...], rule_id: str, expected: str
) -> None:
    answer = _answer(_match(text, wrong, *fixes, rule_id=rule_id))
    assert _pairs(parse_answer(text, answer)) == [(wrong, expected)]


def test_a_fault_right_after_another_waits_for_the_second_reading() -> None:
    """« Je les vu » donnait « je l'ai vis » : seul « les » était faux."""
    first, second = "je les vu hier", "je l'ai vu hier"
    answers = {
        first: _answer(_match(first, "les", "l'ai"), _match(first, "vu", "vis")),
        second: _answer(),
    }
    assert corrected(first, find_faults(first, _from(answers))) == second


def test_the_second_reading_never_undoes_a_rule_of_iris() -> None:
    """« si je viens, t'as vu » devenait « t'aie vu »."""
    first, second = "si je viens, ta vu le match", "si je viens, t'as vu le match"
    answers = {first: _answer(), second: _answer(_match(second, "as", "aie"))}
    assert corrected(first, find_faults(first, _from(answers))) == second


def test_a_number_never_changes() -> None:
    text = "ils gagnent 3 à 0 hier"
    assert parse_answer(text, _answer(_match(text, "3 à 0", "3 à"))) == ()


def test_another_word_is_not_a_correction() -> None:
    text = "tu as vu le match"
    disputed = {"category": "CAT_TOURS_CRITIQUES"}
    assert parse_answer(text, _answer(_match(text, "vu", "regardé", **disputed))) == ()


def test_the_second_reading_can_make_a_fault_more_serious() -> None:
    first, second = "et ca ma fait rire", "et ça ma fait rire"
    answers = {
        first: _answer(_match(first, "ca", "ça", category="TYPOS")),
        second: _answer(_match(second, "ça ma", "ça m'a", category="CAT_HOMONYMES_PARONYMES")),
    }
    (fault,) = find_faults(first, _from(answers))
    assert (fault.wrong, fault.fix, fault.severity) == ("ca ma", "ça m'a", Severity.SERIOUS)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Bonj,\n\nMerci.\n\nCordial,\nPaul", "Bonjour,\n\nMerci.\n\nCordialement,\nPaul"),
        ("bonjo Madame,\nmerci\n  Cordia", "bonjour Madame,\nmerci\n  Cordialement"),
        ("Bonjour,\nmerci\nCordialement", "Bonjour,\nmerci\nCordialement"),
        ("Merci\nCordi,\nPaul", "Merci\nCordialement,\nPaul"),
        ("Un ton cordial.\nCordial accueil à tous", "Un ton cordial.\nCordial accueil à tous"),
    ],
)
def test_an_unfinished_greeting_is_completed(text: str, expected: str) -> None:
    """Retour de Gaston : « Bonj » devenait « Bon », et « Cordial, » restait."""

    def ask(asked: str, _language: Language) -> object:
        if "Bonj," not in asked:
            return _answer()
        spelling = {"rule_id": "FR_SPELLING_RULE", "category": "TYPOS"}
        return _answer(_match(asked, "Bonj", "Bon", **spelling))

    assert corrected(text, find_faults(text, ask)) == expected


@pytest.mark.parametrize(
    ("text", "wrong", "fix", "rule_id"),
    [
        ("le trade est bon", "trade", "grade", "FR_SPELLING_RULE"),
        ("Hedge à revoir", "Hedge", "Hodge", "FR_SPELLING_RULE"),
        ("on merge la branche", "merge", "m'érige", "ON_VERBE"),
        ("le ratio sharpe", "sharpe", "s'harpe", "FR_SPELLING_RULE"),
        ("un smile de volatilité", "un smile", "une mile", "ACCORD"),
        # Hors de la liste : ni nom propre, ni coupure inventés.
        ("un mot hodgy", "hodgy", "Hodge", "FR_SPELLING_RULE"),
        ("un mot sharpa", "sharpa", "s'harpe", "FR_SPELLING_RULE"),
        ("on a mergé hier", "mergé", "émergé", "FR_SPELLING_RULE"),
    ],
)
def test_a_work_word_is_never_replaced(text: str, wrong: str, fix: str, rule_id: str) -> None:
    assert parse_answer(text, _answer(_match(text, wrong, fix, rule_id=rule_id))) == ()


def test_a_work_word_can_take_its_plural() -> None:
    text = "les trade d'hier"
    answer = _answer(_match(text, "les trade", "les trades"))
    assert _pairs(parse_answer(text, answer)) == [("les trade", "les trades")]


@pytest.mark.parametrize(
    ("text", "expected", "severity"),
    [
        ("Tu trouveras mon cv si join", "Tu trouveras mon cv ci-joint", Severity.SERIOUS),
        ("les fiches si jointes", "les fiches ci-jointes", Severity.SERIOUS),
        ("Ci joint mon rapport", "Ci-joint mon rapport", Severity.LIGHT),
        ("la lettre cijointe", "la lettre ci-jointe", Severity.LIGHT),
    ],
)
def test_ci_joint_is_recognised(text: str, expected: str, severity: Severity) -> None:
    """Retour de Gaston : l'IA proposait « si joint »."""
    (fault,) = find_faults(text, lambda _text, _language: _answer())
    assert corrected(text, (fault,)) == expected
    assert fault.severity is severity


@pytest.mark.parametrize("text", ["Ci-joint mon rapport", "CI-JOINT", "si Joinville", "ci-jointes"])
def test_a_right_ci_joint_is_left_alone(text: str) -> None:
    assert find_faults(text, lambda _text, _language: _answer()) == ()


def test_a_lost_apostrophe_is_put_back() -> None:
    """« quil » : le correcteur propose « kil » et « cil », jamais « qu'il »."""
    text = "Je pense quil vient, puisquon part. Quils viennent. La quille."

    def ask(asked: str, _language: Language) -> object:
        return _answer(*([_match(asked, "quil", "kil")] if "quil vient" in asked else []))

    found = find_faults(text, ask)
    assert corrected(text, found) == (
        "Je pense qu'il vient, puisqu'on part. Qu'ils viennent. La quille."
    )
    assert {fault.severity for fault in found} == {Severity.LIGHT}


def test_a_verb_with_another_first_letter_is_not_proposed() -> None:
    text = "je m'appe Paul"
    answer = _answer(_match(text, "appe", "nappe", "happe", rule_id="JE_VERBE"))
    assert parse_answer(text, answer) == ()
    text = "ils veule partir"
    answer = _answer(_match(text, "veule", "meulent", "feulent", rule_id="PRONSUJ_NONVERBE"))
    assert parse_answer(text, answer) == ()


def test_a_fault_hidden_by_another_is_found_at_once() -> None:
    """« contact » n'est une faute qu'une fois « vius » corrigé."""
    first, second = "oui, je vius contact, a demain", "oui, je vous contact, à demain"
    answers = {
        first: _answer(_match(first, "vius", "vous"), _match(first, "a ", "à ")),
        second: _answer(_match(second, "contact", "contacte")),
    }
    faults = find_faults(first, _from(answers))
    assert corrected(first, faults) == "oui, je vous contacte, à demain"
    longer, fixed = "si ya du monde, on contact Paul", "si il y a du monde, on contact Paul"
    answers = {
        longer: _answer(_match(longer, "ya", "il y a")),
        fixed: _answer(_match(fixed, "si il", "s'il"), _match(fixed, "contact", "contacte")),
    }
    faults = find_faults(longer, _from(answers))
    assert corrected(longer, faults) == "s'il y a du monde, on contacte Paul"


def test_a_forgotten_apostrophe_is_a_fault() -> None:
    text = "oui cest bien"
    layout = {"issue_type": "typographical", "category": "CAT_TYPOGRAPHIE"}
    match = _match(text, "cest", "c'est", **layout)
    faults = parse_answer(text, _answer(match))
    assert _pairs(faults) == [("cest", "c'est")]
    assert faults[0].severity is Severity.LIGHT
    assert parse_answer(text, _answer(_match(text, "oui", "Oui", **layout))) == ()


def test_a_forgotten_plural_is_preferred() -> None:
    text = "les client attendent"
    answer = _answer(_match(text, "les client", "le client", "les clients"))
    assert _pairs(parse_answer(text, answer)) == [("les client", "les clients")]


def test_text_in_another_language_is_left_alone() -> None:
    text = "Hello John, please find attached the report."
    match = _match(text, "John", "Jean")
    assert parse_answer(text, _answer(match, code="en", confidence=0.999)) == ()
    assert parse_answer(text, _answer(match, code="en", confidence=0.6)) != ()


def test_french_taken_for_breton_is_still_read() -> None:
    text = "Pouvez vous m'aider demain matin ?"
    match = _match(text, "Pouvez vous", "Pouvez-vous")
    faults = parse_answer(text, _answer(match, code="br-FR", confidence=1.0))
    assert _pairs(faults) == [("Pouvez vous", "Pouvez-vous")]


@pytest.mark.parametrize(
    "answer",
    [
        None,
        [],
        "texte",
        {"matches": "non"},
        {"matches": [None, 3, {}, {"offset": 0, "length": 2}]},
        _answer({**_match("un mot", "mot", "mots"), "offset": 4000}),
        _answer({**_match("un mot", "mot", "mots"), "offset": -1}),
        _answer(_match("un mot", "mot")),
        _answer(_match("un mot", "mot", "")),
        _answer(_match("un mot", "mot", "mo\nt")),
    ],
)
def test_malformed_answers_give_no_fault(answer: object) -> None:
    assert parse_answer("un mot", answer) == ()


def test_the_second_reading_completes_the_first() -> None:
    first, second = "Dites moi si ya des trucs", "Dites-moi si il y a des trucs"
    answers = {
        first: _answer(
            _match(first, "Dites moi", "Dites-moi"),
            _match(first, "ya", "il y a", rule_id="YA"),
        ),
        second: _answer(_match(second, "si il", "s'il")),
    }
    faults = find_faults(first, _from(answers))
    assert _pairs(faults) == [("Dites moi", "Dites-moi"), ("si ya", "s'il y a")]
    assert corrected(first, faults) == "Dites-moi s'il y a des trucs"


def test_the_ai_wins_only_where_it_corrects_differently() -> None:
    text = "les autre vienne mangé, si sa vous va"
    vient = Fault(10, "vienne", "vient", "Indicatif.", "R:vienne")
    manger = Fault(17, "mangé", "manger", "Infinitif.", "R:mangé")
    ca = Fault(27, "sa", "ça", "Pronom.", "R:sa")
    viennent = Fault(10, "vienne", "viennent", "Pluriel.", "IA:vienne")
    vienne_manger = Fault(17, "mangé", "manger", "Faux.", "IA:mangé")
    autres = Fault(4, "autre", "autres", "Pluriel.", "IA:autre")
    cela = Fault(24, "si sa", "si cela", "", "IA:si sa")
    joined = with_ai_faults(
        text, (vient, manger, ca), (viennent, vienne_manger, autres, cela), ignored={"R:sa"}
    )
    assert joined == (autres, viennent, manger, ca)


def test_the_ai_does_not_break_a_wider_correction() -> None:
    text = "dites-moi si ya un souci"
    local = Fault(10, "si ya", "s'il y a", "Règle.", "YA:ya")
    assert with_ai_faults(text, (local,), (Fault(13, "ya", "y a", "", "IA:ya"),), ()) == (local,)


def test_an_explanation_without_its_word_stays_readable() -> None:
    text = "on peut mangé ici"
    match = _match(text, "mangé", "manger", message="Le verbe «  » devrait être à l’infinitif.")
    (fault,) = parse_answer(text, _answer(match))
    assert fault.rule == "Le verbe devrait être à l’infinitif."


def test_no_second_reading_without_fault() -> None:
    asked: list[str] = []

    def ask(text: str, _language: Language) -> object:
        asked.append(text)
        return _answer()

    assert find_faults("Tout va bien", ask) == ()
    assert asked == ["Tout va bien"]


@pytest.mark.parametrize(
    "quote",
    [
        "Le mar. 3 mars 2026 à 10:00, Paul <p@x.fr> a écrit :\nJe vous envoi",
        "On Tue, Mar 3, 2026 at 10:00 AM Paul <p@x.fr> wrote:\nhello",
        "-----Message d'origine-----\nDe : Paul",
        "________________________________\nDe : Paul",
        "\nDe : Paul Martin\nEnvoyé : mardi 3 mars 2026\nJe vous envoi",
        "\n> je vous envoi",
    ],
)
def test_the_quoted_mail_is_not_ours(quote: str) -> None:
    assert own_text(f"Bonjour, merci.\n{quote}").strip() == "Bonjour, merci."


@pytest.mark.parametrize(
    "header",
    [
        # Gmail
        "Le mar. 3 mars 2026 à 10:02, Paul <p@x.fr> a écrit\xa0:",
        "Le mar. 3 mars 2026, à 10\xa0h\xa002, Paul <p@x.fr> a écrit\xa0:",
        "On Tue, 3 Mar 2026 at 10:02, Paul <p@x.fr> wrote:",
        "El lun, 21 dic 2026 a las 10:02, Paul (<p@x.fr>) escribió:",
        "Am Di., 3. März 2026 um 10:02 Uhr schrieb Paul <p@x.fr>:",
        "Il giorno mar 3 mar 2026 alle ore 10:02 Paul <p@x.fr> ha scritto:",
        # Apple Mail
        "Le 21 déc. 2026 à 10:02, Paul <p@x.fr> a écrit :",
        "On 21 Dec 2026, at 10:02, Paul wrote:",
        "On Dec 21, 2026, at 10:02\u202fAM, Paul <p@x.fr> wrote:",
        "El 21 dic 2026, a las 10:02, Paul <p@x.fr> escribió:",
        # Thunderbird
        "Le 21/12/2026 à 10:02, Paul a écrit :",
        "On 12/21/26 10:02 AM, Paul wrote:",
        "On 2026-12-21 10:02, Paul wrote:",
        "El 21/12/2026 a las 10:02, Paul escribió:",
        "Am 21.12.2026 um 10:02 schrieb Paul:",
        "Il 21/12/2026 10:02, Paul ha scritto:",
        # Yahoo et Proton
        "Le mardi 3 mars 2026 à 10:02:15 UTC+1, Paul <p@x.fr> a écrit :",
        "On Tuesday, March 3rd, 2026 at 10:02 AM, Paul <p@x.fr> wrote:",
    ],
)
def test_the_header_of_a_reply_is_recognised(header: str) -> None:
    """Même collé au reste : Firefox oublie parfois des retours à la ligne."""
    for before, after in (("Merci, Léa\n\n", "\n\nJe vous envoi"), ("Merci, Léa", "Je vous envoi")):
        assert own_text(f"{before}{header}{after}") == before


@pytest.mark.parametrize(
    "header",
    [
        "On Tue, Mar 3, 2026 at 10:02 AM Paul Martin Jr.\n<paul.martin@example.com> wrote:",
        "Le mar. 3 mars 2026 à 10:02, Paul Martin <paul.martin@example.com> a\nécrit :",
        "El mar, 3 mar 2026 a las 10:02, Paul Martin (<paul.martin@example.com>)\nescribió:",
        "Am Di., 3. März 2026 um 10:02 Uhr schrieb Paul Martin <\npaul.martin@example.com>:",
        "Le 3 mars 2026, Paul Martin\n<paul.martin@example.com> a écrit :",
    ],
)
def test_a_header_cut_in_two_lines_is_recognised(header: str) -> None:
    assert own_text(f"Merci.\n\n{header}\n\nJe vous envoi") == "Merci.\n\n"


@pytest.mark.parametrize(
    "header",
    [
        "De: Paul\nEnviado el: martes, 3 de marzo de 2026 10:02\nPara: Léa",
        "De: Paul\nFecha: martes, 3 de marzo de 2026, 10:02\nPara: Léa",
        "Von: Paul\nGesendet: Dienstag, 3. März 2026 10:02\nAn: Léa",
        "Da: Paul\nInviato: martedì 3 marzo 2026 10:02\nA: Léa",
        "From: Paul <p@x.fr>\nSent: Tuesday, March 3, 2026 10:02 AM\nTo: Léa",
        "-------- Original message --------\nFrom: Paul",
        "-----Mensaje original-----\nDe: Paul",
        "-----Ursprüngliche Nachricht-----\nVon: Paul",
        "-----Messaggio originale-----\nDa: Paul",
        "---------- Mensaje reenviado ---------\nDe: Paul",
    ],
)
def test_the_block_above_an_outlook_mail_is_recognised(header: str) -> None:
    assert own_text(f"Merci.\n{header}\nJe vous envoi").strip() == "Merci."


@pytest.mark.parametrize(
    "text",
    [
        "Le mardi je travaille.\nIl a écrit : bonjour.\nDe : rien",
        "On Monday I wrote: we are late.",
        "On Monday I wrote:\nwe are late.",
        "On Monday at 10:02 I wrote:\nwe are late.",
        "On 3 March 2026 at 10:02 I wrote:\nwe are late.",
        "On 12 March 2024, the bank wrote: rates will fall.",
        "On page 3 of the 2026 report, the bank wrote:\nrates will fall.",
        "On 3 occasions the bank wrote:\nrates will fall.",
        "Le 12 mars 2024, la banque a écrit : les taux baissent.",
        "Le rapport du 3 mars 2026 que Paul a écrit :\nil est long.",
        "Le 3 mars à 10:02 je serai là.\nPaul a écrit : il vient aussi.",
        "El lunes escribió: llego tarde.",
        "Am 3. März 2026 um 10:02 schrieb ich: wir sind spät.",
        "Am 3. März 2026 um 10:02 schrieb  er: wir sind spät.",
        "On 3 May 2024 at 10:00 you wrote: the rate is 3. I thinks not.",
        "On 3 May 2024 at 10:00 they wrote:\nthe rate is 3.",
        "Le 3 mai 2024 à 10:00 il a écrit : le taux est de 3.",
        "Il vient 2 fois, à 10h30 et 14h00. Paul a écrit : ok pour moi.",
        "Hi,\n-- original message to send tomorrow\nI thinks we is ready.",
    ],
)
def test_ordinary_text_is_kept_whole(text: str) -> None:
    assert own_text(text) == text


@pytest.mark.parametrize(
    "text",
    ["-" * 100_000, "\nDe : a" + " " * 100_000, "Le 3 mars à 10:02 " * 6_000],
    ids=["tirets", "espaces", "dates"],
)
def test_a_strange_text_never_blocks_the_reading(text: str) -> None:
    """Le mail cité vient de n'importe qui. Mal écrite, la recherche y passerait des minutes."""
    assert own_text(text) == text


@pytest.mark.parametrize("blank", [" ", "\n"], ids=["espaces", "lignes vides"])
@pytest.mark.parametrize(
    "header",
    [
        "Am 3. März um 10:02 schrieb ",
        "Le 3 mars à 10:02 Paul a écrit",
        "On May 3 at 10:02 Paul wrote",
        "El 3 mar a las 10:02 Paul escribió",
        "Il 3 mar alle 10:02 Paul ha scritto",
    ],
)
def test_an_unfinished_header_never_blocks_the_reading(header: str, blank: str) -> None:
    """Un en-tête sans deux points, puis des pages vides : Iris y passait dix secondes."""
    text = f"{header}{blank * 100_000}Danke"
    assert own_text(text) == text


def test_our_last_sentence_is_not_taken_for_the_header() -> None:
    ours = "On 3 March 2026 at 10:02 works for me.\n"
    assert own_text(f"{ours}On Tue, Mar 3, 2026 at 9:15 AM Paul wrote:\nhello") == ours


def test_a_fault_never_shows_its_text_in_logs() -> None:
    assert "secret" not in repr(Fault(0, "secret", "secrets", "secret", "R:secret"))


# ─── Anglais ──────────────────────────────────────────────────────────────────

_ENGLISH_SPELLING = {"rule_id": "MORFOLOGIK_RULE_EN_US", "category": "TYPOS"}


def _in_english(text: str, *matches: dict[str, Any]) -> tuple[Fault, ...]:
    return parse_answer(text, _answer(*matches, code="en-US", confidence=1.0), Language.ENGLISH)


def test_an_english_mail_is_never_read_as_french() -> None:
    """Retour de Lucas : « Dear Sir » devenait « Der Sir »."""
    asked: list[Language] = []

    def ask(text: str, language: Language) -> object:
        asked.append(language)
        if language is Language.FRENCH:
            return _answer(_match(text, "Dear", "Der", rule_id="FR_SPELLING_RULE"))
        if "writting" not in text:
            return _answer(code="en-US", confidence=1.0)
        match = _match(text, "writting", "writing", **_ENGLISH_SPELLING)
        return _answer(match, code="en-US", confidence=1.0)

    assert _pairs(find_faults("Dear Sir, I am writting", ask)) == [("writting", "writing")]
    assert set(asked) == {Language.ENGLISH}


@pytest.mark.parametrize(
    ("code", "confidence", "expected"),
    [
        ("en-US", 1.0, Language.ENGLISH),
        ("en-US", 0.7, Language.FRENCH),
        ("it", 1.0, Language.FRENCH),
    ],
)
def test_the_corrector_decides_when_the_words_say_nothing(
    code: str, confidence: float, expected: Language
) -> None:
    asked: list[Language] = []

    def ask(_text: str, language: Language) -> object:
        asked.append(language)
        return _answer(code=code, confidence=confidence)

    find_faults("Hello Mr Smith", ask)
    assert asked == [Language.FRENCH, expected]


def test_the_rules_of_iris_are_only_for_french() -> None:
    """« join » devient « ci-joint » en français, pas dans « Let me know si join »."""
    text = "You will find the file si join"
    assert find_faults(text, lambda _text, _language: _answer(code="en-US")) == ()


def test_english_spelling_is_explained_in_english() -> None:
    text = "I have recieved it"
    (fault,) = _in_english(text, _match(text, "recieved", "received", **_ENGLISH_SPELLING))
    assert (fault.fix, fault.severity) == ("received", Severity.MEDIUM)
    assert fault.rule == "This word is not in the dictionary."


def test_the_first_english_proposal_is_the_right_one() -> None:
    """« Alot » devenait « Lot », avec le tri prévu pour le français."""
    text = "Alot of people"
    match = _match(text, "Alot", "A lot", "Lot", "Plot", **_ENGLISH_SPELLING)
    assert _pairs(_in_english(text, match)) == [("Alot", "A lot")]


@pytest.mark.parametrize(
    ("text", "wrong", "fix", "rule"),
    [
        (
            "I like this colour",
            "colour",
            "color",
            {
                **_ENGLISH_SPELLING,
                "message": "Possible spelling mistake. ‘colour’ is British English.",
            },
        ),
        ("I came and I left", " and", ", and", {"category": "PUNCTUATION"}),
        ("we r late", "we r", "we are", {"rule_id": "YOU_R"}),
        ("the backtest works", "backtest", "backrest", _ENGLISH_SPELLING),
        ("I met Kowalczik there", "Kowalczik", "Kowalczyk", _ENGLISH_SPELLING),
    ],
)
def test_what_is_right_in_english_is_left_alone(
    text: str, wrong: str, fix: str, rule: dict[str, str]
) -> None:
    assert _in_english(text, _match(text, wrong, fix, **rule)) == ()


def test_a_work_word_can_be_conjugated_in_english() -> None:
    text = "he fund the project"
    assert _pairs(_in_english(text, _match(text, "fund", "funds"))) == [("fund", "funds")]
    text = "it was fund by them"
    assert _pairs(_in_english(text, _match(text, "fund", "funded"))) == [("fund", "funded")]


def test_an_english_greeting_stays_in_a_french_mail() -> None:
    text = "Dear Paul, voici le dossier"
    assert (
        parse_answer(text, _answer(_match(text, "Dear", "Der", rule_id="FR_SPELLING_RULE"))) == ()
    )
