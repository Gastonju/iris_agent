"""Ce que les pages du Finance Tracker ont en commun : leur base, leurs listes, leurs choix."""

from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.launcher.dashboard import GAP_PX
from shared.launcher.finance_controls import FinanceControls, MonthReportItem, MonthTotalItem
from shared.launcher.finance_words import CHOICES, category_name, month_title, until_text
from shared.launcher.fit_row import FitRow
from shared.launcher.holdings_form import REFUSED, plain_number, typed_number
from shared.launcher.ideas_page import number
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_choice_button,
    make_label,
    make_paragraph,
    make_text_field,
    scroll_to,
    swap_widget,
)
from shared.table_file import SUFFIXES
from shared.ui_theme.theme import Theme

# Lignes montrées à la fois dans une longue liste.
ROWS_SHOWN = 50
# Clé d'un choix auquel la personne n'a pas encore répondu.
UNANSWERED = "?"
# Nom d'un compte ou d'une échéance.
LONGEST_NAME = 60
# Vrai aussi quand une banque est connectée : ses réponses, elles, passent par un service.
KEPT_HERE = (
    "Ce qu'Iris garde reste sur ce PC, dans un fichier que lui seul peut lire, et n'est envoyé à "
    "personne."
)
_BUTTON_GAP_PX = 8
_FIELD_PX = 37
_CATEGORY_PX = 184
# De la place pour « Septembre 2026 » : la flèche ne bouge pas d'un mois à l'autre.
_MONTH_PX = 150
# « 999999999,99 » : assez court pour être exact en `float`, et sous la limite du module.
_LONGEST_AMOUNT = 12
_AMOUNT_PX = 96
# Une référence de virement n'a pas d'espace : elle élargirait la page au lieu de passer à la ligne.
_LONG_WORD = re.compile(r"(\S{24})(?=\S)")


class MonthBar(QWidget):
    """Le mois montré, de quoi en changer, et les jours connus s'il n'est pas complet."""

    def __init__(self, theme: Theme, on_choose: Callable[[date], None]) -> None:
        """Prépare la barre, vide : `show_month` la remplit, autant de fois qu'il faut.

        Args:
            theme: Thème actif.
            on_choose: Appelé avec le premier jour du mois choisi.
        """
        super().__init__()
        self._on_choose = on_choose
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self._title = make_label("", color=theme.slate_900, size=16, bold=True)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setMinimumWidth(_MONTH_PX)
        self._days = make_paragraph("", theme.amber_dark, size=12, bold=True)
        self._before, self._after = _MonthArrow(theme, "‹"), _MonthArrow(theme, "›")
        for arrow, name in (
            (self._before, tr("Mois précédent")),
            (self._after, tr("Mois suivant")),
        ):
            arrow.setAccessibleName(name)
            arrow.setToolTip(name)
            arrow.clicked.connect(partial(self._open, arrow))
        row.addWidget(self._before)
        row.addWidget(self._title)
        row.addWidget(self._after)
        row.addWidget(self._days, 1)

    def show_month(self, months: Sequence[date], report: MonthReportItem) -> None:
        """Montre un mois.

        Args:
            months: Premier jour de chaque mois connu, dans l'ordre.
            report: Le mois à montrer, l'un d'eux.
        """
        rank = months.index(report.month)
        self._title.setText(month_title(report.month))
        self._days.setText(until_text(report.until, report.since))
        before = months[rank - 1] if rank else None
        after = months[rank + 1] if rank + 1 < len(months) else None
        for arrow, other, month in (
            (self._before, self._after, before),
            (self._after, self._before, after),
        ):
            if month is None and arrow.hasFocus():
                # Éteinte, elle passerait le clavier au premier budget, où la suite s'écrirait.
                other.setEnabled(True)
                other.setFocus()
            arrow.lead_to(month)

    def _open(self, arrow: _MonthArrow) -> None:
        if arrow.month is not None:
            self._on_choose(arrow.month)


