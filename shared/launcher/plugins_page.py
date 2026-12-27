"""Page « Plug-ins » du Portfolio : relier Claude, ajouter une méthode, brancher une source.

Iris marche sans aucun d'eux. Tout y est éteint tant que la personne ne l'allume pas, chaque accord
se donne à part, et se retire en un clic.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.module_screen import make_toggle
from shared.launcher.plugin_card import SOURCE_PROBLEMS
from shared.launcher.plugins_controls import (
    ClaudeControls,
    DataSourceItem,
    DataSourcesControls,
    MethodItem,
    MethodsControls,
    PluginsControls,
)
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_rich_text,
    make_text_field,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_METHODS_ADDRESS = "https://github.com/anthropics/financial-services"
_LONGEST_ADDRESS, _LONGEST_KEY = 300, 4_000

# Pourquoi un fichier ne devient pas une méthode (textes sources, à traduire avec `tr()`).
METHOD_PROBLEMS = {
    "unreadable": "Ce fichier ne se lit pas. Choisis un fichier texte, souvent « SKILL.md ».",
    "empty": "Ce fichier ne contient pas de consignes.",
    "too_long": "Cette méthode est trop longue pour l'IA d'Iris : 14 000 caractères au plus.",
    "already_there": "Tu as déjà cette méthode.",
    "too_many": "Trente méthodes au plus. Retires-en une d'abord.",
    "not_saved": "Iris n'a pas pu enregistrer cette méthode sur ce PC.",
}


class PluginsPage(QWidget):
    """Les trois sortes de plug-ins, une carte chacune."""

    def __init__(self, theme: Theme, plugins: PluginsControls) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            plugins: Ce que la personne a branché.
        """
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        intro = tr(
            "Iris marche sans aucun plug-in. Ceux que tu ajoutes restent éteints tant que tu ne "
            "les allumes pas, ne lancent aucun programme, et ne voient jamais tes montants ni tes "
            "quantités."
        )
        layout.addWidget(make_paragraph(intro, theme.slate_600))
        layout.addWidget(_ClaudeSection(theme, plugins.claude))
        layout.addWidget(_MethodsSection(theme, plugins.methods))
        layout.addWidget(_SourcesSection(theme, plugins.sources))
        layout.addStretch(1)


class _Section(QWidget):
    """Une carte, refaite quand son contenu change."""

    def __init__(self, theme: Theme, title: str, explanation: str) -> None:
        super().__init__()
        self._theme, self._title, self._explanation = theme, title, explanation
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._card = QWidget()
        self._outer.addWidget(self._card)

    def _show(self) -> None:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_label(self._title, color=theme.slate_900, size=15, bold=True))
        layout.addWidget(make_paragraph(self._explanation, theme.slate_600))
        self._fill(layout)
        self._card = swap_widget(self._outer, self._card, card)

    def _fill(self, layout: QVBoxLayout) -> None:
        raise NotImplementedError

    def _add_switch(
        self,
        layout: QVBoxLayout,
        title: str,
        note: str,
        is_on: bool,
        on_toggled: Callable[[bool], None],
        trailing: QWidget | None = None,
    ) -> None:
        """Ligne avec un nom, une explication et un interrupteur."""
        theme, row = self._theme, QHBoxLayout()
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(make_paragraph(title, theme.slate_900, bold=True))
        if note:
            texts.addWidget(make_paragraph(note, theme.slate_600, size=12))
        row.addLayout(texts, 1)
        toggle = make_toggle(theme, is_on, on_toggled)
        toggle.setAccessibleName(title)
        row.addWidget(toggle, 0, Qt.AlignmentFlag.AlignTop)
        if trailing is not None:
            row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)

    def _plain_button(self, text: str, on_click: Callable[[], None]) -> QPushButton:
        theme = self._theme
        button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
        button.clicked.connect(lambda: on_click())
        return button


