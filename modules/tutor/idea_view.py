"""Une idée du cours, telle qu'elle s'affiche dans la carte, le guide et les leçons."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout

from modules.tutor.lesson import IdeaLesson
from modules.tutor.outline import Idea, IdeaKind
from modules.tutor.parts import serif_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import text_label
from shared.ui_theme.theme import theme_manager

# Textes sources en français, à traduire avec `tr()`.
KIND_LABELS = {
    IdeaKind.DEFINITION: "Définition",
    IdeaKind.RESULT: "À retenir",
    IdeaKind.METHOD: "Méthode",
    IdeaKind.FORMULA: "Formule",
    IdeaKind.CAUSE: "Explication",
    IdeaKind.CONDITION: "Condition",
    IdeaKind.PITFALL: "Piège",
    IdeaKind.FACT: "À retenir",
}


def add_idea(
    column: QVBoxLayout,
    idea: Idea,
    *,
    title_px: int,
    is_numbered: bool,
    lesson: IdeaLesson | None = None,
) -> None:
    """Ajoute une idée : sa sorte, son nom, ce qu'il faut retenir, sa formule et sa source.

    Args:
        column: Colonne où l'ajouter.
        idea: Idée à montrer.
        title_px: Taille de son nom.
        is_numbered: Les pages du cours ont un vrai numéro.
        lesson: Explication à lire avant ce qu'il faut retenir, `None` sans explication.
    """
    theme = theme_manager.current
    color = theme.amber_dark if idea.kind is IdeaKind.PITFALL else theme.teal
    column.addWidget(text_label(tr(KIND_LABELS[idea.kind]), color, 12, bold=True))
    column.addWidget(serif_label(idea.title, title_px))
    # La formule, puis le sens de chaque lettre sur sa ligne.
    formula = idea.formula.replace(" ; ", "\n")
    if lesson is None:
        column.addWidget(text_label(idea.text, theme.slate_700, 13))
        if formula:
            box, inside = tinted_card(theme.slate_100)
            inside.addWidget(text_label(formula, theme.slate_900, 13))
            column.addWidget(box)
    else:
        column.addWidget(text_label(lesson.text, theme.slate_700, 13))
        box, inside = tinted_card(theme.teal_surface, theme.teal_surface_border)
        inside.addWidget(text_label(tr("À savoir par cœur"), theme.teal, 12, bold=True))
        for text in filter(None, (idea.text, formula)):
            inside.addWidget(text_label(text, theme.slate_900, 13))
        column.addWidget(box)
        if lesson.memory:
            memory = tr("Pour t'en souvenir : {text}").format(text=lesson.memory)
            column.addWidget(text_label(memory, theme.slate_600, 13))
    source = _source(idea, is_numbered=is_numbered)
    if source:
        column.addWidget(text_label(source, theme.slate_500, 12))


def _source(idea: Idea, *, is_numbered: bool) -> str:
    """Où l'idée se trouve dans le cours, avec sa phrase. Vide si Iris ne le sait pas."""
    quote = f"« {idea.source} »" if idea.source else ""
    if not idea.page or not is_numbered:
        return quote
    page = tr("page {page}").format(page=idea.page)
    if not quote:
        return tr("Dans ton cours, {page}").format(page=page)
    return tr("Dans ton cours, {page} : {text}").format(page=page, text=quote)
