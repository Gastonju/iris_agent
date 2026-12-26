"""Lance le Tutor seul, pour l'essayer sur ses propres pages de cours.

Usage :
    python scripts/dev_tutor.py
    python scripts/dev_tutor.py --demo

Sans option : mêmes réglages, même carnet et même accord pour l'IA que dans Iris.
`--demo` ouvre une page d'exemple et rejoue la vidéo « Iris simulation » sans appeler
l'IA ni toucher au vrai carnet : l'indice est proposé après 10 secondes, 110 est une
erreur et 101,89 la bonne réponse. Les fiches, le plan, les leçons, le podcast et les quiz y sont
écrits d'avance, quel que soit le cours ajouté. Ctrl+C dans le terminal pour arrêter.
"""

from __future__ import annotations

import argparse
import logging
import re
import signal
import sys
import tempfile
import time
import webbrowser
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.tutor import companion  # noqa: E402
from modules.tutor.notebook import Notebook  # noqa: E402
from modules.tutor.teacher import Teacher  # noqa: E402
from modules.tutor.teacher_rules import CARD_KINDS  # noqa: E402
from modules.tutor.tutor import Tutor  # noqa: E402
from shared.app_settings import SettingsStore  # noqa: E402
from shared.appearance import restore_appearance  # noqa: E402
from shared.ask_ai import Effort  # noqa: E402
from shared.iris_memory.adapters.sqlite_consent_repository import (  # noqa: E402
    SqliteConsentRepository,
)
from shared.iris_memory.entities.consent import ConsentFeature  # noqa: E402
from shared.iris_memory.use_cases.manage_consent import ConsentManager  # noqa: E402
from shared.page_corner.page_corner import PageCorner

logger = logging.getLogger(__name__)

DEMO_PAGE = Path(__file__).with_name("dev_tutor_page.html")
_DEMO_STUCK_AFTER_S = 10
_DEMO_THINKING_S = 1.2
_CTRL_C_CHECK_MS = 300
_CONSENT_HELP = (
    "Accord pour l'IA : écran Consentements d'Iris, ou "
    "`python scripts/grant_consent.py cloud_tutoring --grant`."
)


def demo_ask(
    rules: str, text: str, schema: dict[str, Any], *, max_tokens: int, effort: Effort = "medium"
) -> dict[str, Any]:
    """Réponses de la vidéo, sans Internet."""
    del rules, max_tokens, effort
    time.sleep(_DEMO_THINKING_S)
    wanted = schema["properties"]
    # Iris refuse ce qui ne vient pas du cours : comme l'IA, la démo en recopie une phrase.
    course = text.partition("<<<\n")[2].partition("\n>>>")[0]
    proof = {"exact_quote": max(course.splitlines(), key=len, default="")}
    # En premier : les fiches ont aussi une sorte « formula ».
    if "main_idea" in wanted:
        return {"subject": "Obligations"} | {
            kind: _DEMO_CARDS.get(kind, _NO_CARD) | proof for kind in CARD_KINDS
        }
    if "themes" in wanted:
        return {
            "themes": [
                {"title": title, "goal": goal, "ideas": [idea | proof for idea in ideas]}
                for title, goal, ideas in _DEMO_THEMES
            ]
        }
    if "explanations" in wanted:
        return _demo_lesson(text)
    if "scenes" in wanted:
        return _demo_podcast(text)
    if "checked" in wanted:
        return _demo_check(text)
    if "questions" in wanted and "feedback" not in wanted:
        return _demo_quiz(text)
    if "formula" in wanted:
        return {
            "hint": "Un prix, c'est la valeur aujourd'hui de tout ce que tu vas recevoir. "
            "Commence par placer les flux dans le temps.",
            "points": _points("Prix ?", "", ""),
            "formula": "5/1.04 + 105/1.04**2",
            "subject": "Obligations",
            "notion": "Actualiser les flux",
        }
    if "is_right" in wanted and "text" in wanted:
        return _demo_review(is_right="confirme que cette réponse est juste" in text)
    if "steps" in wanted:
        return _DEMO_EXPLANATION
    if "hint" in wanted:
        return {
            "hint": "Combien vaut aujourd'hui un euro reçu dans un an, si le taux est de 4 % ?",
            "points": _points("Prix ?", "÷ ?", "÷ ?"),
        }
    return {
        "is_right": True,
        "feedback": "Oui, c'est l'idée." if "Réponse :" in text else "",
        "questions": ["Que devient le prix d'une obligation quand les taux montent ?"],
        "notion": "Lien entre prix et taux",
    }


