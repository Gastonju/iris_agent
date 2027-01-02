"""Écran du module Finance Tracker : ses onglets, ses états, et ce qu'en dit l'Accueil."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.dashboard import make_row
from shared.launcher.finance_accounts import AccountsPage
from shared.launcher.finance_budget import BudgetPage
from shared.launcher.finance_connection import build_bank_card
from shared.launcher.finance_controls import FinanceControls
from shared.launcher.finance_draft import StatementDraft
from shared.launcher.finance_dues import DuesPage
from shared.launcher.finance_import import ImportPage
from shared.launcher.finance_operations import OperationsPage
from shared.launcher.finance_overview import OverviewPage
from shared.launcher.finance_page import (
    KEPT_HERE,
    FinancePage,
    MonthChoice,
    import_button,
    quiet_button,
)
from shared.launcher.finance_words import (
    ACCOUNTS,
    BUDGET,
    DUES,
    EMPTY,
    LOCKED,
    NAME,
    OPERATIONS,
    OVERVIEW,
    READING,
    READY,
    TABS,
    counted,
    currency_text,
    when_text,
)
from shared.launcher.module_screen import build_enabled_toggle, module_tile
from shared.launcher.qml_data_adapter import TileStatus
from shared.launcher.tabs import build_tabs
from shared.launcher.widgets import (
    Card,
    build_message_card,
    build_module_breadcrumb,
    fill_card,
    make_button,
    make_choice_button,
    make_icon_badge,
    make_label,
    make_paragraph,
    make_status_pill,
    scroll_area_of,
    style_frame,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_ICON = "finance"
# Ce qui prend la place des onglets, en plus des états du module.
_PAUSED, _IMPORT = "paused", "import"
# L'Accueil prévient ce nombre de jours à l'avance.
_SOON = timedelta(days=3)
_DUES_SHOWN = 3


class FinanceScreen(QWidget):
    """L'état du module, ses réglages, et une page à la fois."""

    def __init__(
        self,
        theme: Theme,
        finance: FinanceControls,
        on_back: Callable[[], None],
        draft: StatementDraft | None = None,
    ) -> None:
        """Construit l'écran, sur son premier onglet.

        Args:
            theme: Thème actif.
            finance: Le module.
            on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
            draft: Réponses déjà données sur un relevé, gardées par la fenêtre d'une fois à l'autre.
        """
        super().__init__()
        self._theme, self._finance = theme, finance
        self._draft = draft or StatementDraft(finance)
        style_frame(self, "ui-finance-screen", f"background-color: {theme.bg_app};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 20, 32, 32)
        self._layout.setSpacing(10)
        self._layout.addWidget(build_module_breadcrumb(theme, NAME, on_back))
        self._header, self._tabs, self._page = QWidget(), QWidget(), QWidget()
        for widget in (self._header, self._tabs, self._page):
            self._layout.addWidget(widget)
        self._layout.addStretch(1)
        # Onglet choisi, et ce qui est vraiment montré : un relevé à vérifier passe avant lui.
        self._tab, self._view = OVERVIEW, ""
        self._choice = MonthChoice()
        # Ce dont dépend l'en-tête affiché.
        self._head: tuple[object, ...] = ()
        self._refresh()
        finance.changed.connect(self._refresh)

    def _refresh(self) -> None:
        """Suit le module. La page n'est remplacée que s'il faut en montrer une autre."""
        view = self._wanted()
        if view != self._view:
            self._show(view)
            return
        self._show_header()
        if isinstance(self._page, FinancePage):
            self._page.refresh()

    def _wanted(self) -> str:
        """Ce qu'il faut montrer : un état du module, un relevé, ou l'onglet choisi."""
        finance = self._finance
        if finance.status is ModuleStatus.PAUSED:
            return _PAUSED
        if finance.state in (READING, LOCKED):
            return finance.state
        if finance.is_reading_file or finance.statement is not None or finance.file_problem:
            return _IMPORT
        # Une échéance, comme un impôt, s'ajoute sans attendre le premier relevé. Et sans compte, il
        # reste parfois de quoi tout effacer : un budget, un choix retenu, un fichier mis de côté.
        if finance.state == EMPTY and self._tab not in (DUES, ACCOUNTS):
            return EMPTY
        return self._tab

    def _open(self, tab: str, category: str = "") -> None:
        """Montre un onglet.

        Args:
            tab: Son titre, parmi `TABS`.
            category: Seule catégorie à montrer dans les opérations.
        """
        self._tab = tab
        self._show(self._wanted(), category)

    def _show(self, view: str, category: str = "") -> None:
        """Remplace la page, et la montre depuis le haut."""
        # D'abord : un champ quitté enregistre sa saisie, le module change, et `_refresh` revient.
        self._view = view
        self._show_header()
        self._tabs = swap_widget(self._layout, self._tabs, self._build_tabs(view))
        self._page = swap_widget(self._layout, self._page, self._build_page(view, category))
        if (area := scroll_area_of(self)) is not None:
            area.verticalScrollBar().setValue(0)

    def _show_header(self) -> None:
        """Refait l'en-tête, seulement s'il doit dire autre chose.

        Cliquer sur l'un de ses boutons fait d'abord quitter un champ, dont la saisie s'enregistre :
        le module prévient l'écran avant la fin du clic, qui se perdrait avec le bouton.
        """
        finance = self._finance
        head = (
            finance.status,
            self._view in TABS,
            tuple(finance.currencies),
            finance.chosen_currency,
        )
        if head != self._head:
            self._head = head
            self._header = swap_widget(self._layout, self._header, self._build_header())

    def _build_tabs(self, view: str) -> QWidget:
        """Les onglets, sauf s'il n'y a rien à y voir pour l'instant."""
        if view != EMPTY and view not in TABS:
            return QWidget()
        return build_tabs(self._theme, TABS, self._tab, self._open)

    def _build_page(self, view: str, category: str) -> QWidget:
        theme, finance = self._theme, self._finance
        if view == _PAUSED:
            return self._paused()
        if view == READING:
            return build_message_card(theme, tr("Iris ouvre tes comptes…"), "")
        if view == LOCKED:
            return _LockedPage(theme, finance)
        if view == _IMPORT:
            return ImportPage(theme, finance, self._draft, on_saved=lambda: self._open(OVERVIEW))
        if view == EMPTY:
            return _WelcomePage(theme, finance)
        if view == OVERVIEW:
            return OverviewPage(theme, finance, self._choice, on_open=self._open)
        if view == OPERATIONS:
            return OperationsPage(theme, finance, category)
        if view == BUDGET:
            return BudgetPage(theme, finance, self._choice, on_open=self._open)
        if view == DUES:
            return DuesPage(theme, finance)
        return AccountsPage(theme, finance, on_erased=lambda: self._open(OVERVIEW))

    def _build_header(self) -> QWidget:
        """Nom, état et réglages, sur deux lignes si la fenêtre est étroite."""
        theme, finance = self._theme, self._finance
        name, tools = QWidget(), QWidget()
        left, right = QHBoxLayout(name), QHBoxLayout(tools)
        for row in (left, right):
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
        left.addWidget(
            make_icon_badge(
                _ICON, accent=theme.teal, tint=theme.teal_tint_active, box_size=34, icon_size=18
            )
        )
        left.addWidget(make_label(NAME, color=theme.slate_900, size=20, bold=True))
        left.addWidget(make_status_pill(theme, finance.status))
        left.addStretch(1)
        if self._view in TABS and len(finance.currencies) > 1:
            choice = make_choice_button(
                theme,
                {code: currency_text(code) for code in finance.currencies},
                finance.chosen_currency,
                finance.choose_currency,
            )
            choice.setAccessibleName(tr("Devise"))
            choice.setToolTip(tr("Devise montrée"))
            right.addWidget(choice)
        if self._view in TABS:
            right.addWidget(import_button(theme, finance))
        toggle = build_enabled_toggle(theme, finance, lambda: None)
        toggle.setAccessibleName(tr("Module activé"))
        toggle.setToolTip(tr("Module activé"))
        right.addWidget(toggle)
        return make_row(name, tools, stretches=(1, 0))

    # ─── Quand il n'y a rien à montrer ────────────────────────────────────────

    def _paused(self) -> QWidget:
        button = make_button(tr("Activer"), bg=self._theme.teal, fg=self._theme.white)
        button.clicked.connect(lambda: self._finance.set_enabled(True))
        text = tr("Active-le pour voir tes comptes. Tes données sont toujours là.")
        title = tr("Finance Tracker est en pause")
        return build_message_card(self._theme, title, text, button)


class _WelcomePage(FinancePage):
    """Aucun compte encore : ce que fait le module, et ce qu'il lui faut."""

    def __init__(self, theme: Theme, finance: FinanceControls) -> None:
        super().__init__(theme, finance)
        self.refresh()

    def _content(self) -> list[QWidget]:
        connection = self._finance.connection
        if connection is None:
            return [self._welcome()]
        return [self._welcome(), build_bank_card(self._theme, connection, self._finance.today)]

    def _welcome(self) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=12)
        title = tr("Vois où part ton argent")
        layout.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
        for text in (
            tr(
                "Iris range tes dépenses par catégorie, suit ton budget, et t'annonce ce qui est à "
                "payer bientôt. Il lui faut seulement le relevé de ton compte."
            ),
            tr(
                "Sur le site de ta banque, ouvre ton compte et cherche « Télécharger » ou "
                "« Exporter ». Prends un fichier tableau (Excel ou CSV) si elle en propose un, "
                "sinon un PDF."
            ),
        ):
            layout.addWidget(make_paragraph(text, theme.slate_600))
        row = QHBoxLayout()
        row.addWidget(import_button(theme, self._finance))
        row.addStretch(1)
        layout.addLayout(row)
        text = tr(
            "Tout reste sur ton PC, dans un fichier que seul Iris peut lire. Iris ne te demande "
            "jamais l'accès à ta banque."
            if self._finance.connection is None
            else KEPT_HERE
        )
        layout.addWidget(make_paragraph(text, theme.slate_500, size=12))
        return card