class _MonthArrow(QPushButton):
    """Flèche vers un mois, pâle, sans bord et sans effet s'il n'y en a pas."""

    def __init__(self, theme: Theme, text: str) -> None:
        super().__init__(text)
        self.month: date | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._styles = [
            make_button(text, bg=theme.bg_card, fg=ink, border=border).styleSheet()
            for ink, border in (
                (theme.slate_400, theme.bg_card),
                (theme.slate_700, theme.slate_200),
            )
        ]

    def lead_to(self, month: date | None) -> None:
        self.month = month
        self.setEnabled(month is not None)
        self.setStyleSheet(self._styles[month is not None])


@dataclass
class MonthChoice:
    """Ce qu'on regarde, gardé d'un onglet à l'autre.

    Attributes:
        month: Premier jour du mois choisi. `None` suit le dernier mois connu, même quand un relevé
            en apporte un plus récent.
        followed: La seule catégorie suivie mois par mois, vide pour tout ce qui entre et sort.
    """

    month: date | None = None
    followed: str = ""

    def open(self, month: date, months: Sequence[date]) -> None:
        """Retient un mois. Le dernier se suit : un relevé plus récent prendra sa place.

        Args:
            month: Premier jour du mois choisi.
            months: Premier jour de chaque mois connu, dans l'ordre.
        """
        self.month = None if month == months[-1] else month


def knows_month(finance: FinanceControls, month: MonthTotalItem) -> bool:
    """Faux si ses zéros viennent d'un relevé qui manque.

    Args:
        finance: Le module.
        month: Le mois, ou son bilan.
    """
    return bool(month.income or month.spent) or not finance.report(month.month).missing


def month_to_show(finance: FinanceControls, chosen: date | None) -> date:
    """Le mois choisi, ou le dernier connu, même quand un relevé en apporte un plus récent.

    Args:
        finance: Le module, qui connaît au moins un mois.
        chosen: Premier jour du mois choisi, `None` tant que la personne n'a rien choisi.
    """
    return chosen if chosen and chosen in finance.months else finance.months[-1]


class FinancePage(QWidget):
    """Une page, remplie à nouveau quand le module change, sans toucher à ce qui est en cours."""

    def __init__(self, theme: Theme, finance: FinanceControls) -> None:
        """Prépare la page, vide : `refresh` la remplit.

        Args:
            theme: Thème actif.
            finance: Le module.
        """
        super().__init__()
        self._theme, self._finance = theme, finance
        self._layout = make_column(self)
        self._refusal = make_paragraph(tr(REFUSED), theme.red, bold=True)
        # Le formulaire ouvert : un changement du module ne l'efface jamais.
        self._form, self._body = QWidget(), QWidget()
        for widget in (self._refusal, self._form, self._body):
            self._layout.addWidget(widget)
        self._refusal.hide()
        self._form.hide()

    def refresh(self) -> None:
        """Montre ce que le module sait maintenant."""
        body = QWidget()
        column = make_column(body)
        for widget in self._content():
            column.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        """Les cartes de la page, de haut en bas."""
        raise NotImplementedError

    def _change(self, action: Callable[[], bool]) -> bool:
        """Demande un changement au module, puis montre ce qu'il en reste.

        Args:
            action: Le changement. Il rend faux si le PC a refusé.

        Returns:
            Vrai si c'est fait.
        """
        body = self._body
        is_done = action()
        self._refusal.setVisible(not is_done)
        if self._body is body:
            # Le module n'a rien changé, donc n'a prévenu personne : sans cela, un bouton montrerait
            # encore un choix qui n'a pas été gardé.
            self.refresh()
        if not is_done:
            _show_soon(self._refusal)
        return is_done

    def _open_form(self, form: FinanceForm) -> None:
        """Ouvre un formulaire en haut de la page."""
        form.closed.connect(self._close_form)
        self._form = swap_widget(self._layout, self._form, form)
        _show_soon(form)

    def _close_form(self) -> None:
        self._form = swap_widget(self._layout, self._form, QWidget())
        self._form.hide()