def _demo_lesson(text: str) -> dict[str, Any]:
    return {
        "confusion": "Croire que tous les euros se valent, quel que soit leur jour.",
        "summary": "Une obligation est un prêt : tu avances une somme, on te verse un loyer, puis "
        "on te la rend. Son prix dit ce que vaut aujourd'hui tout ce que tu vas recevoir.",
        "explanations": [
            {"idea": number, "terms": "", "text": told, "memory": memory}
            for number, title in _asked_ideas(text)
            for told, memory in [_DEMO_LESSONS[title]]
        ],
        "example": "Léa prête 100 € à son amie, qui lui donne 5 € chaque année. Si elle veut "
        "revendre ce prêt, l'acheteur comptera ce qu'il va toucher, et quand.",
    }


def _demo_podcast(text: str) -> dict[str, Any]:
    asked = _asked_ideas(text)
    return {
        "hook": "Pourquoi quelqu'un te paierait-il chaque année pour garder ton argent ?",
        "scenes": [
            {
                "idea": number,
                "why": "",
                "ask": f"{title}, ça veut dire quoi ?",
                "picture": "Imagine que tu loues ton vélo à un voisin. Il te donne un peu d'argent "
                "chaque mois, et le vélo reste à toi.",
                "guess": "Donc à la fin, il garde le vélo, puisqu'il a payé !",
                "fix": "S'il le gardait, tu ne le louerais pas, tu le vendrais. Il paie seulement "
                "pour s'en servir.",
                "link": "D'accord, le loyer paie l'usage, et l'objet revient à la fin.",
                "course": _DEMO_LESSONS[title][0],
            }
            for number, title in asked
        ],
        "closing": "Tout se tient : on prête, on est payé pour attendre, puis on est remboursé.",
        "recall": [
            {"idea": number, "question": _DEMO_QUIZ[title][0], "answer": _DEMO_QUIZ[title][2]}
            for number, title in asked
        ],
    }


def _demo_quiz(text: str) -> dict[str, Any]:
    questions = []
    for number, title in _asked_ideas(text):
        question, reason, answer, *wrong = _DEMO_QUIZ[title]
        questions.append(
            {
                "idea": number,
                "is_hard": False,
                "question": question,
                "answer": answer,
                "reason": reason,
                "wrong": [{"text": one, "confusion": confusion} for one, confusion in wrong],
            }
        )
    return {"questions": questions}


def _demo_check(text: str) -> dict[str, Any]:
    """La démo connaît ses bonnes réponses : elle les retrouve à leur nouvelle place."""
    right = {answer for _, _, answer, *_ in _DEMO_QUIZ.values()}
    checked: list[dict[str, Any]] = []
    for line in text.splitlines():
        if asked := re.match(r"(\d+)\. .*\?$", line):
            checked.append({"question": int(asked[1]), "acceptable": []})
        elif line[1:3] == ") " and line[3:] in right:
            checked[-1]["acceptable"].append(line[0])
    return {"checked": checked}


def _asked_ideas(text: str) -> list[tuple[int, str]]:
    """Numéro et nom des idées que le Tutor envoie."""
    found = re.findall(r"^(\d+)\. (.+?) : ", text, re.MULTILINE)
    return [(int(number), title) for number, title in found if title in _DEMO_QUIZ]


def _demo_card(question: str, answer: str, notion: str) -> dict[str, Any]:
    return {
        "question": question,
        "answer": answer,
        "course_terms": [],
        "notion": notion,
        "page": 1,
    }


_NO_CARD = _demo_card("", "", "")
_DEMO_CARDS = {
    "why": _demo_card(
        "Pourquoi une obligation cote-t-elle au-dessus de 100 € ?",
        "Son coupon dépasse le taux du marché. Les acheteurs paient donc plus de 100 € pour le "
        "toucher.",
        "Actualiser les flux",
    ),
    "what_if": _demo_card(
        "Que devient le prix d'une obligation quand les taux montent ?",
        "Il baisse : les nouvelles obligations rapportent plus.",
        "Lien entre prix et taux",
    ),
    "main_idea": _demo_card(
        "Que touche-t-on chaque année avec un coupon de 5 % sur 100 € ?",
        "5 €, jusqu'à l'échéance.",
        "Coupons",
    ),
}


def _demo_idea(
    kind: str, title: str, text: str, question: str = "", formula: str = ""
) -> dict[str, Any]:
    return {
        "kind": kind,
        "title": title,
        "text": text,
        "formula": formula,
        "question": question,
        "page": 1,
        "importance": "essential",
    }


