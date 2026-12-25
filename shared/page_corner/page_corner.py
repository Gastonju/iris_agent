"""Une seule pastille pour toute l'app, qui s'adapte à la page affichée.

Chaque module dit ce qu'il propose sur la fenêtre au premier plan : lire, réviser, ou rien.
`PageCorner` réunit les propositions qui portent sur la même fenêtre.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum

from PySide6.QtCore import QObject, QTimer

from shared.page_corner.corner_card import (
    CardAction,
    CardContent,
    CardSection,
    CornerCard,
    Pill,
)
from shared.screen_area import ScreenBox
from shared.side_panel.side_panel import is_panel_open, panel_events

# La pastille redevient discrète si l'utilisateur n'a rien choisi.
_MENU_DURATION_MS = 12_000
_BOTH_HINT = "Iris peut t'aider à réviser ou à lire"
_BOTH_TEXT = "Je peux t'aider à réviser cette page, ou à la lire."


class Section(Enum):
    """Rubriques de la carte, dans l'ordre d'affichage. Valeurs : titres en français."""

    STUDY = "Réviser"
    READ = "Lire"


class Presence(IntEnum):
    """Place que prend une proposition, de la plus discrète à la plus visible."""

    # Un lien sur la carte d'un autre module. Seule, elle n'affiche rien.
    ON_REQUEST = 1
    PILL = 2
    # La carte s'ouvre d'elle-même, avec les autres rubriques.
    OFFER = 3
    # Question précise : rien d'autre ne s'affiche avec elle.
    QUESTION = 4


@dataclass(frozen=True)
class PageHelp:
    """Ce qu'un module propose sur une fenêtre. Textes sources en français."""

    # Numéro et titre de la fenêtre : changer d'onglet ou de fichier change la page.
    window: tuple[int, str]
    area: ScreenBox
    presence: Presence
    # Deux boutons par ligne. `ON_REQUEST` : un seul, écrit comme un lien.
    actions: tuple[CardAction, ...]
    title: str = "Besoin d'aide ?"
    text: str = ""
    # Remplace `{topic}` dans le titre et le texte.
    topic: str = ""
    # Ce que dit la pastille quand la souris s'arrête dessus.
    hint: str = ""
    # Autres choix, plus discrets.
    links: tuple[CardAction, ...] = ()
    # Fait disparaître cette proposition : « Masquer », « Pas maintenant ».
    dismiss: CardAction | None = None


class PageCorner(QObject):
    """À créer une seule fois, et à donner à chaque module."""

    def __init__(self, parent: QObject | None = None) -> None:
        """Prépare la pastille et la carte, masquées."""
        super().__init__(parent)
        self.card, self.pill = CornerCard(), Pill()
        self._helps: dict[Section, PageHelp] = {}
        # Fenêtre au premier plan, d'après la dernière proposition qui en a changé.
        self._window: tuple[int, str] | None = None
        self._menu_timer = QTimer(self)
        self._menu_timer.setSingleShot(True)
        self._menu_timer.setInterval(_MENU_DURATION_MS)
        self._menu_timer.timeout.connect(self.refresh)
        self.pill.clicked.connect(self._open_menu)
        self.card.used.connect(self._close_menu)
        # Un panneau d'Iris ouvert occupe déjà ce côté de l'écran.
        panel_events.changed.connect(self.refresh)

    def show_help(self, section: Section, page_help: PageHelp | None) -> None:
        """Remplace ce que propose un module.

        Args:
            section: Rubrique du module.
            page_help: Sa proposition, `None` s'il n'a rien à dire sur la page affichée.
        """
        previous = self._helps.pop(section, None)
        if page_help is not None:
            self._helps[section] = page_help
            if previous is None or previous.window != page_help.window:
                self._change_window(page_help.window)
        elif self._helps and not self._shown_helps():
            self._change_window(next(iter(self._helps.values())).window)
        self.refresh()

    def refresh(self) -> None:
        """Affiche la carte, la pastille ou rien."""
        helps = self._shown_helps()
        if not helps or helps[0][1].presence is Presence.ON_REQUEST or is_panel_open():
            self.card.hide()
            self.pill.hide()
            return
        area = helps[0][1].area
        content = self._card_content(helps)
        if content is None:
            self.card.hide()
            self.pill.show_in(area, _hint(helps))
        else:
            self.pill.hide()
            self.card.show_card(content, area)

    def _shown_helps(self) -> list[tuple[Section, PageHelp]]:
        """Propositions sur la fenêtre affichée, la plus visible d'abord."""
        helps = [
            (section, self._helps[section])
            for section in Section
            if section in self._helps and self._helps[section].window == self._window
        ]
        return sorted(helps, key=lambda pair: -pair[1].presence)

    def _card_content(self, helps: list[tuple[Section, PageHelp]]) -> CardContent | None:
        """Contenu de la carte, `None` si la pastille suffit."""
        first = helps[0][1]
        if first.presence is Presence.QUESTION:
            section, refusal = CardSection(first.actions), first.dismiss
            links = () if refusal is None else (refusal,)
            return CardContent(first.title, first.text, (section,), links, first.topic)
        is_offer = first.presence is Presence.OFFER
        if not is_offer and not self._menu_timer.isActive():
            return None
        visible = [pair for pair in helps if pair[1].presence is not Presence.ON_REQUEST]
        discreet = [page_help.actions[0] for _, page_help in helps[len(visible) :]]
        for _, page_help in visible:
            discreet.extend(page_help.links)
        if not is_offer:
            discreet.append(CardAction("Fermer", self._close_menu))
        is_alone = len(visible) == 1
        dismiss = first.dismiss
        if not is_offer and not is_alone:
            dismiss = CardAction("Masquer", self._dismiss_all)
        if dismiss is not None:
            discreet.append(dismiss)
        return CardContent(
            title=first.title,
            text=first.text if is_offer or is_alone else _BOTH_TEXT,
            sections=tuple(
                CardSection(page_help.actions, "" if is_alone else section.value)
                for section, page_help in visible
            ),
            links=tuple(discreet),
            topic=first.topic,
        )

    def _change_window(self, window: tuple[int, str]) -> None:
        self._window = window
        self._menu_timer.stop()

    def _open_menu(self) -> None:
        self._menu_timer.start()
        self.refresh()

    def _close_menu(self) -> None:
        self._menu_timer.stop()
        self.refresh()

    def _dismiss_all(self) -> None:
        for _, page_help in self._shown_helps():
            if page_help.dismiss is not None:
                page_help.dismiss.on_click()


def _hint(helps: list[tuple[Section, PageHelp]]) -> str:
    shown = (page_help for _, page_help in helps if page_help.presence is not Presence.ON_REQUEST)
    hints = [page_help.hint for page_help in shown]
    return hints[0] if len(hints) == 1 else _BOTH_HINT
