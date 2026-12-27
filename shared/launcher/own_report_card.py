"""Carte pour ouvrir soi-même le rapport annuel d'une société dont Iris n'a pas les comptes.

Toute société cotée en Europe le publie dans un fichier que les programmes savent lire. Il est lu
sur ce PC, et n'en sort pas.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.company_controls import OwnReportsControls
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_paragraph,
)
from shared.ui_theme.theme import Theme

OTHER_COMPANY = "other_company"
# Pourquoi un rapport n'a pas été gardé (textes sources, à traduire avec `tr()`).
REPORT_PROBLEMS = {
    "unreadable": (
        "Iris n'a pas trouvé de comptes dans ce fichier. Il lui faut le fichier officiel, souvent "
        "un .zip, pas le PDF ni un aperçu."
    ),
    "incoherent": ("Les chiffres de ce fichier se contredisent : Iris préfère ne pas s'en servir."),
    OTHER_COMPANY: (
        "Le numéro officiel écrit dans ce fichier n'est pas celui de cette société. C'est "
        "peut-être le rapport d'une autre, ou celui d'une filiale. Il arrive aussi qu'une société "
        "se trompe de numéro : regarde le nom sur la première page."
    ),
    "not_saved": "Iris n'a pas pu enregistrer ces comptes sur ce PC.",
}


class OwnReportCard(QWidget):
    """Ce qui a été ouvert pour une société, et de quoi en ouvrir un autre."""

    def __init__(self, theme: Theme, reports: OwnReportsControls, isin: str, name: str) -> None:
        """Construit la carte. La page la refait quand quelque chose change.

        Args:
            theme: Thème actif.
            reports: Les rapports ouverts par la personne.
            isin: Code de l'action.
            name: Nom de la société.
        """
        super().__init__()
        self._theme, self._reports, self._isin, self._name = theme, reports, isin, name
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        outer.addWidget(card)
        layout = fill_card(card)
        years = reports.years(isin)
        title = tr("Son rapport annuel, ouvert par toi") if years else tr("Ouvrir ses comptes")
        layout.addWidget(make_label(title, color=theme.slate_900, size=15, bold=True))
        if years:
            read = tr("Exercices lus : {years}.").format(
                years=", ".join(str(end.year) for end in years)
            )
            more = tr(
                "Un rapport plus récent met la fiche à jour. Celui de l'année d'avant lui ajoute "
                "une année."
            )
            layout.addWidget(make_paragraph(f"{read} {more}", theme.slate_700))
        else:
            self._explain(layout)
        problem = reports.problem(isin)
        if problem is not None:
            layout.addWidget(make_paragraph(tr(REPORT_PROBLEMS[problem]), theme.red))
        if reports.is_reading(isin):
            layout.addWidget(make_paragraph(tr("Iris lit le rapport…"), theme.slate_600))
        else:
            layout.addLayout(self._buttons(bool(years), problem == OTHER_COMPANY))

    def _explain(self, layout: QVBoxLayout) -> None:
        for text in (
            tr(
                "Iris n'a pas les comptes de cette société : aucune source gratuite ne lui permet "
                "de les partager. Mais une société cotée en Europe doit publier son rapport annuel "
                "dans un fichier que les programmes savent lire."
            ),
            tr(
                "Sur son site, cherche « ESEF » ou « XHTML » près du rapport annuel, télécharge le "
                "fichier (.zip, .xbri ou .xhtml), puis ouvre-le ici. Il reste sur ce PC."
            ),
        ):
            layout.addWidget(make_paragraph(text, self._theme.slate_700))

    def _buttons(self, has_years: bool, is_doubtful: bool) -> QHBoxLayout:
        theme, row = self._theme, QHBoxLayout()
        row.setSpacing(8)
        plain = {"bg": theme.bg_card, "fg": theme.slate_700, "border": theme.slate_200}
        if is_doubtful:
            keep = make_button(tr("C'est la bonne société : le garder"), **plain)
            keep.clicked.connect(lambda: self._reports.add_doubtful())
            row.addWidget(keep)
        if has_years:
            choose = make_button(tr("Ouvrir un autre rapport"), **plain)
            forget = make_button(tr("Retirer"), **plain)
            forget.clicked.connect(lambda: self._reports.remove(self._isin))
        else:
            choose = make_button(tr("Ouvrir son rapport annuel"), bg=theme.teal, fg=theme.white)
            forget = None
        choose.clicked.connect(lambda: self._choose())
        row.addWidget(choose)
        if forget is not None:
            row.addWidget(forget)
        row.addStretch(1)
        return row

    def _choose(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            tr("Ouvrir son rapport annuel"),
            "",
            tr("Rapports officiels (*.zip *.xbri *.xhtml *.html)"),
        )
        if chosen:
            self._reports.add(self._isin, self._name, Path(chosen))
