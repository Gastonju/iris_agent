"""Présentation d'Iris au tout premier lancement (étape 3 de la passation, 2026-12-17).

Entièrement QML (`shared/launcher/qml/Onboarding.qml`), comme le reste de la
fenêtre principale — remplace l'ancienne version QtWidgets page par page.
Ce fichier reste la seule couche Python : construit la fenêtre hôte, pousse
les ponts (thème, icônes, traductions, déplacement de fenêtre) et réagit au
signal `finished` du QML pour marquer la présentation comme vue.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMainWindow, QWidget

from shared.animation_preference import animations_enabled
from shared.app_autostart import (
    ensure_autostart_default_on_first_run,
    is_autostart_enabled,
    set_autostart_enabled,
)
from shared.app_paths import app_data_dir
from shared.i18n import SUPPORTED_LANGUAGES, tr, translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.constants import IRIS_MEMORY_DB_PATH
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.module_catalog import ModuleInfo, build_catalog
from shared.launcher.qml_icon_bridge import IconBridge
from shared.launcher.qml_translator_bridge import TranslatorBridge
from shared.ui_theme import icons
from shared.ui_theme.theme_bridge import ThemeBridge

WIZARD_WIDTH = 920
WIZARD_HEIGHT = 640
_ONBOARDING_MARKER_NAME = ".onboarding_shown"
_QML_DIR = Path(__file__).parent / "qml"
_ONBOARDING_QML = _QML_DIR / "Onboarding.qml"


def has_seen_onboarding(*, marker_path: Path | None = None) -> bool:
    """Indique si la présentation a déjà été vue (fichier marqueur, voir `app_autostart.py`).

    Args:
        marker_path: Fichier marqueur à utiliser (remplaçable en test).
            `None` (défaut en usage réel) utilise le marqueur sous `app_data_dir()`.
    """
    path = marker_path if marker_path is not None else app_data_dir() / _ONBOARDING_MARKER_NAME
    return path.exists()


def mark_onboarding_seen(*, marker_path: Path | None = None) -> None:
    """Marque la présentation comme vue, pour ne plus jamais la réafficher au lancement.

    Args:
        marker_path: Fichier marqueur à utiliser (remplaçable en test).
            `None` (défaut en usage réel) utilise le marqueur sous `app_data_dir()`.
    """
    path = marker_path if marker_path is not None else app_data_dir() / _ONBOARDING_MARKER_NAME
    path.touch()


def _module_state_label(module: ModuleInfo) -> str:
    """Libellé binaire (Disponible/En préparation) de l'écran "Les modules".

    Distinct de l'état 3 valeurs (Actif/Bientôt/Verrouillé) affiché sur
    l'écran d'accueil réel — la passation ne demande que deux états ici :
    "Seul Focus Guard est « Disponible ». Les autres sont « En préparation »."
    """
    return tr("Disponible") if module.is_active else tr("En préparation")


def _module_readiness_note(module: ModuleInfo) -> str:
    """Seconde ligne d'explication, selon que le module est prêt ou non."""
    if module.is_active:
        return tr("Le module disponible aujourd'hui.")
    return tr("Pas encore disponible : l'animation montre ce qu'il fera.")


def _build_modules_payload() -> dict[str, object]:
    """Construit les données de l'écran "Les modules" (étape 3 de la passation).

    `module_catalog.build_catalog()` reste la seule source (nom, plan, état,
    description) — jamais de texte recopié ou inventé ici.

    Returns:
        `{"groups": [...], "modules": [...]}` : `modules` est la liste à
        plat (ordre Free puis Pro puis Premium), indexée par `selectedIndex`
        côté QML ; `groups` reprend les mêmes dictionnaires de module,
        groupés par plan, pour l'affichage de la liste de gauche.
    """
    groups: list[dict[str, object]] = []
    flat_modules: list[dict[str, object]] = []
    index = 0
    for section in build_catalog():
        group_modules: list[dict[str, object]] = []
        for module in section.modules:
            entry: dict[str, object] = {
                "index": index,
                "key": module.key,
                "name": module.name,
                "icon": module.icon,
                "ready": module.is_active,
                "stateLabel": _module_state_label(module),
                "planLabel": f"{tr('Plan')} {module.plan.value}",
                "description": tr(module.long_description),
                "note": _module_readiness_note(module),
            }
            group_modules.append(entry)
            flat_modules.append(entry)
            index += 1
        groups.append({"planLabel": section.plan.value, "modules": group_modules})
    return {"groups": groups, "modules": flat_modules}