class FinanceForm(Card):
    """Carte à remplir, avec « Enregistrer » et « Annuler »."""

    closed = Signal()

    def __init__(self, theme: Theme, title: str) -> None:
        """Prépare la carte. Ses champs vont dans `_fields`.

        Args:
            theme: Thème actif.
            title: Ce que la personne fait ici, déjà traduit.
        """
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(self, spacing=12)
        layout.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        self._fields = QVBoxLayout()
        self._fields.setSpacing(12)
        layout.addLayout(self._fields)
        self._answer = make_paragraph("", theme.red)
        self._answer.hide()
        layout.addWidget(self._answer)
        save = make_button(tr("Enregistrer"), bg=theme.teal, fg=theme.white)
        save.clicked.connect(self._save)
        cancel = quiet_button(theme, tr("Annuler"))
        cancel.clicked.connect(lambda: self.closed.emit())
        layout.addWidget(line_up(save, cancel))

    def _save(self) -> None:
        """Vérifie les champs, puis demande au module de les garder."""
        raise NotImplementedError

    def _finish(self, is_done: bool) -> None:
        """Se ferme si le module a accepté, ou dit que le PC a refusé."""
        if is_done:
            self.closed.emit()
        else:
            self._say(tr(REFUSED))

    def _say(self, text: str) -> None:
        self._answer.setText(text)
        self._answer.show()


class PagedList(QWidget):
    """Longue liste, montrée par paquets : une ligne pas encore vue n'est pas construite."""

    def __init__(
        self,
        theme: Theme,
        items: Sequence[Hashable],
        make_row: Callable[[Any], QWidget],
        packet: int = ROWS_SHOWN,
    ) -> None:
        """Construit les premières lignes.

        Args:
            theme: Thème actif.
            items: Ce que chaque ligne montre. Deux lignes ne sont jamais égales.
            make_row: Construit la ligne d'un de ces éléments.
            packet: Nombre de lignes montrées d'abord, puis ajoutées à chaque clic.
        """
        super().__init__()
        self._items, self._make_row = items, make_row
        self._packet = self._most = packet
        self._shown: dict[Hashable, QWidget] = {}
        self._rows = make_column(self, 10)
        self._more = quiet_button(theme, "")
        self._more.clicked.connect(self._show_more)
        self._rows.addWidget(self._more, 0, Qt.AlignmentFlag.AlignLeft)
        self.show_items(items)

    def restart(self) -> None:
        """Revient au premier paquet, pour montrer tout autre chose."""
        self._most = self._packet

    def rebuild(self) -> None:
        """Refait les lignes montrées, même celles qui n'ont pas changé."""
        items = self._items
        self.show_items(())
        self.show_items(items)

    def show_items(self, items: Sequence[Hashable]) -> None:
        """Met la liste à jour. Une ligne qui n'a pas changé n'est pas refaite.

        Args:
            items: Ce que chaque ligne montre maintenant.
        """
        before, self._items, self._shown = self._shown, items, {}
        for index, item in enumerate(items[: self._most]):
            row = before.pop(item, None) or self._make_row(item)
            self._shown[item] = row
            place = self._rows.itemAt(index)
            if place is None or place.widget() is not row:
                self._rows.insertWidget(index, row)
        for row in before.values():
            _let_go(row)
            self._rows.removeWidget(row)
            row.hide()
            row.deleteLater()
        rest = len(items) - len(self._shown)
        self._more.setText(tr("Voir plus ({n})").format(n=number(rest, 0)))
        if not rest:
            _let_go(self._more)
        self._more.setVisible(rest > 0)

    def _show_more(self) -> None:
        self._most += self._packet
        self.show_items(self._items)


def _let_go(widget: QWidget) -> None:
    """Retire le focus de ce qui va disparaître : sinon Qt le donne au bouton suivant, et la page
    saute jusqu'à lui."""
    if (focused := widget.focusWidget()) is not None:
        focused.clearFocus()


