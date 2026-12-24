"""Lance la barre de sélection seule, pour l'essayer dans de vraies applications.

Usage :
    python scripts/dev_text_selection.py

Sélectionner du texte dans une autre fenêtre : la barre apparaît, un clic
affiche le texte lu dans une fenêtre de contrôle. Rien n'est envoyé à une IA ni
écrit sur le disque. Fermer la fenêtre de contrôle arrête le script.
"""

from __future__ import annotations

import logging
import sys
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

from modules.focus_guard.window_watcher import get_active_window  # noqa: E402
from shared.text_selection.assistant import SelectionAssistant  # noqa: E402
from shared.text_selection.selection import Selection, SelectionAction  # noqa: E402


def _show(view: QPlainTextEdit, action: str, selection: Selection) -> None:
    view.setPlainText(f"[{action}] {len(selection.text)} caractères\n\n{selection.text}")


def main() -> None:
    """Affiche la fenêtre de contrôle et surveille les sélections."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    view = QPlainTextEdit()
    view.setWindowTitle("Iris, texte lu")
    view.setReadOnly(True)
    view.setPlainText("Sélectionne du texte dans une autre application, puis clique sur la barre.")
    view.resize(460, 260)
    view.show()
    assistant = SelectionAssistant(get_active_window)
    for label in ("Résumer", "Expliquer"):
        assistant.add_action(SelectionAction(label, partial(_show, view, label)))
    app.aboutToQuit.connect(assistant.stop)
    assistant.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
