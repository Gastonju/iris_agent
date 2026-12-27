"""Pourquoi la personne a un titre : de quoi l'écrire, le relire, et voir ce qui s'est passé depuis.

Iris montre des faits à côté de ce qu'elle a écrit, et ne dit jamais si sa raison était bonne.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.company_texts import CompanyTexts
from shared.launcher.holdings_controls import FollowedNoteItem, HoldingsControls, LineItem
from shared.launcher.ideas_page import percent
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
)
from shared.ui_theme.theme import Theme

LONGEST_NOTE = 200
_COLUMN_PX = 120
_WITHOUT_REASON = 3  # titres sans raison montrés d'abord
_REFUSED = "Iris n'a pas pu l'enregistrer : le coffre à mots de passe de ce PC ne répond pas."


class NoteForm(QWidget):
    """Carte où écrire pourquoi on a un titre, et ce qui ferait changer d'avis."""

    closed = Signal()

    def __init__(self, theme: Theme, holdings: HoldingsControls, isin: str, name: str) -> None:
        """Construit la carte, avec ce qui est déjà écrit.

        Args:
            theme: Thème actif.
            holdings: Le portefeuille.
            isin: Code du titre.
            name: Son nom.
        """
        super().__init__()
        self._holdings, self._isin = holdings, isin
        known = holdings.notes.find(isin)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        outer.addWidget(card)
        layout = fill_card(card, spacing=8)
        title = tr("Pourquoi tu as {name}").format(name=name)
        layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
        text = tr(
            "Une phrase suffit. Écrite maintenant, elle te dira plus tard si ta raison tenait, "
            "sans que ta mémoire l'arrange. Elle est chiffrée sur ce PC : aucune IA ne la lit."
        )
        layout.addWidget(make_paragraph(text, theme.slate_600))
        self._why = make_text_field(theme, LONGEST_NOTE)
        self._doubt = make_text_field(theme, LONGEST_NOTE)
        for field, label, example, written in (
            (
                self._why,
                tr("Pourquoi je l'ai"),
                tr("Exemple : ses ventes grandissent plus vite que celles de ses concurrents."),
                known.why if known else "",
            ),
            (
                self._doubt,
                tr("Ce qui me ferait changer d'avis"),
                tr("Exemple : si ses ventes ralentissent deux trimestres de suite."),
                known.doubt if known else "",
            ),
        ):
            layout.addWidget(make_label(label, color=theme.slate_700, size=13, bold=True))
            field.setText(written)
            field.setPlaceholderText(example)
            field.setAccessibleName(label)
            field.returnPressed.connect(self._save)
            layout.addWidget(field)
        self._answer = make_paragraph("", theme.red)
        self._answer.hide()
        layout.addWidget(self._answer)
        row = QHBoxLayout()
        row.setSpacing(8)
        plain = {"bg": theme.bg_card, "fg": theme.slate_700, "border": theme.slate_200}
        save = make_button(tr("Enregistrer"), bg=theme.teal, fg=theme.white)
        save.clicked.connect(self._save)
        cancel = make_button(tr("Annuler"), **plain)
        cancel.clicked.connect(lambda: self.closed.emit())
        buttons = [save, cancel]
        if known:
            erase = make_button(tr("Effacer"), **plain)
            erase.clicked.connect(self._erase)
            buttons.append(erase)
        for button in buttons:
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self.setFocusProxy(self._why)

    def _save(self) -> None:
        self._write(self._why.text(), self._doubt.text())

    def _erase(self) -> None:
        self._write("", "")

    def _write(self, why: str, doubt: str) -> None:
        if self._holdings.notes.write(self._isin, why, doubt):
            self.closed.emit()
            return
        self._answer.setText(tr(_REFUSED))
        self._answer.show()


