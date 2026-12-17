"""Pont Qt exposant les traductions FR/EN d'Iris aux fichiers QML.

Même principe que `qml_icon_bridge.IconBridge` : les fichiers QML de
`shared/launcher/qml/` affichent plusieurs textes fixes (titres de carte,
légendes "concentré"/"distrait"...) répétés dans plusieurs composants —
`shared.i18n.tr` reste l'unique dictionnaire de traduction, jamais recopié
ni retraduit ici.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Slot

from shared.i18n import tr, translator


class TranslatorBridge(QObject):
    """Expose `shared.i18n.tr` au QML, pour les textes fixes non pilotés par les données."""

    # Nommées `translate`/`translateFormat`, jamais `tr` : `QObject` définit déjà
    # une méthode statique `tr()` (mécanisme Qt Linguist, signature différente)
    # — la masquer romprait sa signature (même raison que `Translator.translate`,
    # voir `shared/i18n/translator.py`).
    @Slot(str, result=str)
    def translate(self, text: str) -> str:
        """Traduit un texte fixe (sans paramètre) vers la langue courante.

        Args:
            text: Texte source, en français.

        Returns:
            Le texte traduit, ou `text` tel quel en français ou sans traduction connue.
        """
        return tr(text)

    @Slot(str, "QVariantMap", result=str)
    def translateFormat(self, text: str, values: dict[str, object]) -> str:
        """Traduit un texte avec des paramètres `{nom}`, puis les substitue.

        Args:
            text: Texte source avec des espaces réservés `{nom}`, en français.
            values: Valeurs à substituer dans les espaces réservés.

        Returns:
            Le texte traduit et complété.
        """
        return tr(text).format(**values)

    @Slot(result=str)
    def currentLanguage(self) -> str:  # noqa: N802 - nom lu par QML
        """Langue actuellement affichée (lue une fois, à la construction du QML).

        Pas de signal de changement : un changement de langue reconstruit tout
        le QML (voir `OnboardingWizard.apply_language`), donc cette valeur est
        toujours à jour au moment où QML la lit.

        Returns:
            Le code de langue courant (voir `shared.i18n.SUPPORTED_LANGUAGES`).
        """
        return translator.language
