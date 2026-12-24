"""Lance le Tutor seul, pour l'essayer sur ses propres pages de cours.

Usage :
    python scripts/dev_tutor.py
    python scripts/dev_tutor.py --demo

Sans option : mêmes réglages, même carnet et même accord pour l'IA que dans Iris.
`--demo` ouvre une page d'exemple et rejoue la vidéo « Iris simulation » sans appeler
l'IA ni toucher au vrai carnet : l'indice est proposé après 10 secondes, 110 est une
erreur et 101,89 la bonne réponse. Les fiches et l'explication y sont écrites d'avance,
quel que soit le cours ajouté. Ctrl+C dans le terminal pour arrêter.
"""

from __future__ import annotations

import argparse
import logging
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


def demo_ask(rules: str, text: str, schema: dict[str, Any], *, max_tokens: int) -> dict[str, Any]:
    """Réponses de la vidéo, sans Internet."""
    del rules, max_tokens
    time.sleep(_DEMO_THINKING_S)
    wanted = schema["properties"]
    # En premier : les fiches ont aussi une sorte « formula ».
    if "main_idea" in wanted:
        return {"subject": "Obligations"} | {
            kind: _DEMO_CARDS.get(kind, _NO_CARD) for kind in CARD_KINDS
        }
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
        "question": "Que devient le prix d'une obligation quand les taux montent ?",
        "notion": "Lien entre prix et taux",
    }


def _demo_card(question: str, answer: str, notion: str) -> dict[str, Any]:
    return {
        "question": question,
        "proof": "",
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