def build_notes_card(
    theme: Theme,
    holdings: HoldingsControls,
    lines: Sequence[LineItem],
    on_write: Callable[[LineItem], None] | None,
    on_all: Callable[[], None] | None,
) -> QWidget:
    """Toutes les raisons du portefeuille, puis les titres qui n'en ont pas.

    Args:
        theme: Thème actif.
        holdings: Le portefeuille.
        lines: Ses titres.
        on_write: Appelé avec le titre dont écrire la raison ; `None` si une autre carte est déjà en
            train d'être remplie.
        on_all: Appelé pour voir aussi les autres titres sans raison ; `None` pour tous les montrer.
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = fill_card(card)
    layout.addWidget(make_paragraph(tr("Pourquoi tu les as"), theme.slate_900, size=15, bold=True))
    about = tr(
        "Écris ta raison, et ce qui te ferait changer d'avis. Iris te montrera ce qui s'est passé "
        "depuis, sans dire si tu avais raison."
    )
    layout.addWidget(make_paragraph(about, theme.slate_600))
    if holdings.notes.is_unreadable:
        text = tr(
            "Iris n'arrive pas à ouvrir ce que tu avais écrit : un autre programme tient le "
            "fichier, ou sa clé manque. Si tu écris une nouvelle raison et qu'il ne s'ouvre "
            "toujours pas, il est mis de côté, pas effacé."
        )
        layout.addWidget(make_paragraph(text, theme.amber_dark))
        again = _plain_button(theme, tr("Réessayer"))
        again.clicked.connect(holdings.notes.open)
        layout.addWidget(again, 0, Qt.AlignmentFlag.AlignLeft)
    notes = [(line, holdings.follow(line.isin)) for line in lines]
    without = [(line, followed) for line, followed in notes if followed is None]
    hidden = 0 if on_all is None else max(0, len(without) - _WITHOUT_REASON)
    written = [(line, followed) for line, followed in notes if followed is not None]
    for line, followed in [*written, *without[: len(without) - hidden]]:
        layout.addWidget(make_line(theme))
        row = QHBoxLayout()
        row.setSpacing(8)
        name = make_paragraph(line.name, theme.slate_900, size=14, bold=followed is not None)
        row.addWidget(name, 1)
        write = _plain_button(theme, tr("Modifier") if followed else tr("Écrire pourquoi"))
        write.setAccessibleName(f"{write.text()} : {line.name}")
        write.setEnabled(on_write is not None)
        if on_write is not None:
            write.clicked.connect(lambda _=False, line=line: on_write(line))
        if followed is not None and followed.is_stale:
            row.addWidget(_confirm_button(theme, holdings, followed), 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(write, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        if followed is not None:
            _add_note(layout, theme, followed)
    if hidden and on_all is not None:
        more = _plain_button(theme, tr("Voir les {n} titres").format(n=len(lines)))
        more.clicked.connect(on_all)
        layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
    return card


def build_company_note(
    theme: Theme, holdings: HoldingsControls, followed: FollowedNoteItem, texts: CompanyTexts
) -> QWidget:
    """Ce que la personne avait écrit d'une société, à côté de ses comptes d'alors et d'aujourd'hui.

    Args:
        theme: Thème actif.
        holdings: Le portefeuille.
        followed: Sa raison.
        texts: La fiche, avec ce que ses comptes disaient ce jour-là.
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = fill_card(card)
    title = tr("Ta raison de l'avoir")
    layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
    _add_note(layout, theme, followed)
    rows, period = texts.since()
    layout.addWidget(make_paragraph(period, theme.slate_600, size=12))
    if rows:
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        for column, head in enumerate((tr("Ce jour-là"), tr("Aujourd'hui")), start=1):
            grid.setColumnMinimumWidth(column, _COLUMN_PX)
            label = make_label(head, color=theme.slate_500, size=11)
            grid.addWidget(label, 0, column, Qt.AlignmentFlag.AlignRight)
        for index, (name, then, now) in enumerate(rows, start=1):
            grid.addWidget(make_paragraph(name, theme.slate_900), index, 0)
            for column, text in enumerate((then, now), start=1):
                label = make_label(text, color=theme.slate_900, size=13, bold=column == 2)
                grid.addWidget(label, index, column, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(grid)
    judge = tr("Iris ne dit pas si ta raison tient encore : ces chiffres sont là pour t'aider.")
    layout.addWidget(make_paragraph(judge, theme.slate_500, size=11))
    if followed.is_stale:
        layout.addWidget(_confirm_button(theme, holdings, followed), 0, Qt.AlignmentFlag.AlignLeft)
    return card


def _add_note(layout: QVBoxLayout, theme: Theme, followed: FollowedNoteItem) -> None:
    note = followed.note
    if note.why:
        layout.addWidget(make_paragraph(tr("« {text} »").format(text=note.why), theme.slate_900))
    if note.doubt:
        text = tr("Ce qui te ferait changer d'avis : « {text} »").format(text=note.doubt)
        layout.addWidget(make_paragraph(text, theme.slate_700))
    layout.addWidget(make_paragraph(_since(followed), theme.slate_600, size=12))
    if followed.is_stale:
        text = tr("Relue pour la dernière fois le {day}. Est-ce toujours vrai ?")
        day = long_date(note.checked_on)
        layout.addWidget(make_paragraph(text.format(day=day), theme.amber_dark, size=12))


def _since(followed: FollowedNoteItem) -> str:
    """Ce que le cours a fait depuis, ou pourquoi Iris ne le dit pas."""
    written = tr("Écrit le {day}.").format(day=long_date(followed.note.written_on))
    if followed.own is None:
        return f"{written} {tr('Trop tôt, ou pas de cours, pour dire ce que le titre a fait.')}"
    own = percent(followed.own, signed=True, decimals=1)
    if followed.world is None:
        return f"{written} {tr('Depuis, son cours : {own}.').format(own=own)}"
    text = tr(
        "Depuis, son cours : {own}, contre {world} pour un fonds Monde. Le fonds garde ses "
        "dividendes, ceux de ton titre ne sont pas comptés : c'est un peu sévère avec lui."
    )
    world = percent(followed.world, signed=True, decimals=1)
    return f"{written} {text.format(own=own, world=world)}"


def _confirm_button(
    theme: Theme, holdings: HoldingsControls, followed: FollowedNoteItem
) -> QPushButton:
    button = _plain_button(theme, tr("Toujours vrai"))
    button.setToolTip(tr("Retient que tu l'as relue aujourd'hui"))
    button.clicked.connect(lambda: holdings.notes.confirm(followed.note.isin))
    return button


def _plain_button(theme: Theme, text: str) -> QPushButton:
    return make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
