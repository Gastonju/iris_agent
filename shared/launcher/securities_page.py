"""Onglet « Actions et ETF » du Portfolio : retrouver un titre par son nom, ou par son code.

Deux ETF aux noms presque identiques n'ont ni le même prix, ni les mêmes dividendes. La page montre
donc toujours le code ISIN, seul à ne désigner qu'un titre, et ce que l'ETF fait des dividendes.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.i18n import long_date, tr, translator
from shared.launcher.dashboard import Figure, make_figure_card, make_row
from shared.launcher.module_screen import build_paused_card
from shared.launcher.securities_controls import (
    PortfolioControls,
    SearchResultItem,
    SecurityItem,
)
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

LONGEST_TEXT = 80
# Le temps de taper la lettre suivante : la page ne clignote pas à chaque touche.
_DELAY_MS = 150

# Textes sources en français, à traduire avec `tr()`.
DAILY_BET = (
    "Ce fonds multiplie les mouvements de chaque jour, ou parie sur la baisse. Au bout de "
    "quelques semaines, il peut perdre même si la bourse est revenue à son point de départ. Il "
    "n'est pas fait pour être gardé."
)
KIND_LABELS = {
    "share": "Action d'une société",
    "receipt": "Certificat qui représente une action",
    "fund": "ETF",
}
INCOME_LABELS = {
    "kept": "garde ses dividendes",
    "paid": "verse ses dividendes",
    "unknown": "dividendes à vérifier",
}


class SecuritiesPage(QWidget):
    """Un champ, et les titres qui correspondent."""

    def __init__(
        self,
        theme: Theme,
        portfolio: PortfolioControls,
        text: str = "",
        *,
        on_company: Callable[[str, str], None],
        on_title: Callable[[SecurityItem, str], None],
    ) -> None:
        """Construit la page, et demande la liste au module.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            text: Recherche déjà tapée dans la vue d'ensemble, ou avant d'ouvrir une fiche.
            on_company: Appelé avec le code d'une société dont voir la fiche, et la recherche en
                cours, à retrouver au retour.
            on_title: Appelé avec un titre dont voir les cours, et la recherche en cours.
        """
        super().__init__()
        self._theme, self._portfolio = theme, portfolio
        self._on_company, self._on_title = on_company, on_title
        self._securities = portfolio.securities
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(18)
        subtitle = tr(
            "Retrouve une action ou un ETF avec une partie de son nom, ou avec son code ISIN."
        )
        self._layout.addWidget(make_paragraph(subtitle, theme.slate_500))
        self._field = make_text_field(theme, LONGEST_TEXT)
        self._field.setText(text)
        self._field.setPlaceholderText(tr("Par exemple : total, msci world, FR0000120271"))
        self._layout.addWidget(self._field)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(_DELAY_MS)
        self._delay.timeout.connect(self._show)
        self._field.textChanged.connect(lambda: self._delay.start())
        self._field.returnPressed.connect(self._show)
        self._securities.changed.connect(self._show)
        portfolio.companies.changed.connect(self._show)
        portfolio.price_sheets.changed.connect(self._show)
        portfolio.changed.connect(self._open)
        self._open()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        """Place le curseur dans le champ : il n'y a rien d'autre à faire sur cette page."""
        super().showEvent(event)
        self._field.setFocus()

    def _open(self) -> None:
        if self._portfolio.status is not ModuleStatus.PAUSED:
            self._securities.open()
            self._portfolio.companies.open()
            self._portfolio.price_sheets.open()
        self._show()

    def _show(self) -> None:
        """Remplace tout ce qui est sous le champ."""
        self._delay.stop()
        is_paused = self._portfolio.status is ModuleStatus.PAUSED
        self._field.setVisible(not is_paused)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        if is_paused:
            layout.addWidget(self._paused())
        elif self._securities.status is not ModuleStatus.RUNNING:
            layout.addWidget(self._no_list())
        else:
            for widget in (*self._found(self._field.text()), self._small_print()):
                layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    # ─── Sans liste ───────────────────────────────────────────────────────────

    def _paused(self) -> QWidget:
        text = tr("Active-le pour chercher une action ou un ETF.")
        return build_paused_card(self._theme, self._portfolio, text)

    def _no_list(self) -> QWidget:
        if self._securities.status is ModuleStatus.STARTING:
            return build_message_card(
                self._theme,
                tr("Iris prépare la liste…"),
                tr("La première fois, il la télécharge : cela prend quelques secondes."),
            )
        button = make_button(tr("Réessayer"), bg=self._theme.teal, fg=self._theme.white)
        button.clicked.connect(self._open)
        return build_message_card(
            self._theme,
            tr("La liste n'est pas arrivée"),
            tr("Vérifie que ton ordinateur est connecté à Internet, puis réessaie."),
            button,
        )

    # ─── Résultats ────────────────────────────────────────────────────────────

    def _found(self, text: str) -> list[QWidget]:
        result = self._securities.find(text)
        if result.securities:
            return [self._results(result)]
        if result.is_mistyped_isin:
            title = tr("Il y a une erreur dans ce code")
            advice = tr(
                "Un code ISIN se vérifie par un calcul, et celui-ci ne tombe pas juste. Relis "
                "chaque signe, surtout les zéros et les lettres O."
            )
        elif result.is_unknown_isin:
            title = tr("Ce titre n'est pas dans la liste")
            advice = tr(
                "Le code est correct, mais Iris ne connaît que les actions et les ETF échangés en "
                "Europe : ni les fonds des banques, ni les obligations, ni les cryptomonnaies."
            )
        elif len(text.strip()) > 1:
            title = tr("Rien trouvé")
            advice = tr(
                "Essaie avec moins de mots, ou avec le nom de la société plutôt que celui de sa "
                "marque. Parmi les codes courts, comme CW8 ou AAPL, Iris ne connaît que les plus "
                "courants. Le plus sûr est le code ISIN, écrit sur le relevé de ton courtier."
            )
        else:
            return [self._help()]
        return [build_message_card(self._theme, title, advice)]

    def _help(self) -> QWidget:
        """Ce qu'il faut savoir avant de choisir, tant que rien n'est cherché."""
        day = self._securities.listed_on
        figures = (
            Figure(
                tr("Titres dans la liste"),
                QLocale(translator.language).toString(self._securities.count),
                tr("échangés en Europe, au {day}").format(day=long_date(day) if day else "–"),
            ),
            Figure(
                tr("Le code ISIN"),
                tr("12 signes"),
                tr(
                    "Unique au monde. Deux ETF peuvent avoir presque le même nom : c'est leur code "
                    "qui les distingue. Compare toujours celui d'Iris avec celui de ton courtier."
                ),
            ),
            Figure(
                tr("Les dividendes d'un ETF"),
                tr("Acc ou Dist"),
                tr(
                    "« Acc » : il les garde et les réinvestit tout seul. « Dist » : il te les "
                    "verse. Ajoute l'un des deux à ta recherche pour ne voir que ceux-là."
                ),
            ),
        )
        cards = [
            make_figure_card(self._theme, figure, is_strong=index == 0)
            for index, figure in enumerate(figures)
        ]
        return make_row(*cards)

    def _results(self, result: SearchResultItem) -> QWidget:
        theme, shown = self._theme, result.securities
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_paragraph(_summary(result), theme.slate_500, size=12))
        for position, security in enumerate(shown):
            if position:
                layout.addWidget(make_line(theme))
            layout.addLayout(self._row(security))
        has_daily_bet = any(
            self._securities.is_daily_bet(security.name, security.kind) for security in shown
        )
        for note in _notes(shown, has_daily_bet=has_daily_bet):
            layout.addWidget(make_paragraph(note, theme.slate_500, size=12))
        return card

    def _row(self, security: SecurityItem) -> QHBoxLayout:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_paragraph(security.name, theme.slate_900, size=14, bold=True))
        nature = tr(KIND_LABELS[security.kind])
        if security.income is not None:
            nature = f"{nature} · {tr(INCOME_LABELS[security.income])}"
        texts.addWidget(make_paragraph(nature, theme.slate_600, size=12))
        row.addLayout(texts, 1)
        code = make_label(security.isin, color=theme.slate_700, size=13)
        code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(code)
        # Les comptes d'abord, quand Iris les a : ils mènent aussi aux cours.
        has_accounts = self._portfolio.companies.knows(security.isin)
        if has_accounts or self._portfolio.price_sheets.knows(security.isin):
            sheet = make_button(tr("Voir sa fiche"), bg=theme.teal, fg=theme.white)
            sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=security.name))
            sheet.clicked.connect(lambda: self._see(security, has_accounts))
            row.addWidget(sheet)
        copy = make_button(
            tr("Copier"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        copy.setAccessibleName(tr("Copier le code de {name}").format(name=security.name))
        copy.clicked.connect(lambda: _copy(security.isin, copy))
        row.addWidget(copy)
        return row

    def _see(self, security: SecurityItem, has_accounts: bool) -> None:
        if has_accounts:
            self._on_company(security.isin, self._field.text())
        else:
            self._on_title(security, self._field.text())

    def _small_print(self) -> QWidget:
        """D'où vient la liste, et ce qu'elle n'est pas."""
        day = self._securities.listed_on
        listed = tr("Liste du {day} : {n} titres échangés en Europe.").format(
            day=long_date(day) if day else "",
            n=QLocale(translator.language).toString(self._securities.count),
        )
        advice = tr(
            "Iris n'est pas un conseiller financier : l'ordre des résultats n'est pas un conseil."
        )
        text = "\n".join((advice, listed, self._securities.notice))
        return make_paragraph(text, self._theme.slate_500, size=10)


