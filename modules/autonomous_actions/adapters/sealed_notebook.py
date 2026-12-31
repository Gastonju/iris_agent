"""Ce qu'Iris retient pour les actions : contacts, nom des réservations, actions terminées.

Un seul fichier, chiffré par `shared/security/sealed_text.py`. Rien n'est jamais écrit en clair, et
un fichier qui ne s'ouvre pas n'est jamais remplacé : il se lira peut-être au prochain lancement. La
personne peut aussi le mettre de côté (`start_over`) ; il n'est alors pas effacé.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from shared.actions import MAX_CONTACTS, MAX_SHORT_CHARS, Contact, PastAction
from shared.clean_text import clean_line
from shared.plain_text import plain
from shared.security.sealed_text import seal, unseal

logger = logging.getLogger(__name__)

MAX_HISTORY = 50
_KEY_NAME = "autonomous_actions_notebook_key"


@dataclass(frozen=True)
class _Content:
    booking_name: str = field(default="", repr=False)
    # Même ceux d'un compte que la personne a réécrits : ils reviennent si elle retire le sien.
    contacts: tuple[Contact, ...] = ()
    history: tuple[PastAction, ...] = ()

    @cached_property
    def people(self) -> tuple[Contact, ...]:
        """Chaque personne une fois, dans le même ordre."""
        written = {one.name.casefold(): one for one in self.contacts if not one.source}
        found: dict[tuple[str, str], Contact] = {}
        for one in self.contacts:
            name = one.name.casefold()
            mine = written.get(name) if one.source else None
            # Sans numéro, celui que la personne a écrit ne cache pas celui qui en a un.
            if mine is not None and (mine.phone or not one.phone):
                continue
            # Le même nom et le même numéro, dans deux comptes : une seule personne.
            key = (name, (one.phone or one.email).casefold() if one.source else "")
            same = found.get(key, one)
            found[key] = replace(same, phone=same.phone or one.phone, email=same.email or one.email)
        return tuple(found.values())


class SealedNotebook:
    """Le carnet (voir `Notebook`). Lu une fois, puis réécrit en entier à chaque changement."""

    def __init__(self, file: Path) -> None:
        """Lit le carnet. Qu'il n'existe pas encore n'est pas une panne.

        Args:
            file: Le fichier. Son dossier est créé au premier enregistrement.
        """
        self._file = file
        content = _read(file)
        self._is_unread = content is None
        self._is_broken = self._is_unread
        self._content = content or _Content()

    @property
    def is_broken(self) -> bool:
        """Le trousseau ne répond pas, ou le fichier ne se lit plus."""
        return self._is_broken

    @property
    def booking_name(self) -> str:
        """Nom donné aux réservations, vide s'il n'est pas choisi."""
        return self._content.booking_name

    def set_booking_name(self, name: str) -> bool:
        """Change ce nom. Vide : l'oublie."""
        return self._keep(replace(self._content, booking_name=clean_line(name, MAX_SHORT_CHARS)))

    @property
    def contacts(self) -> tuple[Contact, ...]:
        """Contacts, par ordre alphabétique, sans regarder les accents ni les majuscules.

        Écrit par la personne, un contact gagne sur ceux du même nom venus d'un compte, sauf s'il
        n'a pas de numéro et qu'eux en ont un.
        """
        return self._content.people

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Ajoute un contact écrit par la personne, ou remplace celui du même nom.

        Les majuscules ne comptent pas. Ceux des comptes ne bougent pas.

        Args:
            contact: Le contact.
            old_name: Nom qu'il avait. En deux fois, une panne perdrait l'un ou doublerait l'autre.

        Returns:
            Faux si rien n'a été gardé : carnet en panne, plein, ou contact sans nom.
        """
        kept = _contact(vars(replace(contact, source="")))
        if kept is None:
            return False
        contacts = (*self._without(kept.name, clean_line(old_name, MAX_SHORT_CHARS)), kept)
        if sum(not one.source for one in contacts) > MAX_CONTACTS:
            return False
        return self._keep(replace(self._content, contacts=_sorted(contacts)))

    def forget_contact(self, name: str) -> bool:
        """Retire un contact écrit par la personne."""
        return self._keep(
            replace(self._content, contacts=self._without(clean_line(name, MAX_SHORT_CHARS)))
        )

    def keep_account_contacts(self, source: str, contacts: Sequence[Contact]) -> bool:
        """Remplace tous les contacts venus de ce compte, en une seule écriture.

        Args:
            source: Le compte, « google » ou « icloud ».
            contacts: Tous ses contacts. Au-delà de `MAX_CONTACTS`, les derniers sont laissés.

        Returns:
            Faux si rien n'a changé : carnet en panne, ou compte sans nom.
        """
        source = clean_line(source, MAX_SHORT_CHARS)
        if not source:
            # Sans nom de compte, ce serait effacer ceux que la personne a écrits.
            return False
        others = (one for one in self._content.contacts if one.source != source)
        rows = (vars(replace(contact, source=source)) for contact in contacts[:MAX_CONTACTS])
        kept = (one for row in rows if (one := _contact(row)) is not None)
        if len(contacts) > MAX_CONTACTS:
            logger.info("Contacts d'un compte laissés : %d.", len(contacts) - MAX_CONTACTS)
        return self._keep(replace(self._content, contacts=_sorted((*others, *kept))))

    def forget_account_contacts(self, source: str) -> bool:
        """Retire tous les contacts venus de ce compte."""
        return self.keep_account_contacts(source, ())

    @property
    def history(self) -> tuple[PastAction, ...]:
        """Actions terminées, la plus récente d'abord."""
        return self._content.history

    def add_to_history(self, past: PastAction) -> bool:
        """Retient une action terminée. Au-delà de `MAX_HISTORY`, les plus anciennes s'effacent."""
        title = clean_line(past.title, MAX_SHORT_CHARS)
        if not title:
            return False
        history = (replace(past, title=title), *self._content.history)
        return self._keep(replace(self._content, history=history[:MAX_HISTORY]))

    def clear_history(self) -> bool:
        """Oublie toutes les actions terminées."""
        return self._keep(replace(self._content, history=()))

    def start_over(self) -> bool:
        """Met de côté, sans l'effacer, un carnet qui ne s'ouvre pas, et repart d'un carnet vide.

        Returns:
            Faux si aucun fichier n'a bougé : le carnet s'ouvre, le trousseau ne répond toujours
            pas, ou le disque refuse. Si le trousseau répond de nouveau, le carnet est relu tel
            qu'il était, et `is_broken` devient faux.
        """
        if not self._is_broken:
            return False
        content = _read(self._file) if self._is_unread else self._content
        # Avant de toucher au fichier : sans clé, le nouveau carnet ne garderait rien.
        if seal("", _KEY_NAME) is None:
            return False
        if content is None and not self._set_aside():
            return False
        self._content = content or _Content()
        self._is_unread = self._is_broken = False
        return content is None

    def _set_aside(self) -> bool:
        aside = self._file.with_suffix(f".{datetime.now():%Y%m%d-%H%M%S}{self._file.suffix}")
        try:
            self._file.rename(aside)
        except OSError as error:
            # Le type seul : le message contient le chemin, donc le nom de la session.
            logger.warning("Carnet des actions non mis de côté : %s.", type(error).__name__)
            return False
        logger.info("Carnet des actions mis de côté : il ne s'ouvrait pas.")
        return True

    def _without(self, *names: str) -> tuple[Contact, ...]:
        """Tous les contacts, sauf ceux que la personne a écrits sous ces noms."""
        gone = {name.casefold() for name in names}
        return tuple(
            one for one in self._content.contacts if one.source or one.name.casefold() not in gone
        )

    def _keep(self, content: _Content) -> bool:
        """Remplace le carnet. L'ancien reste intact tant que le nouveau n'est pas complet."""
        if self._is_unread:
            return False
        sealed = seal(_written(content), _KEY_NAME)
        self._is_broken = sealed is None
        if sealed is None:
            logger.warning("Carnet des actions non enregistré : trousseau indisponible.")
            return False
        temporary = self._file.with_suffix(".tmp")
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(sealed, encoding="ascii")
            temporary.replace(self._file)
        except OSError as error:
            logger.warning("Carnet des actions non enregistré : %s.", type(error).__name__)
            return False
        self._content = content
        return True


