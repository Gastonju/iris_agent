"""Couleur et nom de chaque gravité, les mêmes dans l'application, la pastille et le panneau."""

from __future__ import annotations

from modules.writing_coach.faults import Severity
from shared.ui_theme.theme import Theme

# Textes sources en français, à traduire avec `tr()`.
SEVERITY_NAMES = {
    Severity.TONE: "Ton trop familier",
    Severity.SERIOUS: "Faute grave",
    Severity.MEDIUM: "Faute moyenne",
    Severity.LIGHT: "Faute légère",
}


def severity_color(severity: Severity, theme: Theme) -> str:
    """Rouge, orange ou bleu, du plus grave au plus léger. Jaune pour le ton."""
    return {
        Severity.TONE: theme.amber_light,
        Severity.SERIOUS: theme.red,
        Severity.MEDIUM: theme.orange,
        Severity.LIGHT: theme.blue,
    }[severity]
