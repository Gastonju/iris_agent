"""Noms des pays en français : les sources les donnent en anglais."""

from __future__ import annotations

from PySide6.QtCore import QLocale

from shared.i18n import translator

_FRENCH = {
    "Albania": "Albanie",
    "Argentina": "Argentine",
    "Armenia": "Arménie",
    "Australia": "Australie",
    "Austria": "Autriche",
    "Bahrain": "Bahreïn",
    "Belgium": "Belgique",
    "Bermuda": "Bermudes",
    "Bosnia and Herzegovina": "Bosnie-Herzégovine",
    "Brazil": "Brésil",
    "British Virgin Islands": "Îles Vierges britanniques",
    "Bulgaria": "Bulgarie",
    "Cambodia": "Cambodge",
    "Cayman Islands": "Îles Caïmans",
    "Chile": "Chili",
    "China": "Chine",
    "Colombia": "Colombie",
    "Croatia": "Croatie",
    "Cyprus": "Chypre",
    "Czech Republic": "Tchéquie",
    "Denmark": "Danemark",
    "Egypt": "Égypte",
    "Estonia": "Estonie",
    "Faroe Islands": "Îles Féroé",
    "Finland": "Finlande",
    "Georgia": "Géorgie",
    "Germany": "Allemagne",
    "Greece": "Grèce",
    "Guernsey": "Guernesey",
    "Hungary": "Hongrie",
    "Iceland": "Islande",
    "India": "Inde",
    "Indonesia": "Indonésie",
    "Ireland": "Irlande",
    "Isle of Man": "Île de Man",
    "Israel": "Israël",
    "Italy": "Italie",
    "Japan": "Japon",
    "Jordan": "Jordanie",
    "Kuwait": "Koweït",
    "Latvia": "Lettonie",
    "Lithuania": "Lituanie",
    "Macau": "Macao",
    "Malaysia": "Malaisie",
    "Malta": "Malte",
    "Mexico": "Mexique",
    "Moldova": "Moldavie",
    "Montenegro": "Monténégro",
    "Netherlands": "Pays-Bas",
    "New Zealand": "Nouvelle-Zélande",
    "North Macedonia": "Macédoine du Nord",
    "Norway": "Norvège",
    "Peru": "Pérou",
    "Poland": "Pologne",
    "Romania": "Roumanie",
    "Russia": "Russie",
    "Saudi Arabia": "Arabie saoudite",
    "Serbia": "Serbie",
    "Singapore": "Singapour",
    "Slovakia": "Slovaquie",
    "Slovenia": "Slovénie",
    "South Africa": "Afrique du Sud",
    "South Korea": "Corée du Sud",
    "Spain": "Espagne",
    "Sweden": "Suède",
    "Switzerland": "Suisse",
    "Taiwan": "Taïwan",
    "Thailand": "Thaïlande",
    "Turkey": "Turquie",
    "United Arab Emirates": "Émirats arabes unis",
    "United Kingdom": "Royaume-Uni",
    "United States": "États-Unis",
    "Vietnam": "Viêt Nam",
}


# Qt donne à ces pays un nom que presque personne n'emploie.
_USUAL = {
    "Czechia": "Czech Republic",
    "Hong Kong SAR China": "Hong Kong",
    "Türkiye": "Turkey",
}


def country_of(code: str) -> str:
    """Nom d'un pays dans la langue d'Iris, d'après son code.

    Args:
        code: Ses deux lettres, comme `FR`. Un code inconnu est rendu tel quel.
    """
    territory = QLocale.codeToTerritory(code)
    if territory is QLocale.Country.AnyTerritory:
        return code
    english = QLocale.territoryToString(territory)
    return country_name(_USUAL.get(english, english))


def country_name(english: str) -> str:
    """Nom d'un pays dans la langue d'Iris. Un pays inconnu garde son nom anglais.

    Args:
        english: Son nom en anglais, tel que la source l'écrit.
    """
    return _FRENCH.get(english, english) if translator.language == "fr" else english
