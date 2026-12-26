"""Grand thème d'une société, pour ne montrer que ceux qui intéressent la personne.

C'est le seul réglage : il cache des idées, il n'en change aucune et n'en ajoute pas.
"""

from __future__ import annotations

from enum import StrEnum


class Theme(StrEnum):
    """Thèmes proposés, dans l'ordre où ils sont affichés."""

    ELECTRONICS = "electronics"
    SOFTWARE = "software"
    HEALTH = "health"
    ENERGY = "energy"
    INDUSTRY = "industry"
    MATERIALS = "materials"
    CONSUMER = "consumer"
    TRANSPORT = "transport"
    MEDIA = "media"
    OTHER = "other"


# Codes SIC de chaque thème. Le premier intervalle qui convient l'emporte.
_THEME_OF_CODES = (
    (range(2830, 2840), Theme.HEALTH),  # Médicaments.
    (range(3840, 3860), Theme.HEALTH),  # Matériel médical.
    (range(5047, 5048), Theme.HEALTH),
    (range(5122, 5123), Theme.HEALTH),
    (range(5912, 5913), Theme.HEALTH),  # Pharmacies.
    (range(8000, 8100), Theme.HEALTH),
    (range(8731, 8732), Theme.HEALTH),  # Laboratoires de recherche.
    (range(7370, 7380), Theme.SOFTWARE),
    (range(3559, 3560), Theme.ELECTRONICS),  # Machines qui fabriquent les puces.
    (range(3570, 3580), Theme.ELECTRONICS),
    (range(3650, 3680), Theme.ELECTRONICS),
    (range(3820, 3830), Theme.ELECTRONICS),  # Instruments de mesure.
    (range(1200, 1400), Theme.ENERGY),
    (range(2900, 3000), Theme.ENERGY),
    (range(3533, 3534), Theme.ENERGY),  # Matériel de forage.
    (range(4610, 4620), Theme.ENERGY),
    (range(4900, 4950), Theme.ENERGY),  # Électricité, gaz et eau.
    (range(4991, 4992), Theme.ENERGY),
    (range(1000, 1200), Theme.MATERIALS),
    (range(1400, 1500), Theme.MATERIALS),
    (range(2400, 2500), Theme.MATERIALS),  # Bois.
    (range(2600, 2700), Theme.MATERIALS),  # Papier et emballage.
    (range(2840, 2850), Theme.CONSUMER),  # Savons et cosmétiques.
    (range(2800, 2900), Theme.MATERIALS),
    (range(3200, 3400), Theme.MATERIALS),  # Verre, ciment, métaux.
    (range(3711, 3800), Theme.TRANSPORT),
    (range(4000, 4800), Theme.TRANSPORT),
    (range(2700, 2800), Theme.MEDIA),
    (range(4800, 4900), Theme.MEDIA),
    (range(7310, 7320), Theme.MEDIA),
    (range(7810, 7850), Theme.MEDIA),
    (range(1500, 1800), Theme.INDUSTRY),
    (range(3400, 3700), Theme.INDUSTRY),
    (range(3800, 3840), Theme.INDUSTRY),
    (range(4950, 4960), Theme.INDUSTRY),  # Déchets.
    (range(8711, 8712), Theme.INDUSTRY),  # Ingénierie.
    (range(100, 1000), Theme.CONSUMER),
    (range(2000, 4000), Theme.CONSUMER),
    (range(5000, 6000), Theme.CONSUMER),
    (range(7000, 7300), Theme.CONSUMER),
    (range(7800, 8000), Theme.CONSUMER),
    (range(8200, 8300), Theme.CONSUMER),  # Écoles.
)


def identify_theme(sic: str) -> Theme:
    """Range une société dans un thème, d'après le code de son métier.

    Args:
        sic: Son code SIC, vide s'il est inconnu.
    """
    if not sic.isdecimal():
        return Theme.OTHER
    code = int(sic)
    return next((theme for codes, theme in _THEME_OF_CODES if code in codes), Theme.OTHER)