def _read(file: Path) -> _Content | None:
    """Contenu du carnet, vide s'il n'existe pas encore, `None` s'il ne s'ouvre pas."""
    try:
        sealed = file.read_text(encoding="ascii")
    except FileNotFoundError:
        return _Content()
    except (OSError, ValueError) as error:
        logger.warning("Carnet des actions illisible : %s.", type(error).__name__)
        return None
    # `unseal` dit lui-même dans le journal pourquoi il refuse.
    text = unseal(sealed, _KEY_NAME)
    try:
        saved = json.loads(text) if text is not None else None
    except (ValueError, RecursionError):
        saved = None
    if not isinstance(saved, dict):
        return None
    contacts = [one for row in _rows(saved, "contacts") if (one := _contact(row)) is not None]
    history = [past for row in _rows(saved, "history") if (past := _past(row)) is not None]
    return _Content(
        clean_line(saved.get("booking_name"), MAX_SHORT_CHARS),
        _sorted(_bounded(contacts)),
        tuple(history[:MAX_HISTORY]),
    )


def _written(content: _Content) -> str:
    # Champ par champ : ce qui s'ajoutera un jour à une fiche n'arrivera pas ici sans qu'on le voie.
    return json.dumps(
        {
            "booking_name": content.booking_name,
            "contacts": [
                {"name": one.name, "phone": one.phone, "email": one.email, "source": one.source}
                for one in content.contacts
            ],
            "history": [
                {
                    "done_at": past.done_at.isoformat(),
                    "title": past.title,
                    "starts": past.starts.isoformat() if past.starts is not None else None,
                    "is_all_day": past.is_all_day,
                }
                for past in content.history
            ],
        }
    )