class _OnboardingWindowBridge(QObject):
    """Pont QML → Python pour les actions au niveau fenêtre (glissé-déplacer, langue).

    La fenêtre n'a pas de chrome natif (`FramelessWindowHint`) : la barre du
    haut dessinée en QML a besoin de déclencher un déplacement système, que
    seul Python peut demander (`QWindow.startSystemMove()`) — même principe
    que `TitleBar.mousePressEvent` côté widgets (`shared/launcher/widgets.py`).
    """

    def __init__(self, window: OnboardingWizard, parent: QObject | None = None) -> None:
        """Garde une référence vers la fenêtre hôte à déplacer.

        Args:
            window: Fenêtre top-level sur laquelle demander le déplacement.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._window = window

    @Slot()
    def requestMove(self) -> None:  # noqa: N802 - nom lu par QML
        """Démarre un déplacement système de la fenêtre (glissé-déplacer)."""
        handle = self._window.windowHandle()
        if handle is not None:
            handle.startSystemMove()

    @Slot(str)
    def requestLanguage(self, language: str) -> None:  # noqa: N802 - nom lu par QML
        """Change la langue affichée, après la fin de cet appel QML.

        Différé (`QTimer.singleShot`) : `OnboardingWizard.apply_language`
        reconstruit tout le QML, ce qui détruirait ce pont — donc le widget
        QML qui vient d'appeler ce slot — alors qu'il est encore sur la pile
        d'appels.

        Args:
            language: Code de langue demandé (voir `shared.i18n.SUPPORTED_LANGUAGES`).
        """
        QTimer.singleShot(0, lambda: self._window.apply_language(language))


class _OnboardingConsentBridge(QObject):
    """Pont QML → Python pour le consentement IA cloud (écran 3, "Un réglage").

    Écrit dès le clic sur un choix — pas besoin d'attendre "Continuer" (voir
    `OnboardingConsentScreen.qml`) — via le même `ConsentManager` que
    `classify_activity.py`, pour que Focus Guard respecte immédiatement le
    choix fait ici (opt-in strict, voir `security.md`).
    """

    def __init__(self, consent_manager: ConsentManager, parent: QObject | None = None) -> None:
        """Garde une référence vers le gestionnaire de consentements.

        Args:
            consent_manager: Cas d'usage partagé avec `classify_activity.py`.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._consent_manager = consent_manager

    @Slot(bool)
    def setCloudClassificationConsent(self, granted: bool) -> None:  # noqa: N802 - nom lu par QML
        """Enregistre le choix explicite de l'utilisateur.

        Args:
            granted: `True` si l'utilisateur accepte l'envoi à l'IA (Groq).
        """
        self._consent_manager.set_consent(
            ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=granted
        )


