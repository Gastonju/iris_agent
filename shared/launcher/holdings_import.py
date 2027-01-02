"""Relevé d'un courtier lu par Iris : la personne vérifie chaque ligne avant de l'enregistrer."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.holdings_controls import FoundLineItem, StatementItem
from shared.launcher.holdings_form import IMPOSSIBLE, REFUSED, PurchaseFields
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.widgets import (
    Card,
    ToggleSwitch,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
)
from shared.ui_theme.theme import Theme

# Pourquoi un fichier ne donne rien (textes sources en français, à traduire avec `tr()`).
PROBLEM_TEXTS = {
    "unsupported": (
        "Iris lit les fichiers CSV, Excel (.xlsx) et PDF. Dans Excel, « Enregistrer sous » "
        "transforme un ancien fichier .xls en .xlsx."
    ),
    "too_big": "Ce fichier est trop gros pour être un relevé.",
    "too_long": (
        "Ce fichier est trop long pour être lu en entier, et une vente oubliée fausserait tout. "
        "Exporte une période plus courte, ou la liste de ce que tu détiens."
    ),
    "protected": "Ce fichier est protégé par un mot de passe. Enregistre-le sans, puis réessaie.",
    "unreadable": "Ce fichier est abîmé, ou son contenu n'est pas celui d'un relevé.",
    "no_reader": "Il manque à Iris la pièce qui lit les PDF. Réinstalle Iris, ou choisis un "
    "fichier CSV ou Excel.",
    "nothing_found": (
        "Aucun code ISIN dans ce fichier. Sans lui, Iris ne peut pas savoir de quels titres il "
        "s'agit. Choisis un autre export chez ton courtier, ou ajoute tes achats à la main."
    ),
}
# Ce qu'il faut vérifier sur une ligne, et pourquoi.
DOUBT_TEXTS = {
    "today_price": (
        "Ce prix est peut-être le cours du jour, pas celui que tu as payé : vérifie-le."
    ),
    "two_readings": (
        "Un nombre de cette ligne se lit de deux façons : « 1,234 » vaut 1 234 dans un pays, et un "
        "peu plus de 1 dans un autre. Vérifie la quantité et le prix."
    ),
    "other_amount": (
        "La quantité fois le cours ne donne pas le montant écrit à côté : vérifie ces nombres."
    ),
    "day_or_month": (
        "Le relevé ne dit pas si cette date commence par le jour ou par le mois : vérifie-la."
    ),
    "moved": (
        "Le relevé montre aussi un transfert, une division ou des actions gratuites pour ce "
        "titre : vérifie la quantité et le prix payé."
    ),
    "maybe_sold": (
        "Le relevé montre une date ou un prix de vente : tu as peut-être déjà revendu ce titre."
    ),
    "not_confirmed": (
        "Le relevé ne dit pas clairement si un ordre a été exécuté en entier : vérifie la quantité."
    ),
    "twice": (
        "Ce titre est dans plusieurs tableaux du relevé : vérifie qu'il n'est pas compté deux fois."
    ),
}
# Nature donnée à un titre absent de la liste officielle : Iris n'en a pas de cours non plus.
_UNKNOWN_KIND = "share"


@dataclass(frozen=True)
class _Row:
    """Une ligne du relevé, et ce que la personne en décide."""

    isin: str
    name: str
    kind: str
    is_kept: ToggleSwitch
    fields: PurchaseFields


class StatementReview(QWidget):
    """Carte avec toutes les lignes lues, à cocher et à corriger."""

    closed = Signal()

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, statement: StatementItem
    ) -> None:
        """Construit la carte. Une ligne douteuse n'est pas cochée.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            statement: Ce qui a été lu.
        """
        super().__init__()
        self._theme, self._portfolio = theme, portfolio
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        outer.addWidget(card)
        layout = fill_card(card, spacing=12)
        title = tr("Vérifie ce qu'Iris a lu")
        layout.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        for text in _summary(statement):
            layout.addWidget(make_paragraph(text, theme.slate_600))
        self._rows = []
        for line in statement.lines:
            layout.addWidget(make_line(theme))
            self._rows.append(self._add_line(layout, line))
        self._answer = make_paragraph("", theme.red)
        self._answer.hide()
        layout.addWidget(self._answer)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        if self._rows:
            save = make_button(tr("Enregistrer les lignes cochées"), bg=theme.teal, fg=theme.white)
            save.clicked.connect(self._save)
            buttons.addWidget(save)
        cancel = make_button(
            tr("Annuler"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        cancel.clicked.connect(lambda: self.closed.emit())
        buttons.addWidget(cancel)
        buttons.addStretch(1)
        layout.addLayout(buttons)

    def _add_line(self, layout: QVBoxLayout, line: FoundLineItem) -> _Row:
        theme = self._theme
        known = self._portfolio.securities.find(line.isin).securities
        security = known[0] if known and known[0].isin == line.isin else None
        name = security.name if security else line.name or line.isin
        is_complete = line.is_sure and line.currency is not None
        switch = ToggleSwitch(
            is_complete, on_color=theme.teal, off_color=theme.slate_200, knob_color=theme.white
        )
        switch.setAccessibleName(tr("Garder {name}").format(name=name))
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(switch)
        top.addWidget(make_paragraph(f"{name} · {line.isin}", theme.slate_900, bold=True), 1)
        layout.addLayout(top)
        fields = PurchaseFields(
            theme,
            self._portfolio,
            quantity=line.quantity,
            price=line.price,
            currency=line.currency,
            day=line.day,
        )
        layout.addWidget(fields)
        for warning in _warnings(line, is_listed=security is not None):
            layout.addWidget(make_paragraph(warning, theme.amber_dark, size=12))
        kind = str(security.kind) if security else _UNKNOWN_KIND
        return _Row(line.isin, name, kind, switch, fields)

    def _save(self) -> None:
        kept = [row for row in self._rows if row.is_kept.isChecked()]
        try:
            purchases = [
                row.fields.purchase(self._portfolio, row.isin, row.name, row.kind) for row in kept
            ]
        except ValueError:
            self._say(tr(IMPOSSIBLE))
            return
        if not purchases:
            self._say(tr("Coche au moins une ligne."))
        elif self._portfolio.holdings.add(purchases):
            self.closed.emit()
        else:
            self._say(tr(REFUSED))

    def _say(self, text: str) -> None:
        self._answer.setText(text)
        self._answer.show()


def _summary(statement: StatementItem) -> list[str]:
    texts = []
    if statement.lines:
        texts.append(
            tr(
                "Rien n'est encore enregistré. Compare chaque ligne avec ton relevé, corrige ce "
                "qui ne va pas, et ne coche que ce qui est juste."
            )
        )
    if statement.sold:
        texts.append(
            tr("Titres entièrement revendus, laissés de côté : {n}.").format(n=statement.sold)
        )
    if statement.cancelled:
        texts.append(
            tr("Opérations annulées ou pas encore faites, laissées de côté : {n}.").format(
                n=statement.cancelled
            )
        )
    if statement.unclear:
        texts.append(
            tr(
                "Laissés de côté, car le relevé montre plus de ventes que d'achats : {codes}. Il "
                "lui manque sans doute les années d'avant."
            ).format(codes=", ".join(statement.unclear))
        )
    return texts


def _warnings(line: FoundLineItem, *, is_listed: bool) -> list[str]:
    texts = []
    if line.quantity is None or line.price is None:
        texts.append(tr("Iris n'a pas retrouvé tous les nombres : complète-les."))
    texts += [tr(DOUBT_TEXTS[doubt]) for doubt in line.doubts]
    if line.currency is None:
        texts.append(tr("Le relevé ne dit pas en quelle devise : vérifie-la."))
    if not is_listed:
        texts.append(
            tr("Titre absent de la liste d'Iris : il sera gardé, mais sans cours ni valeur.")
        )
    return texts
