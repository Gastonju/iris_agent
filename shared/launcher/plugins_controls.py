"""Ce que la fenêtre d'Iris peut lire et changer des plug-ins du Portfolio."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from shared.ask_ai import AiProblem


class ClaudeControls(Protocol):
    """La liaison avec Claude Desktop."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def is_available(self) -> bool:
        """Faux si cette copie d'Iris ne peut pas être appelée par une autre app."""
        ...

    @property
    def reads_companies(self) -> bool:
        """Claude peut lire les fiches des sociétés."""
        ...

    @property
    def reads_shares(self) -> bool:
        """Claude peut lire la répartition du portefeuille, en pourcentages."""
        ...

    @property
    def settings_text(self) -> str:
        """Réglages à coller dans une autre app."""
        ...

    def allow_companies(self, granted: bool) -> None:
        """Accorde la lecture des fiches, ou retire tous les accès."""
        ...

    def allow_shares(self, granted: bool) -> None:
        """Accorde ou retire la lecture de la répartition du portefeuille."""
        ...

    def prepare(self) -> Path | None:
        """Écrit le fichier que Claude Desktop installe, `None` si c'est impossible."""
        ...


class MethodItem(Protocol):
    """Une méthode d'analyse ajoutée par la personne. Ses textes viennent de son auteur."""

    @property
    def key(self) -> str:
        """Son empreinte."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def description(self) -> str:
        """À quoi elle sert. Peut être vide."""
        ...

    @property
    def licence(self) -> str:
        """Sa licence. Peut être vide."""
        ...

    @property
    def allowed_on(self) -> date | None:
        """Jour où la personne l'a autorisée."""
        ...


class AnswerPartItem(Protocol):
    """Une partie de la réponse de l'IA."""

    @property
    def title(self) -> str:
        """Son titre. Peut être vide."""
        ...

    @property
    def sentences(self) -> Sequence[str]:
        """Ses phrases, déjà vérifiées."""
        ...


class MethodAnswerItem(Protocol):
    """Ce que l'IA a tiré d'une fiche avec une méthode."""

    @property
    def parts(self) -> Sequence[AnswerPartItem]:
        """Ce qui peut être montré."""
        ...

    @property
    def missing(self) -> Sequence[str]:
        """Ce que la méthode demande, et que la fiche ne dit pas."""
        ...

    @property
    def refused(self) -> Sequence[str]:
        """Raison de chaque phrase retirée."""
        ...


class MethodReadingItem(Protocol):
    """La dernière lecture demandée."""

    @property
    def method(self) -> MethodItem:
        """Méthode employée."""
        ...

    @property
    def code(self) -> str:
        """Société lue."""
        ...

    @property
    def answer(self) -> MethodAnswerItem | None:
        """Ce qu'elle a donné."""
        ...

    @property
    def problem(self) -> AiProblem | None:
        """Pourquoi elle a échoué."""
        ...


class MethodsControls(Protocol):
    """Les méthodes d'analyse."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def all(self) -> Sequence[MethodItem]:
        """Toutes les méthodes."""
        ...

    @property
    def allowed(self) -> Sequence[MethodItem]:
        """Celles que la personne a autorisées."""
        ...

    @property
    def reading(self) -> MethodReadingItem | None:
        """La dernière lecture."""
        ...

    def add(self, path: Path) -> str | None:
        """Ajoute une méthode, éteinte. Rend ce qui l'empêche, parmi `METHOD_PROBLEMS`."""
        ...

    def allow(self, key: str, granted: bool) -> None:
        """Autorise une méthode, ou lui retire cet accord."""
        ...

    def remove(self, key: str) -> None:
        """Efface une méthode."""
        ...

    def read(self, key: str, code: str, facts: Sequence[str], language: str) -> None:
        """Lit une société avec une méthode, sans bloquer."""
        ...


class SourceToolItem(Protocol):
    """Une question qu'une source sait recevoir. Ses textes viennent d'elle."""

    @property
    def name(self) -> str:
        """Son nom technique."""
        ...

    @property
    def title(self) -> str:
        """Son nom pour la personne."""
        ...

    @property
    def description(self) -> str:
        """Ce qu'il donne. Peut être vide."""
        ...

    @property
    def wants(self) -> str:
        """Comment nommer la société, parmi `plugin_card.CODE_LABELS`."""
        ...

    @property
    def allowed_on(self) -> date | None:
        """Jour où la personne l'a autorisé."""
        ...


class DataSourceItem(Protocol):
    """Une source branchée par la personne."""

    @property
    def key(self) -> str:
        """Son empreinte."""
        ...

    @property
    def name(self) -> str:
        """Son site."""
        ...

    @property
    def tools(self) -> Sequence[SourceToolItem]:
        """Ce qu'elle sait recevoir."""
        ...


class SourceReadingItem(Protocol):
    """La dernière question posée à une source."""

    @property
    def source(self) -> str:
        """Site interrogé."""
        ...

    @property
    def tool(self) -> str:
        """Ce qui lui a été demandé."""
        ...

    @property
    def sent(self) -> str:
        """Ce qui lui a été envoyé, en plus de la clé."""
        ...

    @property
    def code(self) -> str:
        """Société affichée à ce moment-là."""
        ...

    @property
    def answer(self) -> str | None:
        """Sa réponse, telle quelle."""
        ...

    @property
    def problem(self) -> str | None:
        """Pourquoi elle a échoué, parmi `SOURCE_PROBLEMS`."""
        ...


class DataSourcesControls(Protocol):
    """Les sources de données de la personne."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def all(self) -> Sequence[DataSourceItem]:
        """Toutes les sources."""
        ...

    @property
    def allowed(self) -> Sequence[tuple[DataSourceItem, SourceToolItem]]:
        """Chaque outil autorisé, avec sa source."""
        ...

    @property
    def is_connecting(self) -> bool:
        """Iris se présente à une nouvelle source."""
        ...

    @property
    def problem(self) -> str | None:
        """Pourquoi la dernière source n'a pas été branchée, parmi `SOURCE_PROBLEMS`."""
        ...

    @property
    def reading(self) -> SourceReadingItem | None:
        """La dernière question."""
        ...

    def add(self, address: str, key: str) -> None:
        """Se présente à une source, sans bloquer."""
        ...

    def allow(self, key: str, tool: str, granted: bool) -> None:
        """Autorise un outil, ou lui retire cet accord."""
        ...

    def remove(self, key: str) -> None:
        """Débranche une source, et efface sa clé."""
        ...

    def ask(self, key: str, tool: str, sent: str, code: str) -> None:
        """Pose une question sur une société, sans bloquer."""
        ...


class PluginsControls(Protocol):
    """Les trois façons d'étendre le Portfolio."""

    @property
    def claude(self) -> ClaudeControls:
        """Laisser Claude Desktop lire Iris."""
        ...

    @property
    def methods(self) -> MethodsControls:
        """Lire une société avec une méthode écrite par quelqu'un d'autre."""
        ...

    @property
    def sources(self) -> DataSourcesControls:
        """Interroger une source de données avec son propre compte."""
        ...