_DEMO_THEMES = (
    (
        "Ce qu'est une obligation",
        "Expliquer ce que reçoit celui qui achète une obligation, et quand.",
        (
            _demo_idea(
                "definition",
                "Coupon",
                "Les intérêts versés chaque année à celui qui détient l'obligation.",
                "Que touche-t-on chaque année quand on détient une obligation ?",
            ),
            _demo_idea(
                "definition",
                "Nominal",
                "La somme prêtée au départ, rendue à l'échéance.",
                "Quelle somme est rendue à l'échéance ?",
            ),
        ),
    ),
    (
        "Calculer son prix",
        "Calculer le prix d'une obligation à partir de ses flux et du taux du marché.",
        (
            _demo_idea(
                "formula",
                "Prix d'une obligation",
                "On ramène chaque flux à sa valeur d'aujourd'hui, puis on additionne.",
                "Comment passe-t-on des flux futurs au prix d'aujourd'hui ?",
                "P = C/(1+r) + (C+N)/(1+r)^2 ; C : coupon ; N : nominal ; r : taux du marché",
            ),
            _demo_idea(
                "result",
                "Le prix baisse quand les taux montent",
                "Les nouvelles obligations rapportent plus : les anciennes ne se vendent que "
                "moins cher.",
                "Pourquoi le prix d'une obligation baisse-t-il quand les taux montent ?",
            ),
            _demo_idea(
                "pitfall",
                "Additionner les flux sans les actualiser",
                "5 € reçus dans un an valent moins que 5 € aujourd'hui.",
                "Pourquoi ne peut-on pas additionner directement les flux de deux années ?",
            ),
        ),
    ),
)
# Par idée : ce qu'Iris en explique, et une astuce pour la retenir.
_DEMO_LESSONS = {
    "Coupon": (
        "Celui qui emprunte se sert de ton argent. Il te paie pour ça, un peu chaque année, comme "
        "un locataire paie son loyer.",
        "un coupon, c'est le loyer de ton argent.",
    ),
    "Nominal": (
        "Le loyer ne rembourse rien. À la fin, l'emprunteur te rend donc la somme de départ, en "
        "une fois.",
        "le nominal est le nom écrit sur le prêt : on le retrouve à la fin.",
    ),
    "Prix d'une obligation": (
        "L'acheteur ne paie que ce qu'il va recevoir. Comme il doit attendre, chaque somme compte "
        "un peu moins que si elle tombait aujourd'hui.",
        "",
    ),
    "Le prix baisse quand les taux montent": (
        "Si les nouveaux prêts rapportent plus, personne ne veut du tien au même prix. Tu dois "
        "le vendre moins cher pour trouver preneur.",
        "une balançoire : quand les taux montent, les prix descendent.",
    ),
    "Additionner les flux sans les actualiser": (
        "Cinq euros aujourd'hui peuvent déjà être placés. Cinq euros dans un an, non : ce ne sont "
        "pas les mêmes, et on ne les additionne pas tels quels.",
        "",
    ),
}
# Par idée : la question, pourquoi, la bonne réponse, puis les mauvaises et ce qu'elles confondent.
_DEMO_QUIZ: dict[str, tuple[Any, ...]] = {
    "Coupon": (
        "Tu détiens une obligation. Que reçois-tu chaque année ?",
        "Le coupon paie le droit de se servir de ton argent pendant un an.",
        "Les intérêts promis au départ",
        ("Une part de la somme prêtée", "Tu confonds les intérêts et le remboursement."),
        ("Une part des bénéfices", "Tu confonds l'obligation et l'action."),
        ("Rien avant l'échéance", "Tu oublies les intérêts versés chaque année."),
    ),
    "Nominal": (
        "Que rend l'emprunteur à l'échéance ?",
        "Les intérêts paient l'attente, ils ne remboursent rien.",
        "La somme prêtée au départ",
        ("Le prix du marché ce jour-là", "Tu confonds le nominal et le prix."),
        ("La somme des intérêts", "Tu confonds le nominal et les coupons."),
        ("Rien, tout est déjà payé", "Tu crois que les coupons remboursent le prêt."),
    ),
    "Prix d'une obligation": (
        "Comment passe-t-on des flux futurs au prix d'aujourd'hui ?",
        "Un euro reçu plus tard vaut moins : on le ramène à aujourd'hui avant d'additionner.",
        "On actualise chaque flux, puis on additionne",
        ("On additionne tous les flux tels quels", "Tu oublies que l'attente a un prix."),
        ("On garde seulement le dernier flux", "Tu oublies les coupons."),
        ("On multiplie le nominal par le taux", "Tu calcules un coupon, pas un prix."),
    ),
    "Le prix baisse quand les taux montent": (
        "Les taux montent. Que devient le prix de ton ancienne obligation ?",
        "Les nouvelles rapportent plus : la tienne ne se vend que moins chère.",
        "Il baisse, car les nouvelles rapportent plus",
        ("Il monte, car les taux montent", "Tu crois que le prix suit les taux."),
        ("Il ne bouge pas, le coupon est fixe", "Tu confonds le coupon et le prix."),
        ("Il devient égal au nominal", "Tu confonds le prix et la somme rendue."),
    ),
    "Additionner les flux sans les actualiser": (
        "Pourquoi ne peut-on pas additionner directement 5 € reçus dans un an et 105 € dans deux ?",
        "Il faut d'abord dire ce que chacun vaut aujourd'hui.",
        "Ils n'ont pas la même valeur aujourd'hui",
        ("Ils ne viennent pas du même coupon", "Tu regardes d'où vient l'argent, pas quand."),
        ("Le second contient le nominal", "Tu confonds la nature du flux et sa date."),
        ("Leur total dépasse le nominal", "Tu compares au nominal, pas dans le temps."),
    ),
}
_DEMO_EXPLANATION = {
    "confusion": "Croire que 5 € reçus dans un an valent 5 € aujourd'hui.",
    "summary": "Le prix d'une obligation, c'est ce que vaut aujourd'hui l'argent qu'elle te "
    "donnera plus tard.",
    "steps": [
        {
            "title": "L'argent de demain vaut moins",
            "everyday": "Si on te propose 100 € maintenant ou dans deux ans, tu les prends "
            "maintenant : tu peux déjà les placer.",
            "in_course": "On divise chaque flux par 1 + le taux, une fois par année d'attente.",
            "page": 1,
        },
        {
            "title": "On additionne à la fin",
            "everyday": "Une fois tout ramené à aujourd'hui, les sommes se comparent et "
            "s'ajoutent.",
            "in_course": "Le prix est la somme des flux actualisés.",
            "page": 1,
        },
    ],
    "example": "C'est comme revendre une place de concert : l'acheteur paie moins cher s'il doit "
    "attendre longtemps avant d'en profiter.",
    "is_in_course": True,
}


