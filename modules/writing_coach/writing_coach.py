"""Writing Coach : relit ce que l'utilisateur écrit et souligne ses fautes.

Tout se passe sur l'ordinateur. Un fil à part suit le champ actif, l'interface
Qt ne fait qu'afficher ce qu'il lui envoie.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from modules.writing_coach.badge import Badge
from modules.writing_coach.faults import Fault, find_faults
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.text_field import TextFieldReader, create_text_field_reader
from modules.writing_coach.underlines import Underlines
from modules.writing_coach.views import FaultsView, GoodView
from modules.writing_coach.watcher import DraftWatcher, Review
from shared.screen_area import screen_of, to_logical
from shared.side_panel.side_panel import SidePanel

logger = logging.getLogger(__name__)

_TITLE = "Writing Coach"
_PLAN_LABEL = "Free"
_FOOTER = "Relu sur ton ordinateur. Rien n'est envoyé sur Internet."
_TICK_S = 0.15
_STOP_TIMEOUT_S = 5

CreateReader = Callable[[], TextFieldReader | None]


class WritingCoach(QObject):
    """Relie le suivi du champ, les vagues, la pastille et le panneau."""

    _reviewed = Signal(object)
    _applied = Signal(bool)

    def __init__(
        self,
        create_reader: CreateReader = create_text_field_reader,
        language_tool: LanguageTool | None = None,
    ) -> None:
        """Prépare le module, arrêté jusqu'à `start`.

        Args:
            create_reader: Construit l'accès aux champs, dans le fil qui s'en servira.
            language_tool: Correcteur (celui installé avec Iris par défaut).
        """
        super().__init__()
        self._create_reader = create_reader
        self._tool = language_tool if language_tool is not None else LanguageTool()
        self._commands: queue.SimpleQueue[Callable[[DraftWatcher], None]] = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="writing-coach", daemon=True)
        self._review: Review | None = None
        self._in_panel: Review | None = None
        self._apply_failed = False
        self._just_applied = False
        self.underlines = Underlines()
        self.badge = Badge()
        self.panel = SidePanel(_TITLE, _PLAN_LABEL)
        self.panel.set_footer(_FOOTER)
        self.badge.clicked.connect(self._toggle_panel)
        self._reviewed.connect(self._show)
        self._applied.connect(self._on_applied)

    def start(self) -> None:
        """Démarre en arrière-plan. Le correcteur met une trentaine de secondes à être prêt."""
        self._thread.start()

    def stop(self) -> None:
        """Arrête tout et masque l'affichage."""
        self._stopping.set()
        self._tool.stop()
        if self._thread.is_alive():
            self._thread.join(_STOP_TIMEOUT_S)
        self._show(None)
        self.panel.hide()

    # ─── Fil de suivi ─────────────────────────────────────────────────────────

    def _run(self) -> None:
        reader = self._create_reader()
        if reader is None:
            logger.info("Writing Coach n'existe pas encore sur ce système.")
            return
        if not self._tool.start():
            return
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="writing-check") as executor:

            def check(text: str) -> Future[tuple[Fault, ...]]:
                return executor.submit(find_faults, text, self._tool.ask)

            self._follow(DraftWatcher(reader, check))

    def _follow(self, watcher: DraftWatcher) -> None:
        shown: Review | None = None
        while not self._stopping.wait(_TICK_S):
            while not self._commands.empty():
                self._commands.get()(watcher)
            review = watcher.tick()
            if review != shown:
                shown = review
                self._reviewed.emit(review)

    def _apply(self, review: Review, watcher: DraftWatcher) -> None:
        self._applied.emit(watcher.apply(review))

    # ─── Affichage (fil Qt) ───────────────────────────────────────────────────

    def _show(self, review: Review | None) -> None:
        self._review = review
        if review is None or not review.faults:
            self.underlines.hide()
            self.badge.hide()
        else:
            screen = screen_of(review.area)
            area = to_logical(review.area, screen)
            words = [to_logical(box, screen) for box in review.boxes]
            self.underlines.show_under(words, area)
            self.badge.show_count(len(review.faults), area)
        if review is None or not self.panel.isVisible() or _same_content(self._in_panel, review):
            return
        if review.faults or not self._just_applied:
            self._fill_panel(review)

    def _toggle_panel(self) -> None:
        if self.panel.isVisible():
            self.panel.dismiss()
        elif self._review is not None:
            self._apply_failed = False
            self._fill_panel(self._review)
            self.panel.open_on(screen_of(self._review.area))

    def _fill_panel(self, review: Review) -> None:
        self._in_panel, self._just_applied = review, False
        if review.faults:
            self.panel.set_content(
                FaultsView(
                    review,
                    on_apply=partial(self._on_apply, review),
                    on_copy=partial(_copy, review.corrected_passage),
                    on_ignore=self._on_ignore,
                    apply_failed=self._apply_failed,
                )
            )
        else:
            self.panel.set_content(GoodView("Aucune faute dans ton texte."))

    def _on_apply(self, review: Review) -> None:
        self._apply_failed = False
        self.underlines.hide()
        self.badge.hide()
        self._commands.put(partial(self._apply, review))

    def _on_applied(self, done: bool) -> None:
        self._apply_failed, self._just_applied = not done, done
        if done:
            self.panel.set_content(GoodView("Texte corrigé dans ton brouillon."))
            return
        self._show(self._review)
        review = self._review if self._review is not None else self._in_panel
        if review is not None:
            self._fill_panel(review)

    def _on_ignore(self, key: str) -> None:
        self._commands.put(lambda watcher: watcher.ignore(key))


def _same_content(first: Review | None, second: Review) -> bool:
    """Seule la position a changé : refaire le panneau le ferait clignoter."""
    return first is not None and (first.text, first.faults) == (second.text, second.faults)


def _copy(text: str) -> None:
    QGuiApplication.clipboard().setText(text)
