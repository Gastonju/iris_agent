"""Noms des pays en français : les sources les donnent en anglais."""

from __future__ import annotations

from shared.i18n import translator

_FRENCH = {
    "Argentina": "Argentine",
    "Australia": "Australie",
    "Austria": "Autriche",
    "Bahrain": "Bahreïn",
    "Belgium": "Belgique",
    "Bermuda": "Bermudes",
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
    "Finland": "Finlande",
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
    "Netherlands": "Pays-Bas",
    "New Zealand": "Nouvelle-Zélande",
    "Norway": "Norvège",
    "Peru": "Pérou",
    "Poland": "Pologne",
    "Romania": "Roumanie",
    "Russia": "Russie",
    "Saudi Arabia": "Arabie saoudite",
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
    "Vietnam": "Viêt Nam",
}


def country_name(english: str) -> str:
    """Nom d'un pays dans la langue d'Iris. Un pays inconnu garde son nom anglais.

    Args:
        english: Son nom en anglais, tel que la source l'écrit.
    """
    return _FRENCH.get(english, english) if translator.language == "fr" else english