class _LockedPage(FinancePage):
    """Le fichier des comptes ne s'ouvre pas : rien n'est montré, et rien n'est effacé."""

    def __init__(self, theme: Theme, finance: FinanceControls) -> None:
        super().__init__(theme, finance)
        self.refresh()

    def _content(self) -> list[QWidget]:
        button = quiet_button(self._theme, tr("Repartir de zéro"))
        button.clicked.connect(self._start_over)
        # Le module ne sait pas toujours laquelle de ces trois raisons est la bonne.
        text = tr(
            "Rien n'est effacé. Soit ton PC ne donne pas la clé qui ouvre tes comptes, soit leur "
            "fichier est abîmé, soit il vient d'un Iris plus récent. Redémarre ton PC, puis rouvre "
            "Iris. Si rien ne change, mets Iris à jour. En dernier recours, tu peux repartir de "
            "zéro."
        )
        title = tr("Iris n'arrive pas à ouvrir tes comptes")
        return [build_message_card(self._theme, title, text, button)]

    def _start_over(self) -> None:
        question = tr(
            "L'ancien fichier sera mis de côté, pas effacé. Mais Iris ne saura sans doute plus "
            "le lire : il faudra importer tes relevés à nouveau."
        )
        # Pas `connection` : un coffre muet ne donne pas la clé de la banque non plus.
        if self._finance.agreement is not None:
            advice = tr("Si une banque était connectée, retire aussi ton accord sur son site.")
            question = f"{question} {advice}"
        title = tr("Repartir de zéro ?")
        is_agreed = confirm(self, title, question, tr("Repartir de zéro"), is_final=True)
        if is_agreed:
            self._change(self._finance.start_over)