def make_column(widget: QWidget, spacing: int = GAP_PX) -> QVBoxLayout:
    """Colonne sans marge, où ranger le contenu d'un élément.

    Args:
        widget: L'élément.
        spacing: Pixels entre deux lignes.
    """
    column = QVBoxLayout(widget)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(spacing)
    return column


def quiet_button(theme: Theme, text: str) -> QPushButton:
    """Bouton d'une action secondaire.

    Args:
        theme: Thème actif.
        text: Son texte, déjà traduit.
    """
    return make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)


def line_up(*widgets: QWidget) -> QWidget:
    """Range des boutons ou des champs à gauche, sur plusieurs lignes si la place manque.

    Args:
        *widgets: De gauche à droite.
    """
    line = QWidget()
    row = FitRow(_BUTTON_GAP_PX, [0] * len(widgets))
    line.setLayout(row)
    for widget in widgets:
        # Seul sur sa ligne, il en prendrait toute la largeur : le vide autour s'étire à sa place.
        box = QWidget()
        place = QHBoxLayout(box)
        place.setContentsMargins(0, 0, 0, 0)
        place.addWidget(widget)
        place.addStretch(1)
        row.addWidget(box)
    return line


def make_titled(theme: Theme, title: str, field: QWidget) -> QWidget:
    """Champ ou bouton d'un formulaire, avec son titre au-dessus.

    Args:
        theme: Thème actif.
        title: Son titre, déjà traduit.
        field: Le champ.
    """
    box = QWidget()
    column = make_column(box, 4)
    column.addWidget(make_label(title, color=theme.slate_600, size=11, bold=True))
    # Champs et boutons d'une même ligne ont la même hauteur.
    field.setMinimumHeight(_FIELD_PX)
    column.addWidget(field)
    column.addStretch(1)
    return box


def make_entry(
    theme: Theme, title: str, detail: str = "", amount: str = "", actions: Iterable[QWidget] = ()
) -> QWidget:
    """Ligne d'une liste : un nom et son détail à gauche, un montant et des boutons à droite.

    Args:
        theme: Thème actif.
        title: Le nom, ou le libellé écrit par la banque.
        detail: Ce qui se lit en dessous.
        amount: Montant, déjà écrit.
        actions: Boutons, de gauche à droite.
    """
    entry = QWidget()
    row = QHBoxLayout(entry)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(make_paragraph(breakable(title), theme.slate_900, bold=True))
    if detail:
        texts.addWidget(make_paragraph(breakable(detail), theme.slate_600, size=12))
    row.addLayout(texts, 1)
    middle = Qt.AlignmentFlag.AlignVCenter
    if amount:
        row.addWidget(make_label(amount, color=theme.slate_900, size=13, bold=True), 0, middle)
    for action in actions:
        row.addWidget(action, 0, middle)
    return entry


def make_question_button(
    theme: Theme,
    choices: Mapping[str, str],
    chosen: str,
    name: str,
    on_choose: Callable[[str], None],
) -> QPushButton:
    """Bouton de choix qui dit « Choisir » tant que la personne n'a pas répondu.

    Args:
        theme: Thème actif.
        choices: Texte de chaque réponse, déjà traduit.
        chosen: La réponse, `UNANSWERED` s'il n'y en a pas encore.
        name: Ce qui est demandé, déjà traduit : lu par un lecteur d'écran.
        on_choose: Appelé avec la réponse.
    """
    button = make_choice_button(theme, {UNANSWERED: tr("Choisir"), **choices}, chosen, on_choose)
    menu = button.findChild(QMenu)
    if menu is not None:
        # « Choisir » se montre sur le bouton, mais n'est pas une réponse.
        menu.actions()[0].setVisible(False)
    button.setAccessibleName(name)
    return button


