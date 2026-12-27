"""Fiche d'une société : ce qu'elle gagne, ce qui change, ce qui est à vérifier, et ses semblables.

Rien n'y est jugé bon à acheter ou à vendre. Un chiffre approché porte un signe « ≈ » et sa raison ;
un chiffre absent est un tiret, avec ce qui manque.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from html import escape
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.launcher.company_brief import write_company_brief
from shared.launcher.company_controls import CompaniesControls, CompanySheetItem
from shared.launcher.company_report import save_report
from shared.launcher.company_texts import (
    CATEGORY_LABELS,
    ChangeTexts,
    CompanyTexts,
    FigureTexts,
)
from shared.launcher.holdings_controls import HoldingsControls
from shared.launcher.note_card import build_company_note
from shared.launcher.plugin_card import build_plugin_cards
from shared.launcher.plugins_controls import PluginsControls
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_chip,
    make_label,
    make_line,
    make_paragraph,
    make_rich_text,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_COLUMN_PX = 104
_NOT_IN_A_FILE_NAME = re.compile(r"[^\w .-]+")


class CompanyPage(QWidget):
    """Une fiche, préparée à l'ouverture de la page."""

    def __init__(
        self,
        theme: Theme,
        companies: CompaniesControls,
        code: str,
        on_back: Callable[[], None],
        on_prices: Callable[[], None] | None = None,
        plugins: PluginsControls | None = None,
        holdings: HoldingsControls | None = None,
    ) -> None:
        """Construit la page, et demande la fiche au module.

        Args:
            theme: Thème actif.
            companies: Les sociétés connues.
            code: Celle à montrer.
            on_back: Appelé pour revenir à la page d'avant.
            on_prices: Appelé pour voir le cours de son action, `None` si Iris ne le suit pas.
            plugins: Ce que la personne a branché.
            holdings: Son portefeuille, pour lui rappeler pourquoi elle a cette action.
        """
        super().__init__()
        self._theme, self._companies, self._code = theme, companies, code
        self._on_prices, self._plugins, self._holdings = on_prices, plugins, holdings
        self._category = next(iter(CATEGORY_LABELS))
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(14)
        back = make_button(
            tr("← Retour"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        back.clicked.connect(on_back)
        self._layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        companies.changed.connect(self._show)
        if holdings is not None:
            holdings.notes.changed.connect(self._show)
        companies.show(code)
        self._show()

    def _show(self) -> None:
        """Remplace tout ce qui est sous le bouton de retour."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        sheet = self._companies.sheet
        if sheet is None or sheet.code != self._code or sheet.status is ModuleStatus.STARTING:
            return [
                build_message_card(
                    self._theme,
                    tr("Iris prépare la fiche…"),
                    tr("Elle lit les comptes de la société et de toutes celles du même métier."),
                )
            ]
        if sheet.status is not ModuleStatus.RUNNING:
            return [self._no_sheet()]
        try:
            texts = CompanyTexts(sheet.document)
        except ValueError:
            return [
                build_message_card(
                    self._theme,
                    tr("Fiche illisible"),
                    tr("Elle est écrite pour une version plus récente d'Iris. Mets Iris à jour."),
                )
            ]
        return [
            self._header(texts, sheet),
            *self._note(sheet),
            self._angles(texts),
            self._price_story(texts),
            *self._insiders(texts),
            self._both_changes(texts),
            self._warnings(texts),
            self._years(texts),
            self._all_figures(texts),
            *self._plugin_card(texts, sheet),
            self._small_print(texts, sheet),
        ]

    def _note(self, sheet: CompanySheetItem) -> list[QWidget]:
        """Ce que la personne a écrit de cette société. Ni le PDF ni l'IA ne le reçoivent."""
        followed = self._holdings.follow(self._code) if self._holdings else None
        if self._holdings is None or followed is None:
            return []
        earlier = self._companies.look_back(followed.note.written_on)
        texts = CompanyTexts(sheet.document, earlier)
        return [build_company_note(self._theme, self._holdings, followed, texts)]

    def _no_sheet(self) -> QWidget:
        button = make_button(tr("Réessayer"), bg=self._theme.teal, fg=self._theme.white)
        button.clicked.connect(lambda: self._companies.show(self._code))
        return build_message_card(
            self._theme,
            tr("Pas de fiche pour l'instant"),
            tr(
                "Les comptes ne sont pas arrivés, ou aucun exercice complet n'est encore publié. "
                "Vérifie que ton ordinateur est connecté à Internet, puis réessaie."
            ),
            button,
        )

    # ─── Qui elle est ─────────────────────────────────────────────────────────

    def _header(self, texts: CompanyTexts, sheet: CompanySheetItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=12)
        top = QHBoxLayout()
        top.setSpacing(16)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(make_paragraph(texts.name, theme.slate_900, size=19, bold=True))
        names.addWidget(make_paragraph(texts.subtitle, theme.slate_600))
        top.addLayout(names, 1)
        if self._on_prices is not None:
            prices = make_button(
                tr("Voir son cours"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
            )
            prices.clicked.connect(self._on_prices)
            top.addWidget(prices, 0, Qt.AlignmentFlag.AlignTop)
        save = make_button(tr("Enregistrer en PDF"), bg=theme.teal, fg=theme.white)
        save.clicked.connect(lambda: self._save(texts, sheet.notices, save))
        top.addWidget(save, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        facts = QHBoxLayout()
        facts.setSpacing(24)
        for title, value, note in texts.facts():
            facts.addLayout(self._fact(title, value, note), 1)
        layout.addLayout(facts)
        layout.addWidget(make_line(theme))
        period = escape(texts.period)
        if texts.report:
            period += (
                f' <a href="{escape(texts.report)}" style="color: {theme.teal}">'
                f"{escape(tr('Voir le rapport officiel'))}</a>"
            )
        layout.addWidget(make_rich_text(period, theme.slate_600, size=12))
        return card

    def _fact(self, title: str, value: str, note: str) -> QVBoxLayout:
        theme, column = self._theme, QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(make_label(title, color=theme.slate_500, size=12))
        column.addWidget(make_paragraph(value, theme.slate_900, size=17, bold=True))
        column.addWidget(make_paragraph(note, theme.slate_500, size=11))
        column.addStretch(1)
        return column

    def _save(self, texts: CompanyTexts, notices: Sequence[str], button: QPushButton) -> None:
        """Demande où l'enregistrer : Iris n'écrit jamais un document sans qu'on le lui demande."""
        name = _NOT_IN_A_FILE_NAME.sub(" ", texts.name).strip(" .") or "Iris"
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        chosen, _ = QFileDialog.getSaveFileName(
            self, tr("Enregistrer en PDF"), str(Path(folder) / f"{name}.pdf"), "PDF (*.pdf)"
        )
        if not chosen:
            return
        is_saved = save_report(texts, notices, Path(chosen))
        button.setText(tr("Enregistré") if is_saved else tr("Impossible d'écrire ce fichier"))

    # ─── Tableaux ─────────────────────────────────────────────────────────────

    def _card(self, title: str, explanation: str = "") -> tuple[Card, QVBoxLayout]:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True))
        if explanation:
            layout.addWidget(make_paragraph(explanation, theme.slate_600))
        return card, layout

    def _grid(self, layout: QVBoxLayout, titles: Sequence[str]) -> QGridLayout:
        """Tableau dont la première colonne prend toute la place, et les autres sont à droite."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        for column, title in enumerate(titles, start=1):
            label = make_label(title, color=self._theme.slate_500, size=11)
            grid.setColumnMinimumWidth(column, _COLUMN_PX)
            grid.addWidget(label, 0, column, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(grid)
        return grid

    def _figures(self, layout: QVBoxLayout, rows: Sequence[FigureTexts]) -> None:
        theme = self._theme
        titles = (tr("Aujourd'hui"), tr("Son habitude"), tr("Ses semblables"))
        grid = self._grid(layout, titles)
        for line, row in enumerate(rows, start=1):
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(make_paragraph(row.name, theme.slate_900, bold=True))
            texts.addWidget(make_paragraph(row.meaning, theme.slate_600, size=12))
            if row.note:
                texts.addWidget(make_paragraph(row.note, theme.amber_dark, size=11))
            grid.addLayout(texts, line, 0)
            for column, text in enumerate((row.value, row.usual, row.peers), start=1):
                is_value = column == 1
                color = theme.slate_900 if is_value else theme.slate_600
                label = make_label(text, color=color, size=13, bold=is_value)
                place = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
                grid.addWidget(label, line, column, place)

    def _angles(self, texts: CompanyTexts) -> QWidget:
        """Les cinq angles sur une seule carte : aucun ne se lit sans les autres."""
        explanation = tr(
            "« Son habitude » est le milieu de ses exercices précédents, « Ses semblables » celui "
            "des sociétés du même métier. Un prix plus bas que les autres n'est pas forcément une "
            "bonne affaire."
        )
        if texts.has_known_business:
            chosen = tr("Choisi d'après son métier.")
            explanation = f"{chosen} {explanation}"
        card, layout = self._card(tr("La société sous cinq angles"), explanation)
        study = texts.study
        for title, angle, sentence in (
            (tr("1. Son activité"), "activity", ""),
            (tr("2. Sa santé financière"), "health", study.shares()),
            (tr("3. Son prix"), "price", study.usual_price()),
        ):
            self._subtitle(layout, title)
            self._figures(layout, texts.angle(angle))
            if sentence:
                layout.addWidget(make_paragraph(sentence, self._theme.slate_600, size=12))
        for title, sentences in (
            (tr("4. Sa vie en bourse"), study.behaviour()),
            (tr("5. Ce qui peut changer"), texts.ahead()),
        ):
            self._subtitle(layout, title)
            self._sentences(layout, sentences)
        layout.addWidget(make_paragraph(texts.peers_text(), self._theme.slate_500, size=11))
        return card

    def _price_story(self, texts: CompanyTexts) -> QWidget:
        """L'écart entre ses résultats et son cours : c'est lui qu'il faut comprendre."""
        theme, study = self._theme, texts.study
        card, layout = self._card(tr("Ce que son prix raconte"))
        if moves := study.moves():
            self._subtitle(layout, tr("Pourquoi il a bougé"))
            self._sentences(layout, moves)
            note = tr(
                "Calcul d'Iris, à nombre d'actions égal, avec les comptes déjà sortis à chaque "
                "date. Une vente ou une perte exceptionnelle peut le fausser."
            )
            layout.addWidget(make_paragraph(note, theme.slate_500, size=11))
        self._subtitle(layout, tr("Ce qu'il suppose"))
        needs = study.needs()
        layout.addWidget(make_paragraph(needs.intro, theme.slate_900))
        if needs.cases:
            grid = self._grid(layout, [wanted for wanted, _ in needs.cases])
            grid.addWidget(make_paragraph(tr("Ce qu'il faut"), theme.slate_900, bold=True), 1, 0)
            for column, (_, needed) in enumerate(needs.cases, start=1):
                label = make_label(needed, color=theme.slate_900, size=13, bold=True)
                grid.addWidget(label, 1, column, Qt.AlignmentFlag.AlignRight)
        self._sentences(layout, needs.notes)
        return card

    def _insiders(self, texts: CompanyTexts) -> list[QWidget]:
        """Ce que font ceux qui la connaissent le mieux, sans dire ce qu'il faudrait en conclure."""
        theme, study = self._theme, texts.study
        sentences = study.insiders()
        if not sentences:
            return []
        card, layout = self._card(tr("Ce que font ses dirigeants"))
        for sentence in sentences:
            layout.addWidget(make_paragraph(sentence, theme.slate_900))
        layout.addWidget(make_paragraph(study.insiders_note(), theme.slate_500, size=11))
        link = (
            f'<a href="{escape(study.insiders_source)}" style="color: {theme.teal}">'
            f"{escape(tr('Voir leurs déclarations'))}</a>"
        )
        layout.addWidget(make_rich_text(link, theme.slate_600, size=12))
        return [card]

    def _subtitle(self, layout: QVBoxLayout, text: str) -> None:
        layout.addWidget(make_line(self._theme))
        layout.addWidget(make_label(text, color=self._theme.teal, size=13, bold=True))

    def _sentences(self, layout: QVBoxLayout, sentences: Sequence[str]) -> None:
        for sentence in sentences:
            layout.addWidget(make_paragraph(sentence, self._theme.slate_700))

    def _all_figures(self, texts: CompanyTexts) -> QWidget:
        card, layout = self._card(tr("Tous les chiffres"))
        choices = QHBoxLayout()
        choices.setSpacing(8)
        for category, label in CATEGORY_LABELS.items():
            chip = make_chip(self._theme, tr(label), category == self._category)
            chip.clicked.connect(lambda _=False, category=category: self._choose(category))
            choices.addWidget(chip)
        choices.addStretch(1)
        layout.addLayout(choices)
        self._figures(layout, texts.category(self._category))
        return card

    def _choose(self, category: str) -> None:
        self._category = category
        self._show()

    def _years(self, texts: CompanyTexts) -> QWidget:
        theme = self._theme
        card, layout = self._card(tr("Ses derniers exercices"))
        years, rows = texts.years()
        grid = self._grid(layout, years)
        for line, (title, amounts) in enumerate(rows, start=1):
            grid.addWidget(make_paragraph(title, theme.slate_900, bold=True), line, 0)
            for column, amount in enumerate(amounts, start=1):
                is_last = column == len(amounts)
                label = make_label(amount, color=theme.slate_700, size=13, bold=is_last)
                grid.addWidget(label, line, column, Qt.AlignmentFlag.AlignRight)
        return card

    # ─── Ce qui change ────────────────────────────────────────────────────────

    def _both_changes(self, texts: CompanyTexts) -> QWidget:
        """Bons signes à gauche, mauvais signes à droite : ni l'un ni l'autre n'est caché."""
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        year, quarter = texts.year_changes(), texts.quarter_changes()
        for title, is_better in (
            (tr("Ce qui s'améliore"), True),
            (tr("Ce qui se dégrade"), False),
        ):
            card, layout = self._card(title)
            kept = [
                (when, [change for change in changes if change.is_better is is_better])
                for when, changes in (
                    (tr("En un an"), year),
                    (tr("Au dernier trimestre, comparé au même un an avant"), quarter),
                )
            ]
            for when, changes in kept:
                if changes:
                    self._changes(layout, when, changes)
            if not any(changes for _, changes in kept):
                nothing = tr("Rien de net parmi ce qu'Iris suit.")
                layout.addWidget(make_paragraph(nothing, self._theme.slate_600))
            layout.addStretch(1)
            row.addWidget(card, 1)
        return both

    def _changes(self, layout: QVBoxLayout, when: str, changes: Sequence[ChangeTexts]) -> None:
        theme = self._theme
        layout.addWidget(make_label(when, color=theme.slate_500, size=12, bold=True))
        for change in changes:
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(make_paragraph(change.title, theme.slate_900, bold=True))
            texts.addWidget(make_paragraph(change.reading, theme.slate_600, size=12))
            layout.addLayout(texts)

    def _warnings(self, texts: CompanyTexts) -> QWidget:
        theme = self._theme
        card, layout = self._card(tr("À vérifier dans les comptes"))
        for warning in texts.warnings():
            layout.addWidget(make_paragraph(warning.title, theme.amber_dark, bold=True))
            layout.addWidget(make_paragraph(warning.reading, theme.slate_900))
            layout.addWidget(make_paragraph(warning.limits, theme.slate_600, size=12))
        layout.addWidget(make_paragraph(texts.checks_text(), theme.slate_600, size=12))
        return card

    # ─── Ce que la personne a branché ─────────────────────────────────────────

    def _plugin_card(self, texts: CompanyTexts, sheet: CompanySheetItem) -> list[QWidget]:
        if self._plugins is None:
            return []
        tickers = sheet.document.get("tickers") or ("",)
        names = {"name": texts.name, "ticker": str(tickers[0])}
        # Un numéro de la SEC n'a que des chiffres.
        if not sheet.code.isdigit():
            names["isin"] = sheet.code

        def facts() -> Sequence[str]:
            return write_company_brief(sheet.document, sheet.notices, is_short=True)

        return build_plugin_cards(self._theme, self._plugins, sheet.code, names, facts)

    # ─── Limites et sources ───────────────────────────────────────────────────

    def _small_print(self, texts: CompanyTexts, sheet: CompanySheetItem) -> QWidget:
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        if limits := texts.limits():
            title = tr("Ce qui manque ou reste approché")
            layout.addWidget(make_label(title, color=theme.slate_600, size=12, bold=True))
            layout.addWidget(make_paragraph("\n".join(limits), theme.slate_600, size=12))
        sources = "\n".join((texts.disclaimer, *sheet.notices))
        layout.addWidget(make_paragraph(sources, theme.slate_500, size=10))
        return block
