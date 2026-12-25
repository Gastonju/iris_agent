"""Tests de `shared/launcher/tray_icon.py` — `AppTrayIcon`."""

from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from shared.launcher.tray_icon import AppTrayIcon


def _build_tray(
    qt_app: QApplication, *, autostart_enabled: bool = True
) -> tuple[AppTrayIcon, dict[str, object]]:
    del qt_app
    calls: dict[str, object] = {"opened": 0, "quit": 0, "autostart_toggled": None}

    tray = AppTrayIcon(
        QIcon(),
        on_open=lambda: calls.__setitem__("opened", calls["opened"] + 1),  # type: ignore[operator]
        on_quit=lambda: calls.__setitem__("quit", calls["quit"] + 1),  # type: ignore[operator]
        autostart_enabled_provider=lambda: autostart_enabled,
        on_autostart_toggled=lambda enabled: calls.__setitem__("autostart_toggled", enabled),
    )
    return tray, calls


def test_menu_has_the_three_expected_actions(qt_app: QApplication) -> None:
    tray, _ = _build_tray(qt_app)
    menu = tray.contextMenu()
    assert menu is not None
    labels = [action.text() for action in menu.actions() if not action.isSeparator()]
    assert labels == ["Ouvrir Iris", "Lancer au démarrage de Windows", "Quitter"]


def test_the_menu_lets_the_user_have_an_image_explained(qt_app: QApplication) -> None:
    """Seul chemin dans Word ou PowerPoint, où Iris n'affiche pas de pastille."""
    del qt_app
    asked: list[bool] = []
    tray = AppTrayIcon(
        QIcon(),
        on_open=lambda: None,
        on_quit=lambda: None,
        autostart_enabled_provider=lambda: False,
        on_autostart_toggled=lambda _: None,
        on_show_picture=lambda: asked.append(True),
    )
    menu = tray.contextMenu()
    assert menu is not None
    action = menu.actions()[1]
    assert action.text() == "Expliquer une image"
    action.trigger()
    assert asked == [True]


def test_autostart_action_checked_state_reflects_the_provider(qt_app: QApplication) -> None:
    tray, _ = _build_tray(qt_app, autostart_enabled=False)
    menu = tray.contextMenu()
    assert menu is not None
    autostart_action = menu.actions()[1]
    assert autostart_action.isChecked() is False


def test_open_action_triggers_on_open(qt_app: QApplication) -> None:
    tray, calls = _build_tray(qt_app)
    menu = tray.contextMenu()
    assert menu is not None
    menu.actions()[0].trigger()
    assert calls["opened"] == 1


def test_quit_action_triggers_on_quit(qt_app: QApplication) -> None:
    tray, calls = _build_tray(qt_app)
    menu = tray.contextMenu()
    assert menu is not None
    menu.actions()[-1].trigger()
    assert calls["quit"] == 1


def test_toggling_autostart_action_triggers_on_autostart_toggled(qt_app: QApplication) -> None:
    tray, calls = _build_tray(qt_app, autostart_enabled=False)
    menu = tray.contextMenu()
    assert menu is not None
    menu.actions()[1].trigger()
    assert calls["autostart_toggled"] is True


def test_double_click_on_the_icon_opens_the_window(qt_app: QApplication) -> None:
    tray, calls = _build_tray(qt_app)
    tray._on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
    assert calls["opened"] == 1


def test_right_click_on_the_icon_does_not_open_the_window(qt_app: QApplication) -> None:
    tray, calls = _build_tray(qt_app)
    tray._on_activated(QSystemTrayIcon.ActivationReason.Context)
    assert calls["opened"] == 0