def _summary(result: SearchResultItem) -> str:
    """Ce que montrent les lignes : tout, le début, ou des noms qui ressemblent."""
    shown = len(result.securities)
    if result.is_guess:
        return tr("Rien ne s'écrit exactement comme ça. Tu cherchais peut-être :")
    if shown < result.total:
        return tr("Les {shown} premiers sur {total}. Ajoute un mot pour préciser.").format(
            shown=shown, total=QLocale(translator.language).toString(result.total)
        )
    return tr("1 titre trouvé") if shown == 1 else tr("{n} titres trouvés").format(n=shown)


def _notes(shown: Sequence[SecurityItem], *, has_daily_bet: bool) -> list[str]:
    """Pièges à signaler, seulement s'ils sont à l'écran."""
    notes = []
    if len({security.name for security in shown}) < len(shown):
        notes.append(
            tr(
                "Plusieurs titres portent le même nom, sans être le même titre. Compare leur code "
                "avec celui de ton courtier."
            )
        )
    if has_daily_bet:
        notes.append(
            tr(
                "« 2x », « Leveraged », « Inverse », « Short » ou « Bear » : ces ETF multiplient "
                "les hausses et les pertes, ou parient sur la baisse. Ils sont faits pour un jour, "
                "pas pour épargner."
            )
        )
    if any(security.income == "unknown" for security in shown):
        notes.append(
            tr(
                "« À vérifier » : la liste officielle ne dit pas clairement ce que l'ETF fait de "
                "ses dividendes."
            )
        )
    return notes


def _copy(isin: str, button: QPushButton) -> None:
    QGuiApplication.clipboard().setText(isin)
    button.setText(tr("Copié"))
