"""Système de thèmes (palettes de couleurs) à bascule dynamique.

`colors.py` reste la palette historique "Clair" (source de vérité pour ses
propres valeurs, jamais modifiée). Ce module l'enveloppe dans un objet
`Theme` et ajoute trois autres palettes, plus un `ThemeManager` que les
fenêtres écoutent (signal `theme_changed`) pour se reconstruire à chaud
quand l'utilisateur change de thème — sans relancer l'application.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from shared.ui_theme import colors as _light


@dataclass(frozen=True)
class Theme:
    """Palette de couleurs complète pour l'interface PySide6 d'Iris."""

    name: str
    display_name: str
    # Teal — couleur de marque
    teal: str
    teal_light: str
    teal_lighter: str
    teal_pale: str
    teal_surface: str
    teal_surface_border: str
    teal_surface_border_strong: str
    teal_tint_active: str
    # Ambre — distractions / avertissements
    amber: str
    amber_dark: str
    amber_light: str
    amber_lighter: str
    amber_surface: str
    amber_surface_border: str
    amber_badge_bg: str
    # Vert — statut actif / plan Free
    green: str
    green_dark: str
    green_surface: str
    green_surface_border: str
    # Rouge — erreurs de validation
    red: str
    # Orange et bleu — fautes moyennes et légères
    orange: str
    blue: str
    # Ardoise — textes et fonds neutres
    slate_900: str
    slate_700: str
    slate_600: str
    slate_500: str
    slate_400: str
    slate_300: str
    slate_200: str
    slate_100: str
    slate_50: str
    # Fonds et bordures génériques
    bg_app: str
    bg_card: str
    border_card: str
    divider: str
    track_bg: str
    white: str
    # Module non codé (bientôt / verrouillé — même traitement visuel grisé)
    inactive_accent: str
    inactive_tint: str
    inactive_icon: str
    # Badges de plan
    plan_free_text: str
    plan_free_bg: str
    plan_pro_text: str
    plan_pro_bg: str
    plan_premium_text: str
    plan_premium_bg: str
    # Ascenseur
    scrollbar_thumb: str
    scrollbar_thumb_hover: str
    # Séries d'un graphique, dans cet ordre et jamais en boucle : deux voisines restent distinctes
    # pour une personne daltonienne, et chacune ressort sur `bg_card`.
    chart: tuple[str, ...]
    font_family: str = _light.FONT_FAMILY


LIGHT = Theme(
    name="light",
    display_name="Clair",
    teal=_light.TEAL,
    teal_light=_light.TEAL_LIGHT,
    teal_lighter=_light.TEAL_LIGHTER,
    teal_pale=_light.TEAL_PALE,
    teal_surface=_light.TEAL_SURFACE,
    teal_surface_border=_light.TEAL_SURFACE_BORDER,
    teal_surface_border_strong=_light.TEAL_SURFACE_BORDER_STRONG,
    teal_tint_active=_light.TEAL_TINT_ACTIVE,
    amber=_light.AMBER,
    amber_dark=_light.AMBER_DARK,
    amber_light=_light.AMBER_LIGHT,
    amber_lighter=_light.AMBER_LIGHTER,
    amber_surface=_light.AMBER_SURFACE,
    amber_surface_border=_light.AMBER_SURFACE_BORDER,
    amber_badge_bg=_light.AMBER_BADGE_BG,
    green=_light.GREEN,
    green_dark=_light.GREEN_DARK,
    green_surface=_light.GREEN_SURFACE,
    green_surface_border=_light.GREEN_SURFACE_BORDER,
    red=_light.RED,
    orange=_light.ORANGE,
    blue=_light.BLUE,
    slate_900=_light.SLATE_900,
    slate_700=_light.SLATE_700,
    slate_600=_light.SLATE_600,
    slate_500=_light.SLATE_500,
    slate_400=_light.SLATE_400,
    slate_300=_light.SLATE_300,
    slate_200=_light.SLATE_200,
    slate_100=_light.SLATE_100,
    slate_50=_light.SLATE_50,
    bg_app=_light.BG_APP,
    bg_card=_light.BG_CARD,
    border_card=_light.BORDER_CARD,
    divider=_light.DIVIDER,
    track_bg=_light.TRACK_BG,
    white=_light.WHITE,
    inactive_accent=_light.LOCKED_ACCENT,
    inactive_tint=_light.LOCKED_TINT,
    inactive_icon=_light.LOCKED_ICON,
    plan_free_text=_light.PLAN_FREE_TEXT,
    plan_free_bg=_light.PLAN_FREE_BG,
    plan_pro_text=_light.PLAN_PRO_TEXT,
    plan_pro_bg=_light.PLAN_PRO_BG,
    plan_premium_text=_light.PLAN_PREMIUM_TEXT,
    plan_premium_bg=_light.PLAN_PREMIUM_BG,
    scrollbar_thumb=_light.SLATE_300,
    scrollbar_thumb_hover=_light.SLATE_400,
    chart=("#0B9A8B", "#D07F0E", "#3B6FD4", "#D9604C", "#8A63C9", "#5E9E3A"),
)

DARK = Theme(
    name="dark",
    display_name="Sombre",
    teal="#2DD4BF",
    teal_light="#5EEAD4",
    teal_lighter="#99F6E4",
    teal_pale="#CCFBF1",
    teal_surface="#0F2E2B",
    teal_surface_border="#134E4A",
    teal_surface_border_strong="#115E59",
    teal_tint_active="#134E4A",
    amber="#FBBF24",
    amber_dark="#FCD34D",
    amber_light="#FDE68A",
    amber_lighter="#FEF3C7",
    amber_surface="#3A2E0A",
    amber_surface_border="#52400E",
    amber_badge_bg="#52400E",
    green="#4ADE80",
    green_dark="#86EFAC",
    green_surface="#0F2E1A",
    green_surface_border="#166534",
    red="#F87171",
    orange="#FBBF24",
    blue="#60A5FA",
    slate_900="#F1F5F9",
    slate_700="#E2E8F0",
    slate_600="#CBD5E1",
    slate_500="#94A3B8",
    slate_400="#64748B",
    slate_300="#475569",
    slate_200="#334155",
    slate_100="#1E293B",
    slate_50="#172033",
    bg_app="#0B1220",
    bg_card="#111827",
    border_card="#1F2937",
    divider="#1F2937",
    track_bg="#1F2937",
    white="#0B1220",
    inactive_accent="#64748B",
    inactive_tint="#1E293B",
    inactive_icon="#64748B",
    plan_free_text="#86EFAC",
    plan_free_bg="#14532D",
    plan_pro_text="#FCD34D",
    plan_pro_bg="#78350F",
    plan_premium_text="#E2E8F0",
    plan_premium_bg="#1E293B",
    scrollbar_thumb="#334155",
    scrollbar_thumb_hover="#475569",
    chart=("#1FA897", "#C98A1B", "#5B8DEF", "#E0705C", "#A27BE0", "#6FA33C"),
)

OCEAN = Theme(
    name="ocean",
    display_name="Océan",
    teal="#0369A1",
    teal_light="#0284C7",
    teal_lighter="#38BDF8",
    teal_pale="#7DD3FC",
    teal_surface="#F0F9FF",
    teal_surface_border="#E0F2FE",
    teal_surface_border_strong="#BAE6FD",
    teal_tint_active="#DBEAFE",
    amber=_light.AMBER,
    amber_dark=_light.AMBER_DARK,
    amber_light=_light.AMBER_LIGHT,
    amber_lighter=_light.AMBER_LIGHTER,
    amber_surface=_light.AMBER_SURFACE,
    amber_surface_border=_light.AMBER_SURFACE_BORDER,
    amber_badge_bg=_light.AMBER_BADGE_BG,
    green=_light.GREEN,
    green_dark=_light.GREEN_DARK,
    green_surface=_light.GREEN_SURFACE,
    green_surface_border=_light.GREEN_SURFACE_BORDER,
    red=_light.RED,
    orange=_light.ORANGE,
    blue=_light.BLUE,
    slate_900="#0C1B2A",
    slate_700="#1E3A5F",
    slate_600="#33597D",
    slate_500="#5B7FA6",
    slate_400="#8CA9C7",
    slate_300="#B7CBE0",
    slate_200="#DCE8F5",
    slate_100="#EEF4FB",
    slate_50="#F7FAFD",
    bg_app="#EAF2FA",
    bg_card="#FFFFFF",
    border_card="#DCE8F5",
    divider="#DCE8F5",
    track_bg="#EEF4FB",
    white="#FFFFFF",
    inactive_accent="#8CA9C7",
    inactive_tint="#EEF4FB",
    inactive_icon="#8CA9C7",
    plan_free_text=_light.PLAN_FREE_TEXT,
    plan_free_bg=_light.PLAN_FREE_BG,
    plan_pro_text=_light.PLAN_PRO_TEXT,
    plan_pro_bg=_light.PLAN_PRO_BG,
    plan_premium_text="#EEF4FB",
    plan_premium_bg="#0C1B2A",
    scrollbar_thumb="#B7CBE0",
    scrollbar_thumb_hover="#8CA9C7",
    chart=("#0284C7", "#D07F0E", "#0D9488", "#D9604C", "#8A63C9", "#5E9E3A"),
)

CONTRAST = Theme(
    name="contrast",
    display_name="Contraste élevé",
    teal="#00695C",
    teal_light="#00897B",
    teal_lighter="#26A69A",
    teal_pale="#80CBC4",
    teal_surface="#E0F2F1",
    teal_surface_border="#000000",
    teal_surface_border_strong="#000000",
    teal_tint_active="#B2DFDB",
    amber="#E65100",
    amber_dark="#BF360C",
    amber_light="#F57C00",
    amber_lighter="#FB8C00",
    amber_surface="#FFF3E0",
    amber_surface_border="#000000",
    amber_badge_bg="#FFE0B2",
    green="#1B5E20",
    green_dark="#0D3B10",
    green_surface="#E8F5E9",
    green_surface_border="#000000",
    red="#8B0000",
    orange="#A33B00",
    blue="#0D3B9E",
    slate_900="#000000",
    slate_700="#000000",
    slate_600="#1A1A1A",
    slate_500="#333333",
    slate_400="#4D4D4D",
    slate_300="#000000",
    slate_200="#000000",
    slate_100="#F0F0F0",
    slate_50="#FAFAFA",
    bg_app="#FFFFFF",
    bg_card="#FFFFFF",
    border_card="#000000",
    divider="#000000",
    track_bg="#E0E0E0",
    white="#FFFFFF",
    inactive_accent="#4D4D4D",
    inactive_tint="#F0F0F0",
    inactive_icon="#4D4D4D",
    plan_free_text="#0D3B10",
    plan_free_bg="#C8E6C9",
    plan_pro_text="#BF360C",
    plan_pro_bg="#FFCCBC",
    plan_premium_text="#FFFFFF",
    plan_premium_bg="#000000",
    scrollbar_thumb="#000000",
    scrollbar_thumb_hover="#333333",
    chart=("#00897B", "#C25A00", "#1E56C8", "#C2185B", "#7B3FB5", "#4F7A1F"),
)

THEMES: dict[str, Theme] = {theme.name: theme for theme in (LIGHT, DARK, OCEAN, CONTRAST)}
DEFAULT_THEME_NAME = LIGHT.name


class ThemeManager(QObject):
    """Registre du thème courant, avec signal Qt pour la bascule à chaud."""

    theme_changed = Signal(object)  # émet le nouveau `Theme`

    def __init__(self) -> None:
        """Initialise le gestionnaire sur le thème par défaut (Clair)."""
        super().__init__()
        self._current = THEMES[DEFAULT_THEME_NAME]

    @property
    def current(self) -> Theme:
        """Thème actuellement appliqué."""
        return self._current

    def set_theme(self, name: str) -> None:
        """Change le thème courant et notifie les abonnés.

        N'a aucun effet si `name` est inconnu ou déjà actif.

        Args:
            name: Nom interne du thème (clé de `THEMES`).
        """
        theme = THEMES.get(name)
        if theme is None or theme is self._current:
            return
        self._current = theme
        self.theme_changed.emit(theme)


theme_manager = ThemeManager()