def _rows(saved: dict[str, Any], name: str) -> list[dict[str, Any]]:
    rows = saved.get(name)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _contact(row: dict[str, Any]) -> Contact | None:
    name = clean_line(row.get("name"), MAX_SHORT_CHARS)
    phone, email = (_whole(row.get(key)) for key in ("phone", "email"))
    # Sans « source », il date d'avant les comptes : la personne l'a écrit.
    source = clean_line(row.get("source"), MAX_SHORT_CHARS)
    return Contact(name, phone, email, source) if name else None


def _bounded(contacts: Iterable[Contact]) -> Iterable[Contact]:
    """Les premiers de chaque compte : un compte plein ne fait oublier personne d'un autre."""
    counts: Counter[str] = Counter()
    for one in contacts:
        counts[one.source] += 1
        if counts[one.source] <= MAX_CONTACTS:
            yield one


def _whole(value: object) -> str:
    """Numéro ou adresse. Trop long, il est laissé vide : coupé, ce serait celui d'un autre."""
    text = clean_line(value, MAX_SHORT_CHARS + 1)
    return text if len(text) <= MAX_SHORT_CHARS else ""


def _past(row: dict[str, Any]) -> PastAction | None:
    done_at, title = _moment(row.get("done_at")), clean_line(row.get("title"), MAX_SHORT_CHARS)
    if done_at is None or not title:
        return None
    return PastAction(done_at, title, _moment(row.get("starts")), row.get("is_all_day") is True)


def _moment(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _sorted(contacts: Iterable[Contact]) -> tuple[Contact, ...]:
    return tuple(sorted(contacts, key=lambda one: (plain(one.name), one.name)))