class _OnboardingReadyBridge(QObject):
    """Pont QML → Python pour l'écran 4 ("C'est prêt") : état de l'IA, lancement au démarrage.

    Les deux méthodes de lecture sont relues à chaque construction de
    `OnboardingReadyScreen.qml` par le `Loader` (voir `Onboarding.qml`), donc
    toujours à jour si l'utilisateur a changé le consentement ou l'autostart
    pendant cette même visite de la présentation — contrairement aux
    propriétés initiales (`animationsEnabled`, `modulesData`...), figées pour
    toute la durée de vie de la fenêtre.
    """

    def __init__(self, consent_manager: ConsentManager, parent: QObject | None = None) -> None:
        """Garde une référence vers le gestionnaire de consentements.

        Args:
            consent_manager: Cas d'usage partagé avec `_OnboardingConsentBridge`.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._consent_manager = consent_manager

    @Slot(result=str)
    def cloudConsentStatus(self) -> str:  # noqa: N802 - nom lu par QML
        """Statut actuel du consentement IA cloud (écran 3), pour la ligne d'état.

        Returns:
            `"granted"`, `"declined"` ou `"undecided"` (voir `ConsentStatus`).
        """
        return self._consent_manager.status(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION).value

    @Slot(result=bool)
    def isAutostartEnabled(self) -> bool:  # noqa: N802 - nom lu par QML
        """Indique si Iris est actuellement configuré pour se lancer au démarrage."""
        return is_autostart_enabled()

    @Slot(bool)
    def setAutostartEnabled(self, enabled: bool) -> None:  # noqa: N802 - nom lu par QML
        """Relaie la bascule vers le même réglage que le menu de l'icône système.

        Args:
            enabled: `True` pour lancer Iris au démarrage du système.
        """
        set_autostart_enabled(enabled)


class OnboardingWizard(QMainWindow):
    """Fenêtre de présentation, affichée une seule fois avant l'écran d'accueil."""

    completed = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: Path | None = None,
        office_hours: tuple[int, int],
    ) -> None:
        """Construit la présentation (couleurs du thème lues en QML, via `ThemeBridge`).

        Args:
            parent: Parent Qt optionnel.
            db_path: Fichier SQLite des consentements (voir `shared.iris_memory`).
                Remplaçable en test ; `None` (défaut en usage réel) utilise
                `IRIS_MEMORY_DB_PATH`, le même fichier que `classify_activity.py`.
            office_hours: `(heure de début, heure de fin)` affichées à l'écran
                "C'est prêt". Obligatoire plutôt que lu directement dans
                `modules.focus_guard.constants` ici : `shared/` ne doit jamais
                dépendre de `modules/` (sens unique, voir `.claude/CLAUDE.md`)
                — à l'appelant (`main.py`) de les fournir, depuis les
                constantes au tout premier lancement, ou depuis
                `FocusGuard.office_hours` lors d'une visite rejouée.
        """
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        # Fenêtre réellement transparente (pas un simple masque, qui ne
        # donnerait que des coins en escalier, jamais lissés) : le QML
        # dessine lui-même un rectangle arrondi (`Theme.card`, coins à 30 px)
        # sur un fond entièrement transparent — voir `_apply_transparent_clear_color`.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(WIZARD_WIDTH, WIZARD_HEIGHT)
        self._closing = False

        self.setWindowTitle(tr("Iris — bienvenue"))
        self.setWindowIcon(icons.build_app_icon())
        self._office_hours = office_hours

        # Idempotent (marqueur dédié) : sans effet si déjà appliqué, y
        # compris lors d'une présentation rejouée après le 1er lancement
        # (voir `main.py`). Avant la construction du QML pour que l'écran
        # "C'est prêt" affiche l'état réel, pas "jamais configuré" (retour
        # de la passation : "aujourd'hui elle l'active sans le dire").
        ensure_autostart_default_on_first_run()

        # Un seul `ConsentManager` pour toute la durée de vie de la fenêtre
        # (contrairement aux ponts, reconstruits à chaque changement de
        # langue) : rien dans son état ne dépend du QML, pas besoin de
        # retoucher le fichier SQLite à chaque fois.
        self._consent_manager = ConsentManager(
            SqliteConsentRepository(db_path if db_path is not None else IRIS_MEMORY_DB_PATH)
        )

        self._build_quick_widget()

    def _build_quick_widget(self, *, initial_step: int = 0) -> None:
        """Construit (ou reconstruit) le `QQuickWidget` et ses ponts QML.

        Appelée une première fois dans `__init__`, puis à nouveau par
        `apply_language` : `setCentralWidget` détruit l'ancien widget central
        et tout ce qui lui est rattaché (ponts compris, voir leur `parent=`),
        donc tout est reconstruit à neuf plutôt que mis à jour en place —
        seul moyen de forcer QML à relire les traductions dans la nouvelle
        langue (`Tr.translate(...)` n'est pas une liaison réactive).

        Args:
            initial_step: Étape à afficher dès la construction (préserve la
                progression de la visite lors d'un changement de langue).
        """
        self._quick_widget = QQuickWidget(self)
        # Références Python gardées sur `self` (jamais des variables locales) :
        # le moteur QML (côté C++) les référence encore après cette méthode, un
        # ramasse-miettes qui les détruirait avant casserait le QML (même
        # raison que `AccueilQmlWidget`, voir `qml_accueil_widget.py`).
        self._theme_bridge = ThemeBridge(parent=self._quick_widget)
        self._icon_bridge = IconBridge(parent=self._quick_widget)
        self._translator_bridge = TranslatorBridge(parent=self._quick_widget)
        self._window_bridge = _OnboardingWindowBridge(self, parent=self._quick_widget)
        self._consent_bridge = _OnboardingConsentBridge(
            self._consent_manager, parent=self._quick_widget
        )
        self._ready_bridge = _OnboardingReadyBridge(
            self._consent_manager, parent=self._quick_widget
        )
        context = self._quick_widget.engine().rootContext()
        context.setContextProperty("ThemeBridge", self._theme_bridge)
        context.setContextProperty("IconBridge", self._icon_bridge)
        context.setContextProperty("Tr", self._translator_bridge)
        context.setContextProperty("WindowBridge", self._window_bridge)
        context.setContextProperty("ConsentBridge", self._consent_bridge)
        context.setContextProperty("ReadyBridge", self._ready_bridge)
        self._quick_widget.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self._apply_transparent_clear_color()
        self._quick_widget.setInitialProperties(
            {
                "animationsEnabled": animations_enabled(),
                "modulesData": _build_modules_payload(),
                "currentStep": initial_step,
                "officeHoursStartH": self._office_hours[0],
                "officeHoursEndH": self._office_hours[1],
            }
        )
        self._quick_widget.setSource(QUrl.fromLocalFile(str(_ONBOARDING_QML)))
        self.setCentralWidget(self._quick_widget)

        root = self._quick_widget.rootObject()
        if root is not None:
            getattr(root, "finished").connect(self.close)

    def apply_language(self, language: str) -> None:
        """Change la langue affichée, en reconstruisant tout le QML.

        Appelée depuis QML via `_OnboardingWindowBridge.requestLanguage`. Une
        reconstruction est le seul moyen de forcer QML à relire les textes
        traduits (voir `_build_quick_widget`) ; la progression de la visite
        (`currentStep`) est préservée.

        Args:
            language: Code de langue (voir `shared.i18n.SUPPORTED_LANGUAGES`).
        """
        if language not in SUPPORTED_LANGUAGES:
            return
        translator.set_language(language)
        root = self._quick_widget.rootObject()
        current_step = int(root.property("currentStep")) if root is not None else 0
        self._build_quick_widget(initial_step=current_step)

    def _apply_transparent_clear_color(self) -> None:
        """Fond de la scène QtQuick entièrement transparent.

        Contrairement à `AccueilQmlWidget` (couleur du thème, fenêtre
        opaque), cette fenêtre doit laisser le QML dessiner lui-même ses
        coins arrondis (`Onboarding.qml`, coins à 30 px) sur un fond
        réellement transparent — une couleur d'effacement opaque couvrirait
        les quatre coins au lieu de les laisser transparents.
        """
        self._quick_widget.setClearColor(Qt.GlobalColor.transparent)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Marque la présentation comme vue, quelle que soit la façon dont elle se ferme."""
        if not self._closing:
            self._closing = True
            mark_onboarding_seen()
            self.completed.emit()
        super().closeEvent(event)
