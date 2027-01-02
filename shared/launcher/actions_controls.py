"""Ce que la fenêtre d'Iris peut lire et demander au module Autonomous Actions."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Protocol

from shared.actions import Action, Contact, PastAction, Step
from shared.ask_ai import AiProblem
from shared.contact_accounts import ContactAccountControls
from shared.launcher.module_screen import AiModuleControls


class VoiceState(StrEnum):
    """Où en est la demande à la voix."""

    # L'oreille d'Iris n'est pas encore téléchargée.
    NOT_INSTALLED = "not_installed"
    DOWNLOADING = "downloading"
    READY = "ready"
    LISTENING = "listening"
    # N'écoute plus, écrit ce qui a été dit.
    WRITING = "writing"
    # S'est arrêté sans que la personne l'ait demandé : rien n'est parti, `take` rend le texte.
    HEARD = "heard"
    # Aucun micro, ou Windows en refuse l'accès.
    NO_MICROPHONE = "no_microphone"
    FAILED = "failed"


class WakeState(StrEnum):
    """Où en est l'écoute de « Hi Iris »."""

    OFF = "off"
    # L'oreille d'Iris n'est pas encore téléchargée.
    NO_EAR = "no_ear"
    # L'oreille se charge : quelques secondes.
    STARTING = "starting"
    LISTENING = "listening"
    # Iris réessaie toute seule.
    NO_MICROPHONE = "no_microphone"
    FAILED = "failed"


class TalkNeed(StrEnum):
    """Ce qui empêche un appel de partir, ou Iris d'y parler."""

    # Iris est déjà au téléphone.
    BUSY = "busy"
    # Iris doit dire pour qui elle appelle, et faire passer ce qui se dit par l'IA.
    NAME = "name"
    CONSENT = "consent"
    # Aucun téléphone n'a été relié à ce PC.
    PHONE = "phone"
    # Un casque Bluetooth est relié à ce PC : le son de l'appel resterait sur le téléphone.
    HEADSET = "headset"
    # La personne a coupé son micro : Windows ne laisserait rien entendre de l'appel.
    MICROPHONE = "microphone"
    # L'oreille, ou la voix dans cette langue : pas installée.
    EAR = "ear"
    VOICE = "voice"


class HandsFreeControls(Protocol):
    """« Hi Iris, appelle Martial », sans un clic. Le micro reste ouvert, rien n'est gardé."""

    @property
    def changed(self) -> Any:
        """Signal Qt : l'écoute ou son réglage a changé."""
        ...

    @property
    def is_on(self) -> bool:
        """La personne l'a allumée. Non par défaut."""
        ...

    @property
    def state(self) -> WakeState:
        """Où en est l'écoute."""
        ...

    @property
    def is_direct(self) -> bool:
        """Iris lance l'appel elle-même. Sinon, l'appli d'appels demande de valider."""
        ...

    def set_on(self, on: bool) -> None:
        """Allume ou éteint l'écoute, et s'en souvient."""
        ...


class VoiceControls(Protocol):
    """Parler à Iris au lieu d'écrire. Tout reste sur l'ordinateur, rien n'est enregistré."""

    @property
    def changed(self) -> Any:
        """Signal Qt : l'état, le texte entendu ou le téléchargement a changé."""
        ...

    @property
    def state(self) -> VoiceState:
        """Où en est l'écoute."""
        ...

    @property
    def text(self) -> str:
        """Ce qu'Iris a entendu jusqu'ici, vide avant."""
        ...

    @property
    def download_share(self) -> float:
        """Part déjà téléchargée, de 0 à 1."""
        ...

    @property
    def download_mb(self) -> int:
        """Taille du téléchargement, en mégaoctets."""
        ...

    def download(self) -> None:
        """Télécharge l'oreille d'Iris. Seulement après un clic : le fichier est gros."""
        ...

    def listen(self) -> None:
        """Ouvre le micro, jusqu'à `finish`, `cancel`, ou une demi-minute."""
        ...

    def finish(self) -> None:
        """Ferme le micro. Ce qui a été dit devient une demande, et part à l'IA.

        Seul un clic l'appelle. Au bout du temps, ou si le micro se débranche, rien ne part :
        l'état devient `HEARD`.
        """
        ...

    def take(self) -> str:
        """Rend ce qui a été dit et n'est pas parti, à relire dans le champ, puis l'oublie."""
        ...

    def cancel(self) -> None:
        """Arrête tout : le micro, dont rien n'est gardé, la voix d'Iris, le téléchargement."""
        ...

    @property
    def can_speak(self) -> bool:
        """La voix d'Iris est installée dans la langue affichée."""
        ...

    @property
    def speaks(self) -> bool:
        """Iris lit ses réponses à voix haute. Non par défaut."""
        ...

    def set_speaks(self, speaks: bool) -> None:
        """Change ce réglage."""
        ...