def finance_tile(finance: FinanceControls) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil : les budgets dépassés, sinon ce qui est à classer."""
    tile = module_tile(finance.status)
    if finance.status is ModuleStatus.PAUSED or finance.state != READY:
        return tile
    month = finance.today.replace(day=1)
    # Dans toutes les devises : la tuile ne dit pas laquelle est montrée.
    totals = [
        total for currency in finance.currencies for total in finance.report(month, currency).totals
    ]
    if over := sum(1 for total in totals if total.excess):
        label = tr("budget dépassé") if over == 1 else tr("budgets dépassés")
        return replace(tile, metric=str(over), metric_label=label)
    if count := finance.unsorted_count:
        label = tr("opération à classer") if count == 1 else tr("opérations à classer")
        return replace(tile, metric=str(count), metric_label=label)
    return tile


def build_due_card(
    theme: Theme, finance: FinanceControls, on_open: Callable[[], None]
) -> QWidget | None:
    """Prévient sur l'Accueil d'un paiement des trois prochains jours, `None` s'il n'y en a pas.

    Aucun montant ici : l'Accueil se voit par-dessus l'épaule.

    Args:
        theme: Thème actif.
        finance: Le module.
        on_open: Appelé au clic sur « Voir ».
    """
    if finance.status is ModuleStatus.PAUSED:
        return None
    today = finance.today
    soon = [due for due in finance.upcoming if due.day <= today + _SOON]
    if not soon:
        return None
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    row = QHBoxLayout(card)
    row.setContentsMargins(18, 14, 18, 14)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    title = counted(len(soon), "{n} paiement à venir", "{n} paiements à venir")
    texts.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
    lines = [f"{due.name} · {when_text(due.day, today)}" for due in soon[:_DUES_SHOWN]]
    if (rest := len(soon) - _DUES_SHOWN) > 0:
        lines.append(tr("et {n} de plus").format(n=rest))
    for line in lines:
        texts.addWidget(make_paragraph(line, theme.slate_500, size=12))
    row.addLayout(texts, 1)
    see = quiet_button(theme, tr("Voir"))
    see.clicked.connect(lambda: on_open())
    row.addWidget(see)
    return card
