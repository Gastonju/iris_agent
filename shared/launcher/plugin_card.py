"""Ce que les plug-ins de la personne disent d'une société, sous sa fiche.

Rien n'y est d'Iris : la carte dit toujours qui a écrit quoi, et ce qui a été envoyé. Elle n'existe
pas tant qu'aucun plug-in n'est autorisé.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shared.ask_ai import PROBLEM_MESSAGES, AiProblem
from shared.i18n import tr, translator
from shared.launcher.plugins_controls import (
    DataSourceItem,
    MethodAnswerItem,
    MethodItem,
    PluginsControls,
    SourceToolItem,
)
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_LONGEST_QUESTION = 100
_FIELD_PX = 200

# Textes sources en français, à traduire avec `tr()`.
CODE_LABELS = {
    "ticker": "Son code en bourse, comme « AAPL »",
    "isin": "Son code ISIN",
    "name": "Son nom",
}
SOURCE_PROBLEMS = {
    "address": (
        "Cette adresse ne convient pas. Elle commence par « https:// », et la clé va dans son "
        "propre champ, jamais dans l'adresse."
    ),
    "offline": "Ce site ne répond pas. Vérifie l'adresse et ta connexion.",
    "key": "Ce site refuse ta clé, ou ton abonnement ne donne pas droit à cette demande.",
    "limit": "La limite de ton compte chez cette source est atteinte. Réessaie plus tard.",
    "unreadable": "Iris n'arrive pas à lire la réponse de ce site.",
    "nothing_usable": (
        "Ce site n'a aucun outil qu'Iris puisse employer : il en faut un qui se contente de lire, "
        "et à qui il suffit de nommer une société."
    ),
    "too_many": "Dix sources au plus. Débranches-en une d'abord.",
    "not_saved": "Iris n'a pas pu enregistrer cette source sur ce PC.",
}

Facts = Callable[[], Sequence[str]]


def build_plugin_cards(
    theme: Theme,
    plugins: PluginsControls,
    code: str,
    names: Mapping[str, str],
    facts: Facts | None = None,
) -> list[QWidget]:
    """La carte des plug-ins d'une société, ou rien si la personne n'en a autorisé aucun.

    Args:
        theme: Thème actif.
        plugins: Ce que la personne a branché.
        code: La société affichée.
        names: Façons connues de la nommer, parmi `CODE_LABELS`.
        facts: Donne sa fiche en morceaux, pour les méthodes. `None` si elle n'en a pas.
    """
    is_useful = plugins.sources.allowed or (facts is not None and plugins.methods.allowed)
    return [PluginCard(theme, plugins, code, names, facts)] if is_useful else []


class PluginCard(QWidget):
    """Les méthodes et les sources autorisées, et leur dernière réponse sur cette société."""

    def __init__(
        self,
        theme: Theme,
        plugins: PluginsControls,
        code: str,
        names: Mapping[str, str],
        facts: Facts | None,
    ) -> None:
        """Construit la carte (voir `build_plugin_cards`)."""
        super().__init__()
        self._theme, self._plugins, self._code = theme, plugins, code
        self._names, self._facts = names, facts
        # Ce que la personne a tapé, gardé quand la carte est refaite.
        self._typed: dict[tuple[str, str], str] = {}
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        plugins.methods.changed.connect(self._show)
        plugins.sources.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        theme, methods = self._theme, self._plugins.methods.allowed if self._facts else ()
        tools = self._plugins.sources.allowed
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_label(tr("Tes plug-ins"), color=theme.slate_900, size=15, bold=True))
        note = tr("Ce qui suit n'est pas écrit par Iris.")
        layout.addWidget(make_paragraph(note, theme.slate_600, size=12))
        if methods:
            self._add_methods(layout, methods)
        if tools:
            self._add_sources(layout, tools)
        self._body = swap_widget(self._layout, self._body, card)

    # ─── Méthodes ─────────────────────────────────────────────────────────────

    def _add_methods(self, layout: QVBoxLayout, methods: Sequence[MethodItem]) -> None:
        theme, reading = self._theme, self._plugins.methods.reading
        self._subtitle(layout, tr("Lire sa fiche avec une méthode"))
        is_here = reading is not None and reading.code == self._code
        for method in methods:
            row = QHBoxLayout()
            row.setSpacing(12)
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(make_paragraph(method.name, theme.slate_900, bold=True))
            if method.description:
                texts.addWidget(make_paragraph(method.description, theme.slate_600, size=12))
            row.addLayout(texts, 1)
            button = make_button(tr("Appliquer"), bg=theme.teal, fg=theme.white)
            button.setAccessibleName(tr("Appliquer « {name} »").format(name=method.name))
            button.clicked.connect(lambda _=False, key=method.key: self._read(key))
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
            layout.addLayout(row)
        if reading is None or not is_here:
            return
        if reading.problem is not None:
            text = tr(PROBLEM_MESSAGES[AiProblem(reading.problem)])
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        elif reading.answer is None:
            layout.addWidget(make_paragraph(tr("L'IA lit la fiche…"), theme.slate_600))
        else:
            self._add_answer(layout, reading.method.name, reading.answer)

    def _add_answer(self, layout: QVBoxLayout, method: str, answer: MethodAnswerItem) -> None:
        theme = self._theme
        note = tr(
            "Écrit par une IA d'après la fiche d'Iris, avec la méthode « {name} ». Chaque chiffre "
            "a été retrouvé dans la fiche, mais le raisonnement peut être faux : compare-le à ce "
            "qui est au-dessus."
        ).format(name=method)
        layout.addWidget(make_paragraph(note, theme.amber_dark, size=12))
        for part in answer.parts:
            if part.title:
                layout.addWidget(make_paragraph(part.title, theme.slate_900, bold=True))
            for sentence in part.sentences:
                layout.addWidget(_selectable(make_paragraph(sentence, theme.slate_700)))
        if answer.missing:
            text = tr("La méthode demande aussi, et la fiche ne dit pas : {list}.").format(
                list=" ; ".join(text.rstrip(".") for text in answer.missing)
            )
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        if answer.refused:
            text = tr(
                "Phrases retirées par Iris : {n}. Elles donnaient un chiffre absent de la fiche, "
                "un conseil ou un lien."
            ).format(n=len(answer.refused))
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))

    def _read(self, key: str) -> None:
        if self._facts is not None:
            facts, language = self._facts(), translator.language
            self._plugins.methods.read(key, self._code, facts, language)

    # ─── Sources ──────────────────────────────────────────────────────────────

    def _add_sources(
        self, layout: QVBoxLayout, tools: Sequence[tuple[DataSourceItem, SourceToolItem]]
    ) -> None:
        theme, reading = self._theme, self._plugins.sources.reading
        self._subtitle(layout, tr("Demander à une de tes sources"))
        note = tr("Le site ne reçoit que ta clé et ce qui est écrit dans la case.")
        layout.addWidget(make_paragraph(note, theme.slate_600, size=12))
        for source, tool in tools:
            layout.addLayout(self._question(source, tool))
        if reading is None or reading.code != self._code:
            return
        asked = tr("{tool} : « {sent} » envoyé à {source}.").format(
            tool=reading.tool, sent=reading.sent, source=reading.source
        )
        layout.addWidget(make_paragraph(asked, theme.slate_900, bold=True))
        if reading.problem is not None:
            text = tr(SOURCE_PROBLEMS[reading.problem])
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        elif reading.answer is None:
            layout.addWidget(make_paragraph(tr("Le site prépare sa réponse…"), theme.slate_600))
        else:
            note = tr(
                "Réponse de {source}, telle quelle. Iris ne l'a pas vérifiée et ne s'en sert dans "
                "aucun calcul."
            ).format(source=reading.source)
            layout.addWidget(make_paragraph(note, theme.amber_dark, size=12))
            layout.addWidget(_selectable(make_paragraph(reading.answer, theme.slate_700)))

    def _question(self, source: DataSourceItem, tool: SourceToolItem) -> QHBoxLayout:
        theme, place = self._theme, (source.key, tool.name)
        row = QHBoxLayout()
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(make_paragraph(tool.title, theme.slate_900, bold=True))
        texts.addWidget(make_paragraph(source.name, theme.slate_600, size=12))
        row.addLayout(texts, 1)
        field = make_text_field(theme, _LONGEST_QUESTION)
        field.setFixedWidth(_FIELD_PX)
        field.setText(self._typed.get(place, self._names.get(tool.wants, "")))
        label = tr(CODE_LABELS[tool.wants])
        field.setPlaceholderText(label)
        field.setToolTip(label)
        field.setAccessibleName(label)
        field.textEdited.connect(lambda text: self._typed.update({place: text}))
        row.addWidget(field, 0, Qt.AlignmentFlag.AlignTop)
        button = make_button(tr("Demander"), bg=theme.teal, fg=theme.white)
        button.setAccessibleName(tr("Demander « {name} »").format(name=tool.title))

        def ask() -> None:
            self._plugins.sources.ask(source.key, tool.name, field.text(), self._code)

        button.clicked.connect(ask)
        field.returnPressed.connect(ask)
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _subtitle(self, layout: QVBoxLayout, text: str) -> None:
        layout.addWidget(make_line(self._theme))
        layout.addWidget(make_label(text, color=self._theme.teal, size=13, bold=True))


def _selectable(label: QLabel) -> QLabel:
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label