class ActionsControls(AiModuleControls, Protocol):
    """Le module. Rien n'agit sans `confirm`, avec la fiche exacte que la personne a vue."""

    @property
    def changed(self) -> Any:
        """Signal Qt : une fiche, une réponse ou un réglage a changé."""
        ...

    @property
    def voice(self) -> VoiceControls | None:
        """Demande à la voix, `None` si elle n'existe pas ici."""
        ...

    @property
    def accounts(self) -> ContactAccountControls | None:
        """Comptes d'où viennent les contacts, `None` sans eux."""
        ...

    @property
    def hands_free(self) -> HandsFreeControls | None:
        """« Hi Iris, appelle… », `None` si cette écoute n'existe pas ici."""
        ...

    # Demander

    def ask(self, text: str) -> None:
        """Comprend une demande écrite, avec l'IA, et prépare les fiches.

        Les fiches pas encore terminées partent avec : « plutôt à 21 h » les corrige.
        """
        ...

    def stop_asking(self) -> None:
        """N'attend plus la réponse en cours."""
        ...

    @property
    def request(self) -> str:
        """Dernière demande envoyée. Vide au départ, si elle a été arrêtée, ou sans ses fiches."""
        ...

    @property
    def is_thinking(self) -> bool:
        """La réponse est attendue."""
        ...

    @property
    def problem(self) -> AiProblem | None:
        """Pourquoi l'IA n'a pas répondu à la dernière demande."""
        ...

    @property
    def is_not_understood(self) -> bool:
        """L'IA a répondu, mais n'y a trouvé aucune action qu'Iris sait préparer."""
        ...

    @property
    def is_partly_read(self) -> bool:
        """Une partie de la réponse de l'IA ne se lisait pas : une fiche ou une heure manque."""
        ...

    @property
    def is_all_noted(self) -> bool:
        """Tout ce que la personne a demandé est dans ses fiches. Sinon, rien n'est « prêt »."""
        ...

    # Les fiches

    @property
    def steps(self) -> tuple[Step, ...]:
        """Actions en cours et terminées depuis l'ouverture d'Iris, dans l'ordre des demandes."""
        ...

    def add(self, action: Action) -> int:
        """Ajoute une fiche à remplir soi-même, sans IA, et rend son numéro."""
        ...

    def change(self, step_id: int, action: Action) -> None:
        """Remplace le contenu d'une fiche pas encore confirmée.

        D'une réservation ouverte, seul ce que garde `as_agreed` change encore.
        """
        ...

    @property
    def can_talk(self) -> bool:
        """Iris sait parler à la place de la personne dans un appel, sur ce système."""
        ...

    def call_need(self, action: Action) -> TalkNeed | None:
        """Ce qui empêche cet appel. `None` : rien, ou ce n'est pas un appel."""
        ...

    def confirm(self, step_id: int, seen: Action) -> bool:
        """Exécute une action. À n'appeler que sur un clic de la personne.

        Args:
            step_id: La fiche.
            seen: L'action telle qu'elle est affichée. Si elle a changé depuis, rien n'est fait.

        Returns:
            Faux si rien n'a été fait : fiche changée, incomplète ou déjà confirmée.
        """
        ...

    def open_again(self, step_id: int) -> None:
        """Rouvre la page ou l'appli d'une action déjà confirmée."""
        ...

    def finish(self, step_id: int) -> None:
        """La personne dit que c'est réservé, ou envoyé. Une réservation va alors dans l'agenda."""
        ...

    def leaves_text_out(self, action: Action) -> bool:
        """Le texte est trop long pour être mis d'avance : confirmer le copiera."""
        ...

    def drop(self, step_id: int) -> None:
        """Retire une fiche, sans rien faire d'autre. Pas encore terminée, elle peut revenir."""
        ...

    @property
    def dropped(self) -> tuple[Step, ...]:
        """Fiches que la dernière demande a retirées, et la dernière retirée d'un clic.

        Vide dès la demande ou la fiche suivante.
        """
        ...

    def take_back(self) -> None:
        """Remet ces fiches à leur place."""
        ...

    # Ce qu'Iris retient, chiffré sur ce PC

    @property
    def is_memory_broken(self) -> bool:
        """Le trousseau du système ne répond pas : rien ne peut être retenu."""
        ...

    def start_memory_over(self) -> bool:
        """Repart d'un carnet vide. À n'appeler qu'après confirmation : l'ancien ne se lira plus.

        Returns:
            Faux si l'ancien carnet est toujours là : relu entre-temps, ou trousseau toujours
            muet. `is_memory_broken` les distingue.
        """
        ...

    @property
    def booking_name(self) -> str:
        """Nom donné aux réservations, vide s'il n'est pas choisi."""
        ...

    def set_booking_name(self, name: str) -> bool:
        """Change ce nom. Rend faux s'il n'a pas pu être gardé."""
        ...

    @property
    def contacts(self) -> tuple[Contact, ...]:
        """Personnes à qui écrire, par ordre alphabétique.

        Celles d'un compte ont une `source`. Deux d'entre elles peuvent avoir le même nom.
        """
        ...

    def contacts_named(self, name: str) -> tuple[Contact, ...]:
        """Les contacts que ce nom, ou ce prénom seul, peut désigner. Aucun n'est choisi."""
        ...

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Ajoute un contact écrit par la personne, ou remplace celui du même nom.

        Args:
            contact: Le contact.
            old_name: Nom qu'il avait, pour le renommer.

        Returns:
            Faux si rien n'a changé : pas de nom, déjà `MAX_CONTACTS` contacts, ou carnet qui ne
            s'écrit pas.
        """
        ...

    def forget_contact(self, name: str) -> bool:
        """Retire un contact écrit par la personne. Rend faux s'il est toujours là."""
        ...

    @property
    def history(self) -> tuple[PastAction, ...]:
        """Actions terminées, la plus récente d'abord."""
        ...

    def clear_history(self) -> bool:
        """Vide l'historique. À n'appeler qu'après confirmation. Rend faux s'il est toujours là."""
        ...
