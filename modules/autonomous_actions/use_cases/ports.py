"""Ce dont le module a besoin autour de lui. Chaque interface a son adaptateur et son faux."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from modules.autonomous_actions.use_cases.call_talk import Errand
from modules.autonomous_actions.use_cases.hold_call import CallResult
from shared.actions import Action, Contact, PastAction
from shared.agenda import Event, Saved
from shared.launcher.actions_controls import TalkNeed
from shared.task_kind import TaskKind


@dataclass(frozen=True)
class Reading:
    """Ce qu'une demande change aux fiches. Si rien ne change, elle n'a pas été comprise."""

    # Une place par fiche envoyée, dans le même ordre. Une fiche dont la demande ne parle pas y
    # revient telle quelle ; `None` : la demande l'annule, ou la remplace par une autre sorte.
    drafts: tuple[Action | None, ...] = field(repr=False)
    added: tuple[Action, ...] = field(default=(), repr=False)
    # Quelque chose de la réponse ne se lisait pas, et aucune fiche ne le redemandera.
    is_partial: bool = False
    # La personne a donné un numéro ou une adresse, et aucune fiche ne l'a. Le carnet n'en met
    # alors pas un autre à la place.
    is_address_lost: bool = False


class Interpreter(Protocol):
    """Comprend une demande écrite."""

    def read(self, request: str, drafts: Sequence[Action], now: datetime) -> Reading:
        """Transforme une demande en fiches. Bloquant : jamais sur le fil Qt.

        Args:
            request: Ce que la personne a écrit ou dit, avec ses retours à la ligne : ils séparent
                un numéro du nombre qui le suit.
            drafts: Fiches pas encore terminées, que la demande peut corriger ou compléter.
                Numéros et adresses n'en partent jamais.
            now: Moment présent, pour « vendredi » ou « ce soir ».

        Raises:
            AiError: Pas de réponse utilisable.
        """
        ...


class Talker(Protocol):
    """Iris parle à la place de la personne dans un appel. Un `AiCall`."""

    @property
    def is_busy(self) -> bool:
        """Un appel se prépare, dure, ou se termine."""
        ...

    def need_in(self, language: str) -> TalkNeed | None:
        """Ce qui manque à ce PC pour un appel dans cette langue. Vide : celle d'Iris."""
        ...

    def start(
        self, errand: Errand, dial: Callable[[], bool], on_ended: Callable[[CallResult], None]
    ) -> None:
        """Appelle, puis parle. Seulement sur un clic de la personne.

        Args:
            errand: Pourquoi Iris appelle.
            dial: Lance l'appel. Rend faux si aucune appli ne s'ouvre.
            on_ended: Reçoit une fois, sur le fil Qt, ce que l'appel a donné.
        """
        ...

    def hang_up(self) -> None:
        """Se tait et raccroche, sans attendre que ce soit fait."""
        ...

    def stop(self) -> None:
        """Comme `hang_up`, en attendant que ce soit fait. Bloquant."""
        ...


class Notebook(Protocol):
    """Ce qu'Iris retient, chiffré sur ce PC. Écrire rend faux si rien n'a pu être gardé."""

    @property
    def is_broken(self) -> bool:
        """Le trousseau ne répond pas, ou le fichier ne se lit plus."""
        ...

    @property
    def booking_name(self) -> str:
        """Nom donné aux réservations."""
        ...

    def set_booking_name(self, name: str) -> bool:
        """Change ce nom."""
        ...

    @property
    def contacts(self) -> tuple[Contact, ...]:
        """Contacts écrits par la personne et venus de ses comptes, par ordre alphabétique.

        Écrit par elle, un contact gagne sur ceux du même nom. Dans les comptes, deux personnes
        peuvent avoir le même nom, avec des numéros différents.
        """
        ...

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Ajoute un contact écrit par la personne, ou remplace celui du même nom.

        Args:
            contact: Le contact.
            old_name: Nom qu'il avait, pour le renommer d'un seul coup.
        """
        ...

    def forget_contact(self, name: str) -> bool:
        """Retire un contact écrit par la personne."""
        ...

    def keep_account_contacts(self, source: str, contacts: Sequence[Contact]) -> bool:
        """Remplace d'un coup tous les contacts venus de ce compte. Faux si rien n'a été gardé.

        Args:
            source: Le compte, « google » ou « icloud ».
            contacts: Tous ses contacts.
        """
        ...

    def forget_account_contacts(self, source: str) -> bool:
        """Retire tous les contacts venus de ce compte."""
        ...

    @property
    def history(self) -> tuple[PastAction, ...]:
        """Actions terminées, la plus récente d'abord."""
        ...

    def add_to_history(self, past: PastAction) -> bool:
        """Retient une action terminée. Les plus anciennes s'effacent."""
        ...

    def clear_history(self) -> bool:
        """Oublie toutes les actions terminées."""
        ...

    def start_over(self) -> bool:
        """Met de côté, sans l'effacer, un carnet qui ne s'ouvre pas, et repart d'un carnet vide.

        Returns:
            Faux si l'ancien carnet est toujours là : il s'ouvre, ou s'est laissé relire, ou le
            trousseau ne répond toujours pas. `is_broken` les distingue.
        """
        ...


class Desktop(Protocol):
    """Ouvre un lien ou une appli, et remplit le presse-papiers."""

    def open(self, address: str) -> bool:
        """Ouvre une adresse fabriquée par `links.py`. Rend faux si rien ne s'ouvre."""
        ...

    def copy(self, text: str) -> None:
        """Met un texte dans le presse-papiers."""
        ...


class Diary(Protocol):
    """L'agenda et la liste des tâches. `main.py` y branche le Planner."""

    def add_event(self, event: Event, on_saved: Callable[[Saved], None]) -> None:
        """Ajoute un évènement, puis appelle `on_saved` sur le fil Qt, aussitôt ou plus tard."""
        ...

    def add_task(self, title: str, kind: TaskKind, due: date | None) -> bool:
        """Ajoute une tâche. Rend faux si elle n'a pas pu être enregistrée."""
        ...
