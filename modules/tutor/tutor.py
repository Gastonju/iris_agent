"""Tutor : remarque qu'on révise, propose son aide, donne des pistes et garde des fiches.

La page n'est lue que sur l'ordinateur. Rien ne part vers l'IA avant un clic,
et jamais sans l'accord de l'élève (voir `AiDesk`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal

from modules.tutor.ai_desk import AiDesk
from modules.tutor.companion import NOTHING, Companion, Showing, Sight
from modules.tutor.corner_card import CardAction, CardContent, CornerCard, Pill
from modules.tutor.hint_panel import HintPanel
from modules.tutor.lesson import StudyMode
from modules.tutor.notebook import Notebook
from modules.tutor.page import FIELD_MARK, PageWindow, create_page_reader
from modules.tutor.session import CreateReader, TutorSession
from modules.tutor.study_page import Exercise, page_title
from modules.tutor.study_room import StudyRoom
from modules.tutor.teacher import Teacher
from shared.app_settings import SettingsStore
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.screen_area import screen_of

_ENABLED_SETTING = "tutor_enabled"
# La pastille redevient discrète si l'élève n'a rien choisi.
_MENU_DURATION_MS = 12_000


class Tutor(QObject):
    """Relie le suivi de la page, la carte du coin, le panneau et la fenêtre."""

    # L'état a changé sans passer par la fenêtre d'Iris.
    changed = Signal()
    # L'élève veut voir les réglages du module, dans la fenêtre d'Iris.
    settings_requested = Signal()

    # Premier argument : la session, pour écarter ce qu'une session arrêtée enverrait encore.
    _status_changed = Signal(int, object)
    _sighted = Signal(int, object)

    def __init__(
        self,
        settings: SettingsStore,
        consents: ConsentManager,
        *,
        create_reader: CreateReader = create_page_reader,
        create_teacher: Callable[[str], Teacher] = Teacher,
        notebook: Notebook | None = None,
    ) -> None:
        """Prépare le module, arrêté jusqu'à `start`.

        Args:
            settings: Réglages conservés d'un lancement à l'autre.
            consents: Accord de l'élève pour l'envoi à l'IA.
            create_reader: Construit l'accès aux pages, dans le fil qui s'en servira.
            create_teacher: Construit le précepteur (Groq par défaut).
            notebook: Carnet de l'élève (fichier local par défaut).
        """
        super().__init__()
        self._settings = settings
        self._create_reader = create_reader
        self._notebook = notebook if notebook is not None else Notebook()
        self._session: TutorSession | None = None
        self._session_id = 0
        self._status = ModuleStatus.PAUSED
        self._sight = NOTHING
        # Page et exercice où l'élève a demandé de l'aide.
        self._helped: tuple[PageWindow, Exercise] | None = None
        # Un accès par fenêtre : une demande de l'une n'annule pas celle de l'autre.
        self._panel_desk = AiDesk(consents, create_teacher, self)
        self._room_desk = AiDesk(consents, create_teacher, self)
        self.card, self.pill = CornerCard(), Pill()
        self.room = StudyRoom(
            self._notebook, self._room_desk, on_open_settings=self.settings_requested.emit
        )
        self.panel = HintPanel(
            self._notebook,
            self._panel_desk,
            on_solved=self._stop_reading_answers,
            on_open_room=lambda subject_id: self.room.open(subject_id=subject_id),
            on_open_settings=self.settings_requested.emit,
        )
        self._menu_timer = QTimer(self)
        self._menu_timer.setSingleShot(True)
        self._menu_timer.setInterval(_MENU_DURATION_MS)
        self._menu_timer.timeout.connect(self._close_menu)
        self.pill.clicked.connect(self._open_menu)
        self.panel.window.closed.connect(self._on_panel_closed)
        self._status_changed.connect(self._on_status)
        self._sighted.connect(self._on_sight)

    # ─── Marche, arrêt et réglages ────────────────────────────────────────────

    def start(self) -> None:
        """Démarre en arrière-plan, sauf si l'utilisateur a éteint le module."""
        if self._settings.get(_ENABLED_SETTING) is not False:
            self._start_session()

    def stop(self) -> None:
        """Arrête tout et masque l'affichage. Le réglage de l'utilisateur ne change pas."""
        self._session_id += 1
        session, self._session = self._session, None
        if session is not None:
            session.stop()
        self._status = ModuleStatus.PAUSED
        self._panel_desk.forget()
        self._sight = NOTHING
        self.panel.close()
        self._show_corner()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        return self._status

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient au prochain lancement."""
        self._settings.set(_ENABLED_SETTING, enabled)
        self.stop()
        if enabled:
            self._start_session()

    @property
    def ai_consent_granted(self) -> bool:
        """L'élève accepte que son cours et ses réponses soient envoyés à l'IA."""
        return self._panel_desk.is_allowed

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire l'accord pour l'IA."""
        self._panel_desk.allow(granted)
        if granted:
            self.room.resume()
            return
        self.room.choose_mode(StudyMode.CARDS)
        self.panel.close()

    @property
    def due_cards(self) -> int:
        """Nombre de fiches à revoir aujourd'hui, toutes matières confondues."""
        return len(self._notebook.due_cards())

    def open_window(self) -> None:
        """Ouvre la fenêtre du Tutor, depuis Iris."""
        self.room.open()

    def _start_session(self) -> None:
        self._session_id += 1
        self._status = ModuleStatus.STARTING
        self._session = TutorSession(
            self._create_reader,
            on_status=partial(self._status_changed.emit, self._session_id),
            on_sight=partial(self._sighted.emit, self._session_id),
        )
        self._session.start()

    def _on_status(self, session_id: int, status: ModuleStatus) -> None:
        if session_id == self._session_id and status is not self._status:
            self._status = status
            self.changed.emit()

    # ─── Coin de la page ──────────────────────────────────────────────────────

    def _on_sight(self, session_id: int, sight: Sight) -> None:
        if session_id != self._session_id:
            return
        self._sight = sight
        self._show_corner()
        if sight.attempt is not None and sight.window is not None and sight.exercise is not None:
            self.panel.read((sight.window.key, sight.exercise.name), sight.exercise, sight.attempt)

    def _show_corner(self) -> None:
        """Affiche la carte, la pastille ou rien. Le panneau ouvert les remplace."""
        sight = self._sight
        content = self._card_content(sight)
        if sight.window is None or self.panel.window.isVisible():
            self.card.hide()
            self.pill.hide()
        elif content is not None:
            self.pill.hide()
            self.card.show_card(content, sight.window.area)
        else:
            self.card.hide()
            self.pill.show_in(sight.window.area)

    def _card_content(self, sight: Sight) -> CardContent | None:
        """Textes de la carte. Des méthodes, pas des `lambda` : deux cartes égales se comparent."""
        topic = page_title(sight.window.title) if sight.window is not None else ""
        if sight.showing is Showing.OFFER:
            return CardContent(
                title="Tu révises « {topic} » ?",
                text="Je peux t'accompagner sur cette page, ou dans le Tutor.",
                primary=CardAction("Ici, sur la page", self._accompany),
                secondary=CardAction("Ouvrir le Tutor", self._open_room_for_page),
                links=(CardAction("Pas maintenant", self._decline_offer),),
                topic=topic,
            )
        if sight.showing is Showing.STUCK:
            return CardContent(
                title="Tu bloques sur cette question ?",
                text="Je peux te donner un indice.",
                primary=CardAction("Un indice", self._give_hint),
                secondary=CardAction("Pas maintenant", self._leave_alone),
                links=(),
            )
        if sight.showing is not Showing.PILL or not self._menu_timer.isActive():
            return None
        links = (
            CardAction("Fermer", self._close_menu),
            CardAction("Ne plus m'accompagner", self._decline_offer),
        )
        open_room = CardAction("Ouvrir le Tutor", self._open_room_for_page)
        if sight.exercise is None or not sight.exercise.is_solvable:
            text = "Je peux t'expliquer cette page et préparer des fiches."
            return CardContent("Besoin d'aide ?", text, open_room, None, links)
        return CardContent(
            title="Besoin d'aide ?",
            text="Un indice sur « {topic} », ou des fiches sur toute la page.",
            primary=CardAction("Un indice", self._give_hint),
            secondary=open_room,
            links=links,
            topic=sight.exercise.name,
        )

    def _open_menu(self) -> None:
        self._menu_timer.start()
        self._show_corner()

    def _close_menu(self) -> None:
        self._menu_timer.stop()
        self._show_corner()

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def _accompany(self) -> None:
        self._post(Companion.accompany)
        self._show_now(Showing.PILL)

    def _decline_offer(self) -> None:
        window = self._sight.window
        if window is not None:
            self._post(lambda companion: companion.decline(window))
        self._show_now(Showing.NOTHING)

    def _leave_alone(self) -> None:
        window, exercise = self._sight.window, self._sight.exercise
        if window is not None and exercise is not None:
            self._post(lambda companion: companion.leave_alone(window, exercise))
        self._show_now(Showing.PILL)

    def _give_hint(self) -> None:
        window, exercise = self._sight.window, self._sight.exercise
        if window is None or exercise is None:
            return
        self._menu_timer.stop()
        self._helped = (window, exercise)
        self._post(lambda companion: companion.help_with(window, exercise))
        self.panel.help_with((window.key, exercise.name), exercise, screen_of(window.area))
        self._show_corner()

    def _open_room_for_page(self) -> None:
        window, page = self._sight.window, self._sight.page
        if window is None:
            return
        screen = screen_of(window.area)
        if self._sight.showing is Showing.OFFER:
            # Un autre cours ouvert juste après doit encore avoir son offre.
            self._post(lambda companion: companion.close_offer(window))
            self._show_now(Showing.NOTHING)
        self._close_menu()
        if page is None:
            self.room.ask_for_course()
            self.room.window.open_on(screen)
        elif page.pdf is not None:
            self.room.open_with_pdf(page.pdf, screen)
        else:
            text = page.text.replace(FIELD_MARK, "")
            self.room.open_with_page(page_title(window.title), text, screen)

    def _stop_reading_answers(self) -> None:
        if self._helped is not None:
            window, exercise = self._helped
            self._post(lambda companion: companion.finish(window, exercise))

    def _on_panel_closed(self) -> None:
        self._panel_desk.forget()
        self._stop_reading_answers()
        self._show_corner()

    def _show_now(self, showing: Showing) -> None:
        """Répond au clic tout de suite, sans attendre le prochain relevé."""
        self._menu_timer.stop()
        self._sight = replace(self._sight, showing=showing)
        if showing is Showing.NOTHING:
            self._sight = NOTHING
        self._show_corner()

    def _post(self, command: Callable[[Companion], None]) -> None:
        if self._session is not None:
            self._session.post(command)