class _ClaudeSection(_Section):
    """Laisser Claude Desktop lire les fiches d'Iris."""

    def __init__(self, theme: Theme, claude: ClaudeControls) -> None:
        super().__init__(
            theme,
            tr("Relier Iris à Claude"),
            tr(
                "Claude Desktop peut lire les fiches d'Iris, avec la source de chaque chiffre, et "
                "t'en faire un rapport. Tu utilises ton propre compte Claude : Iris n'y a pas "
                "accès."
            ),
        )
        self._claude = claude
        self._message = ""
        claude.changed.connect(self._show)
        self._show()

    def _fill(self, layout: QVBoxLayout) -> None:
        theme, claude = self._theme, self._claude
        if not claude.is_available:
            text = tr("Cette copie d'Iris ne peut pas être reliée à une autre app.")
            layout.addWidget(make_paragraph(text, theme.amber_dark))
            return
        if claude.reads_companies:
            layout.addWidget(make_line(theme))
            self._add_switch(
                layout,
                tr("Lire les fiches des sociétés"),
                tr("Les comptes publiés, les cours et leurs sources. Rien sur toi."),
                True,
                lambda _: self._cut(),
            )
            self._add_switch(
                layout,
                tr("Lire la répartition de ton portefeuille"),
                tr("En pourcentages seulement : ni montant, ni quantité, ni prix payé."),
                claude.reads_shares,
                self._choose_shares,
            )
        row = QHBoxLayout()
        row.setSpacing(8)
        if claude.reads_companies:
            row.addWidget(self._plain_button(tr("Installer dans Claude"), self._install))
            row.addWidget(self._plain_button(tr("Copier pour une autre app"), self._copy))
        else:
            link = make_button(tr("Relier à Claude"), bg=theme.teal, fg=theme.white)
            link.clicked.connect(lambda: self._link())
            row.addWidget(link)
        row.addStretch(1)
        layout.addLayout(row)
        if self._message:
            layout.addWidget(make_paragraph(self._message, theme.slate_600, size=12))

    def _link(self) -> None:
        question = tr(
            "Quand tu lui poseras une question, Claude pourra lire les fiches d'Iris. Ce qu'il lit "
            "part chez Anthropic, avec ton compte Claude. Ton portefeuille n'en fait pas partie. "
            "Claude te demandera de confirmer l'installation."
        )
        if confirm(self, tr("Relier Iris à Claude"), question, tr("Relier")):
            self._claude.allow_companies(True)
            self._install()

    def _install(self) -> None:
        path = self._claude.prepare()
        if path is None:
            self._say(tr("Iris n'a pas pu écrire le fichier d'installation."))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self._say(
            tr(
                "Claude s'ouvre et te demande de confirmer. Si rien ne s'ouvre, installe ce "
                "fichier depuis Claude Desktop : Réglages, Extensions, Paramètres avancés, "
                "Installer une extension.\n{path}"
            ).format(path=path)
        )

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self._claude.settings_text)
        self._say(
            tr(
                "Réglages copiés. Colle-les dans les réglages « MCP » de l'autre app : elle lira "
                "les mêmes choses que Claude, avec les mêmes accords."
            )
        )

    def _choose_shares(self, granted: bool) -> None:
        question = tr(
            "La part de chaque titre, tes devises et ton risque partiront chez Anthropic quand tu "
            "poseras une question sur ton portefeuille. Tes montants et tes quantités restent sur "
            "ce PC."
        )
        title = tr("Lire la répartition de ton portefeuille")
        if granted and not confirm(self, title, question, tr("Autoriser")):
            self._show()
            return
        self._claude.allow_shares(granted)

    def _cut(self) -> None:
        self._message = tr(
            "Accès coupé : Claude ne peut plus rien lire dans Iris. Pour finir, retire l'extension "
            "« Iris » dans les réglages de Claude."
        )
        self._claude.allow_companies(False)

    def _say(self, message: str) -> None:
        self._message = message
        self._show()


class _MethodsSection(_Section):
    """Les méthodes d'analyse écrites par quelqu'un d'autre."""

    def __init__(self, theme: Theme, methods: MethodsControls) -> None:
        super().__init__(
            theme,
            tr("Méthodes d'analyse"),
            tr(
                "Un texte qui dit comment lire une société. L'IA d'Iris l'applique à la fiche. "
                "Iris retire les phrases où il reconnaît un chiffre absent de la fiche, un conseil "
                "ou un lien, mais ce contrôle ne voit pas tout."
            ),
        )
        self._methods = methods
        self._problem = ""
        methods.changed.connect(self._show)
        self._show()

    def _fill(self, layout: QVBoxLayout) -> None:
        theme = self._theme
        for method in self._methods.all:
            layout.addWidget(make_line(theme))
            self._add_method(layout, method)
        if self._problem:
            layout.addWidget(make_paragraph(self._problem, theme.red))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self._plain_button(tr("Ajouter une méthode"), self._choose_file))
        where = (
            f'<a href="{_METHODS_ADDRESS}" style="color: {theme.teal}">'
            f"{escape(tr('Celles publiées par Anthropic, sous licence libre'))}</a>"
        )
        row.addWidget(make_rich_text(where, theme.slate_600, size=12), 1)
        layout.addLayout(row)

    def _add_method(self, layout: QVBoxLayout, method: MethodItem) -> None:
        licence = (
            tr("Licence : {name}").format(name=method.licence)
            if method.licence
            else tr("Son auteur ne dit pas sous quelle licence.")
        )
        remove = self._plain_button(tr("Retirer"), lambda: self._methods.remove(method.key))
        self._add_switch(
            layout,
            method.name,
            "\n".join(text for text in (method.description, licence) if text),
            method.allowed_on is not None,
            lambda granted: self._allow(method, granted),
            remove,
        )

    def _choose_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, tr("Ajouter une méthode"), "", tr("Méthodes (*.md *.txt)")
        )
        if chosen:
            problem = self._methods.add(Path(chosen))
            self._problem = "" if problem is None else tr(METHOD_PROBLEMS[problem])
            self._show()

    def _allow(self, method: MethodItem, granted: bool) -> None:
        question = tr(
            "Quand tu cliqueras sur « Appliquer » sous une fiche, le texte de cette méthode et la "
            "fiche publique de la société partiront à l'IA d'Iris (Groq). Ton portefeuille n'est "
            "jamais envoyé. Iris n'a pas vérifié cette méthode."
        )
        title = tr("Autoriser « {name} »").format(name=method.name)
        if granted and not confirm(self, title, question, tr("Autoriser")):
            self._show()
            return
        self._methods.allow(method.key, granted)


