"""Tutor : remarque qu'on révise, propose son aide, donne des pistes et garde des fiches.

La page n'est lue que sur l'ordinateur. Rien ne part vers l'IA avant un clic,
et jamais sans l'accord de l'élève (voir `AiDesk`).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial

from PySide6.QtCore import QObject, Signal

from modules.tutor.add_course_view import NO_DOCUMENT_TEXT, NO_VIDEO_TEXT
from modules.tutor.ai_desk import AiDesk
from modules.tutor.companion import NOTHING, Companion, Showing, Sight
from modules.tutor.computer_sound import can_listen_to_computer
from modules.tutor.course_draft import CourseDraft
from modules.tutor.course_reading import READING_PAUSES, CourseReading
from modules.tutor.hint_panel import HintPanel
from modules.tutor.lesson import StudyMode
from modules.tutor.notebook import Notebook
from modules.tutor.page import FIELD_MARK, Page, PageWindow, create_page_reader
from modules.tutor.session import CreateReader, TutorSession
from modules.tutor.study_page import Exercise, page_title
from modules.tutor.study_room import StudyRoom
from modules.tutor.teacher import Teacher
from shared.app_settings import SettingsStore
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.page_corner.corner_card import CardAction
from shared.page_corner.page_corner import PageCorner, PageHelp, Presence, Section
from shared.screen_area import screen_of
from shared.web_address import is_video

_ENABLED_SETTING = "tutor_enabled"
# Au-delà, la carte prendrait trop de place : la liste s'ouvre dans le panneau.
_MAX_EXERCISES_ON_CARD = 6
_VIDEO_SITE_SUFFIX = re.compile(
    r"\s+[-–—|•]\s+(?:YouTube|Vimeo|Dailymotion|Twitch)$", re.IGNORECASE
)


@dataclass(frozen=True)
class _HintOn:
    """Clic sur le bouton d'un exercice. Deux cartes identiques doivent rester égales."""

    give_hint: Callable[[str], None]
    exercise: str

    def __call__(self) -> None:
        self.give_hint(self.exercise)


