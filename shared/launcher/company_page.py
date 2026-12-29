"""Fiche d'une société : ce qu'elle gagne, ce qui change, ce qui est à vérifier, et ses semblables.

Rien n'y est jugé bon à acheter ou à vendre. Un chiffre approché porte un signe « ≈ » et sa raison ;
un chiffre absent est un tiret, avec ce qui manque.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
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
from shared.launcher.charts import Column, Columns, Marks
from shared.launcher.company_brief import write_company_brief
from shared.launcher.company_controls import CompaniesControls, CompanySheetItem
from shared.launcher.company_report import save_report
from shared.launcher.company_study import MoveTexts, NeedTexts, StudyTexts, VoiceTexts
from shared.launcher.company_texts import (
    CATEGORY_LABELS,
    DASH,
    ChangeTexts,
    CompanyTexts,
    FigureTexts,
)
from shared.launcher.dashboard import (
    Figure,
    RankedBar,
    make_chart_card,
    make_figure_card,
    make_legend,
    make_ranked_bars,
    make_row,
    make_section,
)
from shared.launcher.holdings_controls import HoldingsControls
from shared.launcher.ideas_page import percent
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

# Une colonne d'année, qui s'élargit pour un montant plus long. À 80, cinq années tiennent dans la
# plus petite fenêtre à côté de leurs intitulés, jusqu'à des « −1 234,0 Md » chacune.
_COLUMN_PX = 80
# Montants dessinés exercice par exercice, parmi ceux du tableau. Un seul exercice ne montre rien.
_DRAWN_AMOUNTS = ("Ventes", "Bénéfice", "Argent encaissé par l'activité")
_FEWEST_YEARS = 2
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
        theme = self._theme
        voices = [self._voice(voice) for voice in texts.study.voices()]
        return [
            self._header(texts, sheet),
            self._facts(texts),
            *self._note(sheet),
            *self._yearly(texts),
            make_section(theme, "grid", tr("La société sous cinq angles")),
            *self._angles(texts),
            make_section(theme, "chart", tr("Ce que son prix raconte")),
            *self._price_story(texts),
            *([make_row(*voices)] if voices else ()),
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
        period = escape(texts.period)
        if texts.report:
            period += (
                f' <a href="{escape(texts.report)}" style="color: {theme.teal}">'
                f"{escape(tr('Voir le rapport officiel'))}</a>"
            )
        layout.addWidget(make_rich_text(period, theme.slate_600, size=12))
        return card

    def _facts(self, texts: CompanyTexts) -> QWidget:
        """Les quatre montants à connaître d'abord."""
        cards = [
            make_figure_card(self._theme, Figure(*fact), is_strong=index == 0)
            for index, fact in enumerate(texts.facts())
        ]
        return make_row(*cards)

    def _yearly(self, texts: CompanyTexts) -> list[QWidget]:
        """Ses ventes, son bénéfice et son argent encaissé, exercice par exercice."""
        theme, drawn = self._theme, []
        by_title = {amount.title: amount for amount in texts.yearly_amounts()}
        for title in _DRAWN_AMOUNTS:
            amount = by_title.get(tr(title))
            if amount is None or len(amount.years) < _FEWEST_YEARS:
                continue
            card, layout = make_chart_card(theme, amount.title)
            columns = [
                Column(year, value, text.rpartition(" ")[0] or text, _color(theme, value))
                for year, value, text in zip(
                    amount.years, amount.amounts, amount.texts, strict=True
                )
            ]
            # La devise est dite une fois, sous le dessin : à côté de chaque montant, elle déborde.
            written = next(text for text in amount.texts if text != DASH)
            unit = tr("en {currency}").format(currency=written.rpartition(" ")[2])
            layout.addWidget(Columns(theme, columns, height=132))
            layout.addWidget(make_paragraph(unit, theme.slate_500, size=11))
            drawn.append(card)
        return [make_row(*drawn)] if drawn else []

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

    def _figures(
        self, layout: QVBoxLayout, rows: Sequence[FigureTexts], *, has_meanings: bool
    ) -> None:
        """Une ligne par indicateur : son nom, où il se place, sa valeur."""
        theme = self._theme
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 3)
        if any(map(_compared, rows)):
            grid.setColumnStretch(1, 2)
        middle = Qt.AlignmentFlag.AlignVCenter
        for line, row in enumerate(rows):
            texts = QVBoxLayout()
            texts.setSpacing(1)
            name = make_paragraph(row.name, theme.slate_900, size=12, bold=True)
            name.setToolTip(row.meaning)
            texts.addWidget(name)
            if has_meanings:
                texts.addWidget(make_paragraph(row.meaning, theme.slate_600, size=12))
            compared = _compared(row)
            if compared:
                texts.addWidget(make_paragraph(compared, theme.slate_500, size=11))
            if row.note:
                texts.addWidget(make_paragraph(row.note, theme.amber_dark, size=11))
            grid.addLayout(texts, line, 0)
            value, usual, peers = row.levels
            if value is not None and compared:
                spoken = f"{row.name} : {row.value}, {compared}"
                grid.addWidget(Marks(theme, value, usual, peers, spoken), line, 1, middle)
            label = make_label(row.value, color=theme.slate_900, size=14, bold=True)
            grid.addWidget(label, line, 2, Qt.AlignmentFlag.AlignRight | middle)
        layout.addLayout(grid)

    # ─── Cinq angles ──────────────────────────────────────────────────────────

    def _angles(self, texts: CompanyTexts) -> list[QWidget]:
        """Les cinq angles, toujours ensemble : aucun ne se lit sans les autres."""
        theme, study = self._theme, texts.study
        tables = [
            self._angle(title, texts.angle(angle), sentence)
            for title, angle, sentence in (
                (tr("1. Son activité"), "activity", ""),
                (tr("2. Sa santé financière"), "health", study.shares()),
                (tr("3. Son prix"), "price", study.usual_price()),
            )
        ]
        ahead, layout = make_chart_card(theme, tr("5. Ce qui peut changer"))
        self._sentences(layout, texts.ahead())
        layout.addStretch(1)
        chosen = tr("Choisi d'après son métier.") if texts.has_known_business else ""
        marks = tr(
            "« Son habitude » est le milieu de ses exercices précédents, « Ses semblables » celui "
            "des sociétés du même métier."
        )
        price = tr("Un prix plus bas que les autres n'est pas forcément une bonne affaire.")
        legend = make_legend(
            theme,
            (
                (tr("Aujourd'hui"), theme.chart[0]),
                (tr("Son habitude"), theme.slate_500),
                (tr("Ses semblables"), theme.chart[1]),
            ),
        )
        # Sans rien à comparer, la légende et son explication ne diraient rien.
        shown = [row for angle in ("activity", "health", "price") for row in texts.angle(angle)]
        is_compared = any(map(_compared, shown))
        notes = " ".join(
            filter(None, (chosen, marks if is_compared else "", price, texts.peers_text()))
        )
        return [
            *([legend] if is_compared else ()),
            make_row(tables[0], tables[1]),
            make_row(tables[2], self._behaviour(study)),
            ahead,
            make_paragraph(notes, theme.slate_500, size=11),
        ]

    def _angle(self, title: str, rows: Sequence[FigureTexts], sentence: str) -> QWidget:
        meanings = "\n".join(f"{row.name} : {row.meaning}" for row in rows)
        card, layout = make_chart_card(self._theme, title, info=meanings)
        self._figures(layout, rows, has_meanings=False)
        if sentence:
            layout.addWidget(make_line(self._theme))
            layout.addWidget(make_paragraph(sentence, self._theme.slate_600, size=12))
        layout.addStretch(1)
        return card

    def _behaviour(self, study: StudyTexts) -> QWidget:
        """Son année en bourse face à un fonds Monde, et sa pire baisse."""
        theme, year = self._theme, study.last_year()
        info = tr(
            "L'action est comptée sans ses dividendes, alors que le fonds garde les siens : c'est "
            "un peu sévère avec elle."
        )
        card, layout = make_chart_card(
            theme, tr("4. Sa vie en bourse"), info=info if year is not None else ""
        )
        if year is not None:
            title = tr("En un an, en {currency}").format(currency=study.currency)
            layout.addWidget(make_label(title, color=theme.slate_600, size=12, bold=True))
            names = (tr("Cette action"), tr("Un fonds Monde"))
            layout.addWidget(self._gains(zip(names, year, strict=True)))
            layout.addWidget(make_line(theme))
        self._sentences(layout, study.falls())
        layout.addStretch(1)
        return card

    def _gains(self, gains: Iterable[tuple[str, float]]) -> QWidget:
        bars = [RankedBar(name, gain, percent(gain, signed=True)) for name, gain in gains]
        return make_ranked_bars(self._theme, bars, is_signed=True)

    # ─── Son prix ─────────────────────────────────────────────────────────────

    def _price_story(self, texts: CompanyTexts) -> list[QWidget]:
        """L'écart entre ses résultats et son cours : c'est lui qu'il faut comprendre."""
        moves = [self._move(move) for move in texts.study.drawn_moves()]
        needs = self._needs(texts.study.needs())
        if not moves:
            return [needs]
        caution = tr("Une vente ou une perte exceptionnelle peut fausser ces calculs.")
        return [make_row(*moves), make_paragraph(caution, self._theme.slate_600, size=12), needs]

    def _move(self, move: MoveTexts) -> QWidget:
        info = tr(
            "Calcul d'Iris, à nombre d'actions égal, avec les comptes déjà sortis à chaque date."
        )
        card, layout = make_chart_card(self._theme, move.since, info=info)
        # Le dernier nombre est long (« −36 %, de 66 à 42 fois ») : sa fin va sous le nom.
        bars = []
        for name, change, text in move.parts:
            figure, _, detail = text.partition(", ")
            bars.append(RankedBar(name, change, figure, detail))
        layout.addWidget(make_ranked_bars(self._theme, bars, is_signed=True))
        self._sentences(layout, [move.reading] if move.reading else [])
        layout.addStretch(1)
        return card

    def _needs(self, needs: NeedTexts) -> QWidget:
        """Ce que le prix d'aujourd'hui suppose de la suite."""
        theme = self._theme
        card, layout = make_chart_card(theme, tr("Ce qu'il suppose"))
        layout.addWidget(make_paragraph(needs.intro, theme.slate_700, size=12))
        if needs.cases:
            row = QHBoxLayout()
            row.setSpacing(18)
            for wanted, needed in needs.cases:
                block = QVBoxLayout()
                block.setSpacing(2)
                block.addWidget(make_label(needed, color=theme.slate_900, size=22, bold=True))
                note = tr("pour gagner {share}").format(share=wanted)
                block.addWidget(make_label(note, color=theme.slate_600, size=12))
                row.addLayout(block, 1)
            layout.addLayout(row)
        self._sentences(layout, needs.notes)
        return card

    def _voice(self, voice: VoiceTexts) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, voice.title, info=voice.note)
        self._sentences(layout, voice.sentences)
        layout.addWidget(make_paragraph(voice.caution, theme.slate_600, size=12))
        link = (
            f'<a href="{escape(voice.source)}" style="color: {theme.teal}">{escape(voice.link)}</a>'
        )
        layout.addWidget(make_rich_text(link, theme.slate_600, size=12))
        layout.addStretch(1)
        return card

    def _sentences(self, layout: QVBoxLayout, sentences: Sequence[str]) -> None:
        for sentence in sentences:
            layout.addWidget(make_paragraph(sentence, self._theme.slate_700, size=12))

    def _all_figures(self, texts: CompanyTexts) -> QWidget:
        card, layout = make_chart_card(self._theme, tr("Tous les chiffres"))
        choices = QHBoxLayout()
        choices.setSpacing(8)
        for category, label in CATEGORY_LABELS.items():
            chip = make_chip(self._theme, tr(label), category == self._category)
            chip.clicked.connect(lambda _=False, category=category: self._choose(category))
            choices.addWidget(chip)
        choices.addStretch(1)
        layout.addLayout(choices)
        # Deux colonnes : le nom reste près de sa valeur.
        rows = texts.category(self._category)
        half = (len(rows) + 1) // 2
        columns = QHBoxLayout()
        columns.setSpacing(36)
        for part in (rows[:half], rows[half:]):
            column = QVBoxLayout()
            self._figures(column, part, has_meanings=True)
            column.addStretch(1)
            columns.addLayout(column, 1)
        layout.addLayout(columns)
        return card

    def _choose(self, category: str) -> None:
        self._category = category
        self._show()

    def _years(self, texts: CompanyTexts) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, tr("Ses derniers exercices"))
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
        cards = []
        year, quarter = texts.year_changes(), texts.quarter_changes()
        for title, is_better in (
            (tr("Ce qui s'améliore"), True),
            (tr("Ce qui se dégrade"), False),
        ):
            readings = "\n".join(
                f"{change.name} : {change.reading}"
                for change in (*year, *quarter)
                if change.is_better is is_better
            )
            card, layout = make_chart_card(self._theme, title, info=readings)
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
            cards.append(card)
        return make_row(*cards)

    def _changes(self, layout: QVBoxLayout, when: str, changes: Sequence[ChangeTexts]) -> None:
        theme = self._theme
        layout.addWidget(make_label(when, color=theme.slate_500, size=12, bold=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        for line, change in enumerate(changes):
            name = make_paragraph(change.name, theme.slate_900, size=12)
            name.setToolTip(change.reading)
            grid.addWidget(name, line, 0)
            color = theme.green_dark if change.is_better else theme.red
            values = make_label(change.values, color=color, size=12, bold=True)
            place = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
            grid.addWidget(values, line, 1, place)
        layout.addLayout(grid)

    def _warnings(self, texts: CompanyTexts) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, tr("À vérifier dans les comptes"))
        for warning in texts.warnings():
            layout.addWidget(make_paragraph(warning.title, theme.amber_dark, bold=True))
            layout.addWidget(make_paragraph(warning.reading, theme.slate_900, size=12))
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


def _compared(row: FigureTexts) -> str:
    """Son habitude et ses semblables, sans rien dire de ce qui n'est pas connu."""
    _, usual, peers = row.levels
    known = []
    if usual is not None:
        known.append(tr("habitude {value}").format(value=row.usual))
    if peers is not None:
        known.append(tr("semblables {value}").format(value=row.peers))
    return " · ".join(known)


def _color(theme: Theme, value: float | None) -> str:
    return theme.chart[3 if value is not None and value < 0 else 0]
