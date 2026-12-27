"""Présentation d'Iris au tout premier lancement (étape 3 de la passation, 2026-12-17).

Entièrement QML (`shared/launcher/qml/Onboarding.qml`), comme le reste de la
fenêtre principale — remplace l'ancienne version QtWidgets page par page.
Ce fichier reste la seule couche Python : construit la fenêtre hôte, pousse
les ponts (thème, icônes, traductions, déplacement de fenêtre) et réagit au
signal `finished` du QML pour marquer la présentation comme vue.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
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
from shared.launcher.ai_uses import AiUse, ai_uses_of
from shared.launcher.module_catalog import (
    ModuleInfo,
    PlanSection,
    build_catalog,
    supported_modules,
)
from shared.launcher.qml_icon_bridge import IconBridge
from shared.launcher.qml_translator_bridge import TranslatorBridge
from shared.ui_theme import icons
from shared.ui_theme.theme_bridge import ThemeBridge

WIZARD_WIDTH = 920
WIZARD_HEIGHT = 640
# Écran « L'IA » (voir `aiStep` dans `Onboarding.qml`).
AI_STEP = 2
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


def first_step_to_show(
    *, marker_path: Path | None = None, db_path: Path | None = None
) -> int | None:
    """Indique par quel écran ouvrir la présentation avant de démarrer Iris.

    Args:
        marker_path: Voir `has_seen_onboarding`.
        db_path: Fichier SQLite des consentements (remplaçable en test).

    Returns:
        Le premier écran au tout premier lancement. L'écran « L'IA » si un module a besoin
        d'un accord jamais demandé (après une mise à jour). `None` s'il n'y a rien à montrer.
    """
    if not has_seen_onboarding(marker_path=marker_path):
        return 0
    return AI_STEP if _unanswered(_consent_manager(db_path)) else None


def _consent_manager(db_path: Path | None) -> ConsentManager:
    return ConsentManager(SqliteConsentRepository(db_path or IRIS_MEMORY_DB_PATH))


def _catalog() -> tuple[PlanSection, ...]:
    return build_catalog(supported_modules())


def _available_ai_uses() -> list[tuple[ModuleInfo, AiUse]]:
    return ai_uses_of(module for section in _catalog() for module in section.modules)


def _unanswered(consent_manager: ConsentManager) -> list[ConsentFeature]:
    """Accords à demander : aucune réponse, et rien d'activé par défaut."""
    return [
        use.feature
        for _module, use in _available_ai_uses()
        if consent_manager.needs_answer(use.feature)
    ]


def _module_state_label(module: ModuleInfo) -> str:
    """Libellé binaire (Disponible/En préparation) de l'écran "Les modules".

    Distinct de l'état 3 valeurs (Actif/Bientôt/Verrouillé) affiché sur
    l'écran d'accueil réel — la passation ne demande que deux états ici.
    """
    return tr("Disponible") if module.is_active else tr("En préparation")


def _module_readiness_note(module: ModuleInfo) -> str:
    """Seconde ligne d'explication, selon que le module est prêt ou non."""
    if module.is_active:
        return tr("Disponible dès aujourd'hui.")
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
    for section in _catalog():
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
    """Pont QML → Python pour l'écran « L'IA » : un accord par module qui s'en sert.

    Chaque réponse est écrite dès le clic, avec le même `ConsentManager` que les modules :
    elle vaut tout de suite, même si la présentation est rejouée pendant qu'Iris tourne.
    """

    answered = Signal()

    def __init__(
        self,
        consent_manager: ConsentManager,
        on_answer: Callable[[ConsentFeature, bool], None],
        parent: QObject | None = None,
    ) -> None:
        """Garde une référence vers le gestionnaire de consentements.

        Args:
            consent_manager: Cas d'usage partagé avec les modules.
            on_answer: Reçoit chaque réponse, une fois écrite.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._consent_manager = consent_manager
        self._on_answer = on_answer

    @Slot(result="QVariantList")
    def aiUses(self) -> list[dict[str, str]]:  # noqa: N802 - nom lu par QML
        """Une ligne par module : ce qu'il envoie, et la réponse déjà donnée (vide sinon)."""
        return [
            {
                "feature": use.feature.value,
                "name": module.name,
                "icon": module.icon,
                "sends": tr(use.sends),
                "answer": self._answer_to(use.feature),
            }
            for module, use in _available_ai_uses()
        ]

    @Slot(str, bool)
    def answer(self, feature: str, granted: bool) -> None:
        """Enregistre le choix explicite de l'utilisateur.

        Args:
            feature: Valeur de `ConsentFeature`, telle que donnée par `aiUses`.
            granted: `True` si l'utilisateur accepte l'envoi à l'IA.
        """
        self._consent_manager.set_consent(ConsentFeature(feature), granted=granted)
        self._on_answer(ConsentFeature(feature), granted)
        self.answered.emit()

    def _all_answered(self) -> bool:
        return not _unanswered(self._consent_manager)

    allAnswered = Property(bool, _all_answered, notify=answered)  # noqa: N815 - nom lu par QML

    @Slot(result=str)
    def aiModuleNames(self) -> str:  # noqa: N802 - nom lu par QML
        """Noms des modules qui peuvent utiliser l'IA, séparés par des virgules."""
        return ", ".join(
            module.name
            for module, use in _available_ai_uses()
            if self._consent_manager.is_granted(use.feature)
        )

    def _answer_to(self, feature: ConsentFeature) -> str:
        if self._consent_manager.needs_answer(feature):
            return ""
        return "yes" if self._consent_manager.is_granted(feature) else "no"


class _OnboardingReadyBridge(QObject):
    """Pont QML → Python pour l'écran 4 ("C'est prêt") : lancement au démarrage.

    L'état est relu à chaque construction de `OnboardingReadyScreen.qml` par le
    `Loader` (voir `Onboarding.qml`), contrairement aux propriétés initiales
    (`animationsEnabled`, `modulesData`...), figées pour toute la durée de vie
    de la fenêtre.
    """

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
    # Accord et réponse (`ConsentFeature`, `bool`) : un module en marche doit arrêter ce qui est
    # déjà en route quand son accord est retiré.
    ai_consent_answered = Signal(object, bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: Path | None = None,
        office_hours: tuple[int, int],
        initial_step: int = 0,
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
            initial_step: Écran affiché en premier (voir `first_step_to_show`).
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
        self._consent_manager = _consent_manager(db_path)

        self._build_quick_widget(initial_step=initial_step)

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
            self._consent_manager, self.ai_consent_answered.emit, parent=self._quick_widget
        )
        self._ready_bridge = _OnboardingReadyBridge(parent=self._quick_widget)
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
            # Fermer sans répondre vaut « non », pour ne pas redemander à chaque lancement.
            for feature in _unanswered(self._consent_manager):
                self._consent_manager.set_consent(feature, granted=False)
            mark_onboarding_seen()
            self.completed.emit()
        super().closeEvent(event)
