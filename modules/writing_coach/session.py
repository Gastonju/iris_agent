"""Fil à part qui suit le champ actif, de l'allumage à l'arrêt de Writing Coach."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor

from modules.writing_coach.faults import Fault, find_faults
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.text_field import TextFieldReader
from modules.writing_coach.watcher import DraftWatcher, Review
from shared.mail_advice import CheckMail
from shared.module_status import ModuleStatus

logger = logging.getLogger(__name__)

_TICK_S = 0.15
_STOP_TIMEOUT_S = 5
# Un correcteur qui s'arrête tout seul est relancé, mais pas sans fin.
_MAX_STARTS = 3
# Une application peut répondre n'importe quoi : après une erreur imprévue, le suivi se repose
# un instant et reprend. Si elles s'enchaînent, l'état affiché le dit.
_ERROR_PAUSE_S = 1.0
_MAX_ERRORS_IN_A_ROW = 5

CreateReader = Callable[[], TextFieldReader | None]
CreateMailCheck = Callable[[], CheckMail]


class WritingSession:
    """Ne sert qu'une fois : rallumer Writing Coach en crée une nouvelle."""

    def __init__(
        self,
        create_reader: CreateReader,
        tool: LanguageTool,
        create_mail_check: CreateMailCheck,
        *,
        ignored: Iterable[str],
        on_status: Callable[[ModuleStatus], None],
        on_review: Callable[[Review | None], None],
    ) -> None:
        """Prépare la session, arrêtée jusqu'à `start`.

        Args:
            create_reader: Construit l'accès aux champs, dans le fil qui s'en servira.
            tool: Correcteur, pas encore démarré.
            create_mail_check: Construit la vérification des mails, dans ce même fil.
            ignored: Clés des fautes à ne pas signaler.
            on_status: Prévenu, depuis le fil, que la relecture marche ou non.
            on_review: Prévenu, depuis le fil, de ce qu'il faut afficher.
        """
        self._create_reader = create_reader
        self._tool = tool
        self._create_mail_check = create_mail_check
        self._ignored = tuple(ignored)
        self._on_status = on_status
        self._on_review = on_review
        self._commands: queue.SimpleQueue[Callable[[DraftWatcher], None]] = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="writing-coach", daemon=True)

    def start(self) -> None:
        """Démarre. Le correcteur met une trentaine de secondes à être prêt."""
        self._thread.start()

    def stop(self) -> None:
        """Arrête le correcteur et le fil."""
        self._stopping.set()
        self._tool.stop()
        if self._thread.is_alive():
            self._thread.join(_STOP_TIMEOUT_S)

    def post(self, command: Callable[[DraftWatcher], None]) -> None:
        """Fait exécuter `command` par le fil, seul à pouvoir toucher aux champs."""
        self._commands.put(command)

    def _run(self) -> None:
        try:
            self._start_and_follow()
        except Exception as error:
            _log_failure(error)
            self._on_status(ModuleStatus.UNAVAILABLE)

    def _start_and_follow(self) -> None:
        reader = self._create_reader()
        if reader is None:
            logger.info("Writing Coach n'existe pas encore sur ce système.")
            self._on_status(ModuleStatus.UNAVAILABLE)
            return
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="writing-check") as executor:

            def check(text: str) -> Future[tuple[Fault, ...]]:
                return executor.submit(find_faults, text, self._tool.ask)

            watcher = DraftWatcher(
                reader,
                check,
                ignored=self._ignored,
                check_mail=self._create_mail_check(),
            )
            for _ in range(_MAX_STARTS):
                self._on_status(ModuleStatus.STARTING)
                if not self._tool.start():
                    break
                self._on_status(ModuleStatus.RUNNING)
                self._follow(watcher)
                if self._stopping.is_set():
                    return
                logger.warning("Le correcteur s'est arrêté : nouveau démarrage.")
        if not self._stopping.is_set():
            self._on_status(ModuleStatus.UNAVAILABLE)

    def _follow(self, watcher: DraftWatcher) -> None:
        shown: Review | None = None
        errors = 0
        while self._tool.is_alive() and not self._stopping.wait(
            _ERROR_PAUSE_S if errors else _TICK_S
        ):
            review = None
            try:
                review = self._look(watcher)
            except Exception as error:
                errors += 1
                if errors == 1:
                    _log_failure(error)
                if errors == _MAX_ERRORS_IN_A_ROW:
                    self._on_status(ModuleStatus.UNAVAILABLE)
            else:
                if errors >= _MAX_ERRORS_IN_A_ROW:
                    self._on_status(ModuleStatus.RUNNING)
                errors = 0
            if review != shown:
                shown = review
                self._on_review(review)
        self._on_review(None)

    def _look(self, watcher: DraftWatcher) -> Review | None:
        while not self._commands.empty():
            self._commands.get()(watcher)
        return watcher.tick()


def _log_failure(error: Exception) -> None:
    # Jamais la trace ni le message : ils peuvent contenir le texte.
    logger.error("Suivi de l'écriture en échec : %s.", type(error).__name__)