class Tutor(QObject):
    """Relie le suivi de la page, le coin commun, le panneau et la fenêtre."""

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
        corner: PageCorner,
        *,
        create_reader: CreateReader = create_page_reader,
        create_teacher: Callable[[str], Teacher] = Teacher,
        notebook: Notebook | None = None,
        draft: CourseDraft | None = None,
    ) -> None:
        """Prépare le module, arrêté jusqu'à `start`.

        Args:
            settings: Réglages conservés d'un lancement à l'autre.
            consents: Accord de l'élève pour l'envoi à l'IA.
            corner: Pastille et carte, communes à tous les modules.
            create_reader: Construit l'accès aux pages, dans le fil qui s'en servira.
            create_teacher: Construit le précepteur (Groq par défaut).
            notebook: Carnet de l'élève (fichier local par défaut).
            draft: Cours en préparation (gardé à côté du carnet par défaut).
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
        # Page sur laquelle le panneau s'est ouvert, et ses exercices : l'élève peut en regarder
        # une autre pendant ce temps.
        self._panel_page: tuple[PageWindow, tuple[Exercise, ...]] | None = None
        # Un accès par fenêtre, et un pour la lecture : une demande de l'un n'annule pas les autres.
        self._panel_desk = AiDesk(consents, create_teacher, self)
        self._room_desk = AiDesk(consents, create_teacher, self)
        self._reading = CourseReading(
            self._notebook,
            AiDesk(consents, create_teacher, self, max_pauses=READING_PAUSES),
            lambda: self._room_desk.is_working or self._panel_desk.is_working,
            self,
        )
        self.corner = corner
        self.room = StudyRoom(
            self._notebook,
            self._room_desk,
            self._reading,
            draft if draft is not None else CourseDraft(self._notebook.directory),
            on_open_settings=self.settings_requested.emit,
        )
        self.panel = HintPanel(
            self._notebook,
            self._panel_desk,
            on_choose=self._help_with,
            on_solved=self._stop_reading_answers,
            on_open_room=lambda subject_id: self.room.open(subject_id=subject_id),
            on_open_settings=self.settings_requested.emit,
        )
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
        self._reading.stop()
        self.room.stop()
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
        self._reading.stop()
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
        self.corner.show_help(Section.STUDY, self._page_help(self._sight))

    def _page_help(self, sight: Sight) -> PageHelp | None:
        """Ce que le Tutor propose. Des méthodes, pas des `lambda` : deux cartes se comparent."""
        window, page = sight.window, sight.page
        if window is None:
            return None
        on_request = CardAction("Réviser avec le Tutor", self._open_room_for_page)
        if _is_playable(page):
            on_request = CardAction("Écouter la vidéo", self._listen_to_page)
        base = PageHelp(window.key, window.area, Presence.ON_REQUEST, (on_request,))
        open_room = CardAction("Ouvrir le Tutor", self._open_room_for_page)
        if sight.showing is Showing.OFFER:
            offer = replace(
                base,
                presence=Presence.OFFER,
                title="Tu révises « {topic} » ?",
                topic=page_title(window.title),
                dismiss=CardAction("Pas maintenant", self._decline_offer),
            )
            if _is_playable(page):
                text = "Iris écrit ce qui est dit pendant que tu regardes, puis en fait un cours."
                listen = CardAction("Écouter la vidéo", self._listen_to_page)
                return replace(offer, text=text, actions=(listen,))
            if page is None or is_video(page.address):
                # Rien à lire sur place : il faudra un fichier ou un texte collé.
                text = "Je peux en tirer des fiches et te l'expliquer, dans le Tutor."
                return replace(offer, text=text, actions=(open_room,))
            text = "Je peux t'accompagner sur cette page, ou dans le Tutor."
            accompany = CardAction("Ici, sur la page", self._accompany)
            return replace(offer, text=text, actions=(accompany, open_room))
        if sight.showing is Showing.STUCK and sight.exercise is not None:
            return self._stuck_question(replace(base, presence=Presence.QUESTION), sight)
        if sight.showing is not Showing.PILL:
            return base
        pill = replace(
            base,
            presence=Presence.PILL,
            hint="Iris t'accompagne sur cette page",
            dismiss=CardAction("Ne plus m'accompagner", self._decline_offer),
        )
        if sight.exercise is None or not sight.exercise.is_solvable:
            text = "Je peux t'expliquer cette page et préparer des fiches."
            return replace(pill, text=text, actions=(open_room,))
        text = "Un indice sur « {topic} », ou des fiches sur toute la page."
        if len(sight.exercises) > 1:
            text = "Un indice sur un exercice, ou des fiches sur toute la page."
        actions = (*self._hint_buttons(sight.exercises), open_room)
        return replace(pill, text=text, topic=sight.exercise.name, actions=actions)

    def _stuck_question(self, question: PageHelp, sight: Sight) -> PageHelp:
        exercise, not_now = sight.exercise, CardAction("Pas maintenant", self._leave_alone)
        if exercise is not None and (exercise.fields or len(sight.exercises) == 1):
            return replace(
                question,
                title="Tu bloques sur cette question ?",
                text="Je peux te donner un indice.",
                actions=(*self._hint_buttons((exercise,)), not_now),
            )
        # Sur un PDF, rien ne dit lequel il cherche.
        return replace(
            question,
            title="Tu bloques sur un exercice ?",
            text="Dis-moi lequel, je te donne un indice.",
            actions=self._hint_buttons(sight.exercises),
            dismiss=not_now,
        )

    def _hint_buttons(self, exercises: tuple[Exercise, ...]) -> tuple[CardAction, ...]:
        if len(exercises) == 1:
            return (CardAction("Un indice", _HintOn(self._give_hint, exercises[0].name)),)
        if len(exercises) > _MAX_EXERCISES_ON_CARD:
            return (CardAction("Choisir l'exercice", self._choose_exercise),)
        names = [exercise.name for exercise in exercises]
        return tuple(CardAction(name, _HintOn(self._give_hint, name)) for name in names)

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def _accompany(self) -> None:
        self._post(Companion.accompany)
        self._show_now(Showing.PILL)

    def _decline_offer(self) -> None:
        window = self._sight.window
        if window is not None:
            self._post(lambda companion: companion.decline(window))
        self._show_now(Showing.ON_REQUEST)

    def _leave_alone(self) -> None:
        window, exercises = self._sight.window, self._sight.exercises
        if window is not None:
            self._post(lambda companion: companion.leave_alone(window, exercises))
        self._show_now(Showing.PILL)

    def _choose_exercise(self) -> None:
        window, exercises = self._sight.window, self._sight.exercises
        if window is not None:
            self._panel_page = window, exercises
            self.panel.choose_among(exercises, screen_of(window.area))

    def _give_hint(self, name: str) -> None:
        window, exercises = self._sight.window, self._sight.exercises
        exercise = next((one for one in exercises if one.name == name), None)
        if window is not None and exercise is not None:
            self._panel_page = window, exercises
            self._help_with(exercise)

    def _help_with(self, exercise: Exercise) -> None:
        if self._panel_page is None:
            return
        window, exercises = self._panel_page
        self._stop_reading_answers()
        self._helped = (window, exercise)
        # Il sait où demander un indice : inutile de lui reposer la question sur cette feuille.
        self._post(lambda companion: companion.leave_alone(window, exercises))
        self._post(lambda companion: companion.help_with(window, exercise))
        screen = screen_of(window.area)
        self.panel.help_with((window.key, exercise.name), exercise, screen, exercises)

    def _listen_to_page(self) -> None:
        window = self._sight.window
        if window is not None:
            self._close_offer(window)
            title = _VIDEO_SITE_SUFFIX.sub("", page_title(window.title))
            self.room.listen(title, screen_of(window.area))

    def _close_offer(self, window: PageWindow) -> None:
        if self._sight.showing is Showing.OFFER:
            # Un autre cours ouvert juste après doit encore avoir son offre.
            self._post(lambda companion: companion.close_offer(window))
            self._show_now(Showing.ON_REQUEST)

    def _open_room_for_page(self) -> None:
        window, page = self._sight.window, self._sight.page
        if window is None:
            return
        screen = screen_of(window.area)
        self._close_offer(window)
        if page is None or is_video(page.address):
            self.room.ask_for_course(NO_DOCUMENT_TEXT if page is None else NO_VIDEO_TEXT)
            self.room.window.open_on(screen)
        elif page.pdf is not None:
            self.room.open_with_pdf(page.pdf, screen)
        else:
            text = page.text.replace(FIELD_MARK, "")
            self.room.open_with_page(page_title(window.title), text, page.address, screen)

    def _stop_reading_answers(self) -> None:
        if self._helped is not None:
            window, exercise = self._helped
            self._post(lambda companion: companion.finish(window, exercise))

    def _on_panel_closed(self) -> None:
        self._panel_desk.forget()
        self._stop_reading_answers()

    def _show_now(self, showing: Showing) -> None:
        """Répond au clic tout de suite, sans attendre le prochain relevé."""
        self._sight = replace(self._sight, showing=showing)
        self._show_corner()

    def _post(self, command: Callable[[Companion], None]) -> None:
        if self._session is not None:
            self._session.post(command)


def _is_playable(page: Page | None) -> bool:
    """Page d'une vidéo, qu'Iris peut écouter avec l'élève."""
    return page is not None and is_video(page.address) and can_listen_to_computer()