def make_category_button(
    theme: Theme, category: str, label: str, on_choose: Callable[[str], None]
) -> QPushButton:
    """Bouton qui montre une catégorie et en propose une autre.

    Args:
        theme: Thème actif.
        category: La catégorie actuelle.
        label: Libellé de l'opération, pour un lecteur d'écran.
        on_choose: Appelé avec la nouvelle catégorie.
    """
    names = {code: category_name(code) for code in CHOICES}
    name = tr("Catégorie de {label}").format(label=label)
    known = category if category in names else UNANSWERED
    button = make_question_button(theme, names, known, name, on_choose)
    # Tous de la même largeur : les montants d'une liste restent alignés.
    button.setFixedWidth(_CATEGORY_PX)
    return button


def make_amount_field(theme: Theme, amount: Decimal | None, name: str) -> QLineEdit:
    """Champ où taper un montant.

    Args:
        theme: Thème actif.
        amount: Celui qui est déjà connu.
        name: Ce qu'il est, déjà traduit : lu par un lecteur d'écran.
    """
    field = make_text_field(theme, _LONGEST_AMOUNT)
    field.setFixedWidth(_AMOUNT_PX)
    field.setAlignment(Qt.AlignmentFlag.AlignRight)
    field.setText(plain_number(None if amount is None else float(amount)))
    field.setAccessibleName(name)
    return field


def typed_amount(text: str) -> Decimal | None:
    """Montant tapé, exact. `None` s'il est illisible, nul, négatif ou plus fin qu'un centime.

    « 1,234 » est refusé : il vaut 1 234 dans un pays, et un peu plus de 1 dans un autre.

    Args:
        text: Ce que la personne a tapé.
    """
    value = typed_number(text)
    if value is None:
        return None
    amount = Decimal(str(value))
    return amount if amount > 0 and amount == round(amount, 2) else None


def breakable(text: str) -> str:
    """Texte dont les mots très longs peuvent passer à la ligne.

    Args:
        text: Un libellé de banque, ou un nom choisi par la personne.
    """
    return _LONG_WORD.sub("\\1\u200b", text)


def label_text(label: str) -> str:
    """Libellé à montrer : une banque n'en donne pas toujours un.

    Args:
        label: Celui de l'opération, vide si elle n'en a pas.
    """
    return label or tr("Sans libellé")


def button_name(name: str) -> str:
    """Nom choisi par la personne, tel qu'il faut l'écrire sur un bouton pour qu'il s'y lise.

    Qt y cache un « & » seul, et fait un raccourci clavier de la lettre suivante.

    Args:
        name: Le nom.
    """
    return name.replace("&", "&&")


def build_no_operation_card(theme: Theme, finance: FinanceControls) -> QWidget:
    """Carte d'un compte sans aucune opération.

    Args:
        theme: Thème actif.
        finance: Le module.
    """
    button = import_button(theme, finance)
    text = tr("Importe un relevé de ta banque pour voir où part ton argent.")
    return build_message_card(theme, tr("Aucune opération pour l'instant"), text, button)


def import_button(theme: Theme, finance: FinanceControls) -> QPushButton:
    """Bouton « Importer un relevé ».

    Args:
        theme: Thème actif.
        finance: Le module.
    """
    button = make_button(tr("Importer un relevé"), bg=theme.teal, fg=theme.white)
    button.clicked.connect(lambda: choose_statement(button, finance))
    return button


def choose_statement(parent: QWidget, finance: FinanceControls) -> None:
    """Demande quel fichier lire, puis le donne au module.

    Args:
        parent: Élément de la fenêtre d'Iris qui le demande.
        finance: Le module.
    """
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    kinds = " ".join(f"*{suffix}" for suffix in SUFFIXES)
    name, _filter = QFileDialog.getOpenFileName(
        parent.window(), tr("Importer un relevé"), folder, f"{tr('Relevé')} ({kinds})"
    )
    if name:
        finance.read_file(Path(name))


def _show_soon(widget: QWidget) -> None:
    """Fait défiler jusqu'à un élément qui vient d'apparaître, une fois sa place connue."""
    QTimer.singleShot(0, widget, lambda: scroll_to(widget))