class _SourcesSection(_Section):
    """Les sources de données branchées avec le compte de la personne."""

    def __init__(self, theme: Theme, sources: DataSourcesControls) -> None:
        super().__init__(
            theme,
            tr("Tes sources de données"),
            tr(
                "Si tu as un compte chez un fournisseur de données, Iris peut lui poser une "
                "question sur une société. Son site donne une adresse « MCP » et une clé. Ta clé "
                "reste dans le coffre de ton système, et n'est envoyée qu'à lui."
            ),
        )
        self._sources = sources
        self._address = self._key = ""
        self._known = {source.key for source in sources.all}
        sources.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        keys = {source.key for source in self._sources.all}
        if keys - self._known:
            # La source est branchée : sa clé n'a plus à rester à l'écran.
            self._address = self._key = ""
        self._known = keys
        super()._show()

    def _fill(self, layout: QVBoxLayout) -> None:
        theme, sources = self._theme, self._sources
        for source in sources.all:
            layout.addWidget(make_line(theme))
            self._add_source(layout, source)
        layout.addWidget(make_line(theme))
        row = QHBoxLayout()
        row.setSpacing(8)
        address = make_text_field(theme, _LONGEST_ADDRESS)
        address.setText(self._address)
        address.setPlaceholderText(tr("Adresse, comme https://…/mcp"))
        address.setAccessibleName(tr("Adresse de la source"))
        address.textEdited.connect(lambda text: setattr(self, "_address", text))
        key = make_text_field(theme, _LONGEST_KEY)
        key.setText(self._key)
        key.setEchoMode(QLineEdit.EchoMode.Password)
        key.setPlaceholderText(tr("Ta clé"))
        key.setAccessibleName(tr("Ta clé"))
        key.textEdited.connect(lambda text: setattr(self, "_key", text))
        add = make_button(
            tr("Connexion…") if sources.is_connecting else tr("Brancher"),
            bg=theme.teal,
            fg=theme.white,
        )
        add.setEnabled(not sources.is_connecting)
        add.clicked.connect(lambda: sources.add(self._address, self._key))
        row.addWidget(address, 2)
        row.addWidget(key, 1)
        row.addWidget(add)
        layout.addLayout(row)
        if sources.problem is not None:
            layout.addWidget(make_paragraph(tr(SOURCE_PROBLEMS[sources.problem]), theme.red))
        note = tr(
            "Iris n'a aucun lien avec ces sites et n'en a pas besoin. Leur prix et leurs "
            "conditions ne dépendent que d'eux."
        )
        layout.addWidget(make_paragraph(note, theme.slate_500, size=11))

    def _add_source(self, layout: QVBoxLayout, source: DataSourceItem) -> None:
        theme, row = self._theme, QHBoxLayout()
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(make_paragraph(source.name, theme.teal, bold=True))
        note = tr("Allume seulement ce que tu veux pouvoir lui demander.")
        texts.addWidget(make_paragraph(note, theme.slate_600, size=12))
        row.addLayout(texts, 1)
        remove = self._plain_button(tr("Débrancher"), lambda: self._sources.remove(source.key))
        row.addWidget(remove, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        for tool in source.tools:
            allow = partial(self._sources.allow, source.key, tool.name)
            is_on = tool.allowed_on is not None
            self._add_switch(layout, tool.title, tool.description, is_on, allow)
