"""Palette de couleurs partagée par les fenêtres PySide6 d'Iris.

Reprend telles quelles les couleurs du design "Accueil Iris" (direction
1b — Focus d'abord) pour garantir la cohérence visuelle entre écrans.
"""

# Teal — couleur de marque
TEAL = "#0F766E"
TEAL_LIGHT = "#14B8A6"
TEAL_LIGHTER = "#2DD4BF"
TEAL_PALE = "#5EEAD4"
TEAL_SURFACE = "#F0FDFA"
TEAL_SURFACE_BORDER = "#DEF6F1"
TEAL_SURFACE_BORDER_STRONG = "#CCFBF1"
TEAL_TINT_ACTIVE = "#CBFBF0"

# Ambre — distractions / avertissements
AMBER = "#F59E0B"
AMBER_DARK = "#B45309"
AMBER_LIGHT = "#FBBF24"
AMBER_LIGHTER = "#FCD34D"
AMBER_SURFACE = "#FFFBEB"
AMBER_SURFACE_BORDER = "#FCEFC7"
AMBER_BADGE_BG = "#FEF3C7"

# Vert — statut actif / plan Free
GREEN = "#16A34A"
GREEN_DARK = "#15803D"
GREEN_SURFACE = "#F0FDF4"
GREEN_SURFACE_BORDER = "#DCFCE7"

# Ardoise — textes et fonds neutres
SLATE_900 = "#0F172A"
SLATE_700 = "#334155"
SLATE_600 = "#475569"
SLATE_500 = "#64748B"
SLATE_400 = "#94A3B8"
SLATE_300 = "#B4BECB"
SLATE_200 = "#E2E8F0"
SLATE_100 = "#F1F5F9"
SLATE_50 = "#F8FAFC"

# Fonds et bordures génériques
BG_APP = "#F5F7FA"
BG_CARD = "#FFFFFF"
BORDER_CARD = "#E7EDF3"
DIVIDER = "#E9EEF3"
TRACK_BG = "#EEF2F6"
WHITE = "#FFFFFF"

# État "verrouillé" (modules hors plan)
LOCKED_ICON = "#B4BECB"
LOCKED_ACCENT = "#9AA6B4"
LOCKED_TINT = "#EEF2F6"
LOCKED_BADGE_BG = "#0F172A"
LOCKED_BADGE_TEXT = "#F1F5F9"

# État "bientôt disponible"
SOON_ACCENT = "#0D9488"
SOON_TINT = "#E4FAF4"

# Badges de plan (Free / Pro / Premium)
PLAN_FREE_TEXT = GREEN_DARK
PLAN_FREE_BG = GREEN_SURFACE_BORDER
PLAN_PRO_TEXT = "#92400E"
PLAN_PRO_BG = "#FEF0CC"
PLAN_PREMIUM_TEXT = LOCKED_BADGE_TEXT
PLAN_PREMIUM_BG = LOCKED_BADGE_BG

# Alerte Focus Guard, niveau 3 ("dernier rappel") — couleurs fixes, choisies
# indépendamment du thème actif : ce niveau doit rester aussi sombre/urgent
# en thème Sombre qu'en thème Clair (contrairement aux niveaux 1-2, qui
# réutilisent les champs `Theme` existants et suivent donc le thème actif).
AMBER_ALERT_TEXT = "#1A1203"
AMBER_ALERT_TEXT_SECONDARY = "#3D2A05"
AMBER_ALERT_PUPIL_TEXT = "#FFD27A"
AMBER_ALERT_LASHES_OFF_OPACITY = 0.20
AMBER_ALERT_BUTTON_OUTLINE_OPACITY = 0.55

FONT_FAMILY = "Segoe UI"
