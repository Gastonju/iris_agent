"""Essai dans un vrai navigateur, avec un profil vide : zone simple et page à la Gmail."""

from __future__ import annotations

import html
import subprocess
import time
from pathlib import Path
from typing import Any

import comtypes
import win32con
import win32gui

from modules.writing_coach import windows_text_field
from modules.writing_coach.windows_text_field import WindowsTextFieldReader
from scripts.check_writing_coach.stage import (
    FAILED,
    FILLER,
    SKIPPED,
    WRONG,
    play,
    press,
    replace_for_the_test,
    report,
    type_into,
    windows,
)

_PROGRAMS = {
    "chrome": (Path("Google/Chrome/Application/chrome.exe"), "Chrome_WidgetWin_1"),
    "edge": (Path("Microsoft/Edge/Application/msedge.exe"), "Chrome_WidgetWin_1"),
    "firefox": (Path("Mozilla Firefox/firefox.exe"), "MozillaWindowClass"),
}
_PROGRAM_FOLDERS = (Path("C:/Program Files"), Path("C:/Program Files (x86)"))
_TITLE = "Essai Iris"
_NAME, _CONTROL_TYPE, _DOCUMENT, _TEXT_PATTERN = 30005, 30003, 50030, 10014
_CHILDREN, _DESCENDANTS = 2, 4
_START, _END = 0, 1
_LONG_LINES = 600
_OPEN_TIMEOUT_S = 25.0
_SETTLE_S = 0.4
# Écran en veille, un navigateur ne dessine plus ses pages : à éviter pendant l'essai.
_CHROME_OPTIONS = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-features=CalculateNativeWinOcclusion",
    "--disable-backgrounding-occluded-windows",
    "--window-size=900,1000",
)
_FIREFOX_SETTINGS = {
    "browser.aboutwelcome.enabled": "false",
    "browser.preonboarding.enabled": "false",
    "browser.shell.checkDefaultBrowser": "false",
    "browser.startup.homepage_override.mstone": '"ignore"',
    "browser.startup.page": "1",
    "datareporting.policy.dataSubmissionEnabled": "false",
    "termsofuse.bypassNotification": "true",
    "widget.windows.window_occlusion_tracking.enabled": "false",
}
_STYLE = """[contenteditable], textarea { display: block; width: 560px; height: 230px;
overflow: auto; margin: 4px; padding: 4px; border: 1px solid; font: 16px Arial }"""


def _program(browser: str) -> Path | None:
    """Où est installé ce navigateur, `None` s'il ne l'est pas."""
    places = (folder / _PROGRAMS[browser][0] for folder in _PROGRAM_FOLDERS)
    return next((place for place in places if place.exists()), None)


def _page(folder: Path) -> str:
    """Page d'essai : quatre champs, chacun avec ses phrases fautives."""
    fields = []
    for name, places in _FIELDS.items():
        lines = [f"{place} : {WRONG}" for place in places]
        if len(places) > 1:
            filler = [FILLER] * _LONG_LINES
            lines = [*filler, lines[0], *filler, lines[1]]
        if name.startswith("zone"):
            fields.append(f'<textarea aria-label="{name}">{chr(10).join(lines)}</textarea>')
            continue
        body = "".join(f"<div>{html.escape(line)}</div>" for line in lines)
        kind = "role=textbox aria-multiline=true contenteditable"
        fields.append(f'<div aria-label="{name}" {kind}>{body}</div>')
    path = folder / "essai.html"
    path.write_text(
        f"<!doctype html><meta charset=utf-8><title>{_TITLE}</title><style>{_STYLE}</style>"
        + "".join(fields),
        encoding="utf-8",
    )
    return path.as_uri()


_FIELDS = {
    "zone courte": ("Message court",),
    "zone longue": ("Au milieu d'un long message", "À la fin d'un long message"),
    "page courte": ("Mail court",),
    "page longue": ("Au milieu d'un long article", "À la fin d'un long article"),
}


class _Reader(WindowsTextFieldReader):
    """Lecteur d'Iris, tourné vers un champ de la page d'essai plutôt que vers le champ actif."""

    def __init__(self, window: int) -> None:
        super().__init__()
        self._window = window
        self.name = ""

    def _focused_element(self) -> Any:
        # Parcourir toute la page serait trop long : le champ en est un enfant direct.
        automation = self._automation
        is_page = automation.CreatePropertyCondition(_CONTROL_TYPE, _DOCUMENT)
        is_field = automation.CreatePropertyCondition(_NAME, self.name)
        page = automation.ElementFromHandle(self._window).FindFirst(_DESCENDANTS, is_page)
        return page.FindFirstBuildCache(_CHILDREN, is_field, self._request) if page else None

    def pattern(self) -> Any:
        """Accès au texte du champ, sans passer par Iris."""
        found = self._focused_element()
        raw = found.GetCurrentPattern(_TEXT_PATTERN) if found else None
        return raw.QueryInterface(self._api.IUIAutomationTextPattern) if raw else None


def _open(browser: str, path: Path, folder: Path) -> int:
    url = _page(folder)
    if browser == "firefox":
        settings = _FIREFOX_SETTINGS | {"browser.startup.homepage": f'"{url}"'}
        lines = [f'user_pref("{name}", {value});' for name, value in settings.items()]
        (folder / "user.js").write_text("\n".join(lines), encoding="utf-8")
        options = ["-no-remote", "-profile", str(folder)]
    else:
        options = [f"--user-data-dir={folder}", *_CHROME_OPTIONS, url]
    subprocess.Popen([str(path), *options], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + _OPEN_TIMEOUT_S
    while time.monotonic() < deadline:
        for window in windows(_PROGRAMS[browser][1]):
            if win32gui.GetWindowText(window).startswith(_TITLE):
                return window
        time.sleep(_SETTLE_S)
    return 0


def _wait_for_page(reader: _Reader) -> bool:
    deadline = time.monotonic() + _OPEN_TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            if reader.pattern():
                return True
        except comtypes.COMError:
            pass  # page encore en chargement
        time.sleep(_SETTLE_S)
    return False


def _put_cursor_after(reader: _Reader, window: int, words: str) -> None:
    found = reader.pattern().DocumentRange.FindText(words, False, False)
    found.MoveEndpointByRange(_START, found, _END)
    found.Select()
    time.sleep(_SETTLE_S)
    # Aller et retour au clavier : la page défile jusqu'au curseur, comme quand on écrit.
    press(window, win32con.VK_LEFT, win32con.VK_RIGHT)
    time.sleep(_SETTLE_S)


def main(browser: str, folder: Path) -> None:
    """Ouvre la page d'essai et joue chaque cas."""
    path = _program(browser)
    if path is None:
        report("tout", SKIPPED, "pas installé")
        return
    window = _open(browser, path, folder)
    replace_for_the_test(win32gui, "GetForegroundWindow", lambda: window)
    replace_for_the_test(windows_text_field, "type_text", type_into(window))
    reader = _Reader(window)
    reader.name = next(iter(_FIELDS))
    if not window or not _wait_for_page(reader):
        report("Ouverture de la page d'essai", FAILED)
        return
    for name, places in _FIELDS.items():
        reader.name = name
        element = reader._focused_element()
        element.SetFocus()
        for place in places:
            _put_cursor_after(reader, window, f"{place} : {WRONG}")
            play(place, reader, lambda: str(reader.pattern().DocumentRange.GetText(-1)))