def _demo_review(*, is_right: bool) -> dict[str, Any]:
    if not is_right:
        return {
            "is_right": False,
            "text": "Tu as additionné 5 et 105.",
            "question": "Un euro reçu plus tard vaut-il autant qu'aujourd'hui ? Par combien "
            "diviser chaque flux ?",
            "points": _points("Prix ?", "÷ ?", "÷ ?"),
            "weak_point": "Tu as additionné les flux sans les actualiser.",
            "card_question": "",
            "card_answer": "",
        }
    return {
        "is_right": True,
        "text": "Le prix dépasse 100 € parce que le coupon (5 %) est plus haut que le taux du "
        "marché (4 %).",
        "question": "",
        "points": _points("101,89 €", "÷ 1,04 = 4,81", "÷ 1,04² = 97,08"),
        "weak_point": "",
        "card_question": _DEMO_CARDS["why"]["question"],
        "card_answer": _DEMO_CARDS["why"]["answer"],
    }


def _points(price: str, first_note: str, second_note: str) -> list[dict[str, Any]]:
    return [
        {"value": price, "label": "Aujourd'hui", "note": "", "is_sought": True},
        {"value": "+ 5 €", "label": "Année 1", "note": first_note, "is_sought": False},
        {"value": "+ 105 €", "label": "Année 2", "note": second_note, "is_sought": False},
    ]


def build_demo_tutor(folder: Path) -> Tutor:
    """Tutor qui rejoue la vidéo, avec un carnet et des accords neufs dans `folder`."""
    companion.STUCK_AFTER_S = _DEMO_STUCK_AFTER_S
    consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
    # Rien ne part sur Internet : les réponses de l'IA sont écrites plus haut.
    consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=True)
    return Tutor(
        SettingsStore(folder / "settings.json"),
        consents,
        PageCorner(),
        create_teacher=lambda language: Teacher(language, demo_ask),
        notebook=Notebook(folder / "tutor.db"),
    )


def main() -> None:
    """Démarre le Tutor."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Rejoue la vidéo sans appeler l'IA.")
    is_demo = parser.parse_args().demo
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    settings = SettingsStore()
    restore_appearance(settings)
    if is_demo:
        tutor = build_demo_tutor(Path(tempfile.mkdtemp(prefix="iris_tutor_demo_")))
        webbrowser.open(DEMO_PAGE.as_uri())
    else:
        tutor = Tutor(settings, ConsentManager(SqliteConsentRepository()), PageCorner(app))
        tutor.settings_requested.connect(lambda: logger.info(_CONSENT_HELP))
    app.aboutToQuit.connect(tutor.stop)
    tutor.start()
    # Qt ne rend la main à Python, donc à Ctrl+C, que si un minuteur tourne.
    signal.signal(signal.SIGINT, lambda *_args: app.quit())
    ctrl_c_timer = QTimer()
    ctrl_c_timer.timeout.connect(lambda: None)
    ctrl_c_timer.start(_CTRL_C_CHECK_MS)
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Bavard, et sans intérêt pour l'essai.
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    main()
