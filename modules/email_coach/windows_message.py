"""Message en cours d'écriture, lu par UI Automation sous Windows : destinataire, fichier joint.

Chaque messagerie dessine sa fenêtre à sa façon. Leurs points communs : le destinataire est
au-dessus du texte, et les fichiers joints montrent leur nom tout près, entre l'objet et le
bouton « Envoyer ». La position à l'écran distingue ces fichiers de ceux du mail auquel on
répond, affichés plus haut. Aucun nom lu ici ne va dans un log (voir `security.md`).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import comtypes

from modules.email_coach.message import OpenMessage
from shared import ui_automation
from shared.screen_area import ScreenBox

_TRANSACTION_TIMEOUT_MS = 1000

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_RUNTIME_ID = 30000
_BOUNDING_BOX = 30001
_CONTROL_TYPE = 30003
_NAME = 30005
_DESCENDANTS = 4
_ANYWHERE_ANY_CASE = 3
_BUTTON, _COMBO_BOX, _EDIT, _LINK, _IMAGE = 50000, 50003, 50004, 50005, 50006
_LIST_ITEM, _TEXT, _CUSTOM, _GROUP = 50007, 50020, 50025, 50026
_DATA_ITEM, _DOCUMENT, _SPLIT_BUTTON, _WINDOW = 50029, 50030, 50031, 50032
_BUTTON_TYPES = frozenset({_BUTTON, _SPLIT_BUTTON})
_FIELD_TYPES = frozenset({_EDIT, _COMBO_BOX})
_FRAME_TYPES = frozenset({_DOCUMENT, _WINDOW})
_FILE_TYPES = _BUTTON_TYPES | {_LINK, _LIST_ITEM, _TEXT, _CUSTOM, _GROUP, _DATA_ITEM}

# Une seule recherche pour tout : l'application parcourt sa page une fois. Le point est
# celui des noms de fichiers, des adresses et de « M. ».
_BUTTON_WORDS = ("envoyer", "send", "joindre", "attach")
_FIELD_WORDS = ("objet", "subject", "destinataire", "recipient")
_TITLE_WORDS = ("mme", "mlle", "madame", "monsieur", "prof", "docteur")
_WORDS = (".", "joint", "fichier", "file", *_BUTTON_WORDS, *_FIELD_WORDS, *_TITLE_WORDS)

_IS_MESSAGE_BUTTON = re.compile(rf"\W*(?:{'|'.join(_BUTTON_WORDS)})", re.IGNORECASE)
_IS_HEADER = re.compile("|".join(_FIELD_WORDS), re.IGNORECASE)
_IS_PERSON = re.compile(rf"\w@\w|\b(?:m\.|mr|dr|pr|{'|'.join(_TITLE_WORDS)})", re.IGNORECASE)
_FILE_NAME = re.compile(
    r"[^\\/]\.(?:pdf|docx?|odt|rtf|txt|xls[xm]?|ods|csv|pptx?|odp|epub|zip|rar|7z|png|jpe?g|gif"
    r"|webp|heic|svg|tiff?|mp3|wav|m4a|mp4|mov|avi|mkv|eml|msg|ics|json|xml|html?|py|ipynb|tex)\b",
    re.IGNORECASE,
)
_SAYS_ATTACHED = re.compile(
    r"\W*(?:pièce jointe|attachment)\s*:"
    r"|\W*(?:supprimer|retirer|enlever|remove|delete)\b.*\b(?:pièce jointe|fichier|attachment|file)"
    r"|\W*[1-9]\d* (?:pièces? jointes?|fichiers? joints?|attachments?)\b",
    re.IGNORECASE,
)

_MAX_DEPTH = 80
# Distances en parts de la hauteur de la fenêtre, pour ne pas dépendre du zoom de l'écran.
_MAX_GAP = 1 / 2
# « Envoyer » au-dessus du texte : Thunderbird range alors les pièces jointes en dessous.
_ROOM_BELOW = 1 / 8
# Le destinataire est au-dessus du texte, mais pas en haut d'une longue conversation.
_HEADER_HEIGHT = 1 / 3
# Au-delà, c'est une phrase, pas un nom et une adresse.
_MAX_HEADER_CHARS = 120

# `ValueError` : comtypes la lève quand l'application répond par un objet vide.
_APP_ERRORS = (comtypes.COMError, OSError, ValueError)


class WindowsMessageReader:
    """Part du champ actif, trouve la zone du message, et lit ce qui l'entoure."""

    def __init__(self) -> None:
        """Ouvre l'accès, à n'utiliser ensuite que depuis ce fil."""
        self._automation, _api = ui_automation.connect(
            transaction_timeout_ms=_TRANSACTION_TIMEOUT_MS
        )
        self._request = self._automation.CreateCacheRequest()
        for property_id in (_RUNTIME_ID, _BOUNDING_BOX, _CONTROL_TYPE, _NAME):
            self._request.AddProperty(property_id)
        self._walker = self._automation.ControlViewWalker
        self._useful = self._automation.CreatePropertyConditionEx(
            _NAME, _WORDS[0], _ANYWHERE_ANY_CASE
        )
        for word in _WORDS[1:]:
            has_word = self._automation.CreatePropertyConditionEx(_NAME, word, _ANYWHERE_ANY_CASE)
            self._useful = self._automation.CreateOrCondition(self._useful, has_word)
        self._image = self._automation.CreatePropertyCondition(_CONTROL_TYPE, _IMAGE)

    def read(self, *, pictures_count: bool) -> OpenMessage | None:
        """Lit le message en cours, `None` si ce n'en est pas un."""
        try:
            editor = self._focused_element()
            around = list(self._parents(editor))
            text, height = _box(editor), _box(around[-1] if around else editor).height
            for frame in _frames(around):
                found = list(self._find(frame))
                button = _message_button(text, found, height)
                if button is None:
                    continue
                zone = _message_zone(text, button, found, height)
                has_file = any(self._is_attached(item, zone, _id(editor)) for item in found)
                has_picture = pictures_count and bool(editor.FindFirst(_DESCENDANTS, self._image))
                header = tuple(_name(item) for item in found if _is_in_header(item, text, height))
                return OpenMessage(has_file or has_picture, header)
            return None
        except _APP_ERRORS:
            return None

    def _focused_element(self) -> Any:
        return self._automation.GetFocusedElementBuildCache(self._request)

    def _find(self, frame: Any) -> Iterator[Any]:
        found = frame.FindAllBuildCache(_DESCENDANTS, self._useful, self._request)
        return (found.GetElement(index) for index in range(found.Length))

    def _is_inside(self, item: Any, frame: tuple[int, ...]) -> bool:
        return any(_id(parent) == frame for parent in self._parents(item))

    def _is_attached(self, item: Any, zone: ScreenBox, editor_id: tuple[int, ...]) -> bool:
        name, kind, box = _name(item), _kind(item), _box(item)
        if kind not in _FILE_TYPES or not (_FILE_NAME.search(name) or _SAYS_ATTACHED.match(name)):
            return False
        if not _touches(box, zone):
            return False
        # Dans le texte, un nom de fichier est juste écrit, sauf si c'est un fichier du
        # Drive : un lien qui porte son nom.
        return not self._is_inside(item, editor_id) or (kind == _LINK and "/" not in name)

    def _parents(self, element: Any) -> Iterator[Any]:
        """Du plus proche au plus lointain, jusqu'à la fenêtre comprise."""
        desktop = _id(self._automation.GetRootElementBuildCache(self._request))
        for _ in range(_MAX_DEPTH):
            element = self._walker.GetParentElementBuildCache(element, self._request)
            if not element or _id(element) == desktop:
                return
            yield element


def _frames(around: list[Any]) -> list[Any]:
    """Cadres où chercher le message, du plus proche du texte au plus lointain.

    Chercher dans toute la fenêtre fige un navigateur 0,8 s sur une grosse boîte mail. Dans la
    petite fenêtre d'écriture de Gmail, quelques millisecondes suffisent, et la liste des
    mails, qui dépasse derrière, est écartée.
    """
    frames = [parent for parent in around if _kind(parent) in _FRAME_TYPES]
    if any(_kind(frame) == _DOCUMENT for frame in frames):
        # Autour de la page, il n'y a que les boutons du navigateur.
        while _kind(frames[-1]) != _DOCUMENT:
            frames.pop()
    return frames


def _message_button(editor: ScreenBox, found: list[Any], window_height: int) -> ScreenBox | None:
    """Bouton « Envoyer » ou « Joindre » le plus proche du texte, `None` si aucun n'est à côté."""
    buttons = [
        _box(item)
        for item in found
        if _kind(item) in _BUTTON_TYPES
        and _IS_MESSAGE_BUTTON.match(_name(item))
        and _is_near(_box(item), editor, window_height)
    ]
    return min(buttons, key=lambda box: _gap(box, editor), default=None)


def _message_zone(
    editor: ScreenBox, button: ScreenBox, found: list[Any], window_height: int
) -> ScreenBox:
    """Zone des fichiers joints : le texte, le bouton « Envoyer » ou « Joindre », et l'objet."""
    fields = [
        _box(item)
        for item in found
        if _kind(item) in _FIELD_TYPES
        and _IS_HEADER.search(_name(item))
        and _is_near(_box(item), editor, window_height)
        and _box(item).top < editor.top
    ]
    # Outlook range les fichiers entre l'objet et le texte.
    header = min(fields, key=lambda box: _gap(box, editor), default=editor)
    parts = (editor, button, header)
    top = min(part.top for part in parts)
    bottom = max(part.top + part.height for part in parts)
    if button.top < editor.top:
        bottom += round(window_height * _ROOM_BELOW)
    return ScreenBox(editor.left, top, editor.width, bottom - top)


def _is_in_header(item: Any, editor: ScreenBox, window_height: int) -> bool:
    """Un nom ou une adresse affichés au-dessus du texte."""
    name, box = _name(item), _box(item)
    if len(name) > _MAX_HEADER_CHARS or not _IS_PERSON.search(name):
        return False
    bottom = box.top + box.height
    is_above = editor.top - window_height * _HEADER_HEIGHT <= box.top and bottom <= editor.top
    return bool(box.width) and is_above and _share_columns(box, editor)


def _is_near(box: ScreenBox, editor: ScreenBox, window_height: int) -> bool:
    close = _gap(box, editor) <= window_height * _MAX_GAP
    return bool(box.width) and _share_columns(box, editor) and close


def _share_columns(first: ScreenBox, second: ScreenBox) -> bool:
    return first.left < second.left + second.width and second.left < first.left + first.width


def _gap(first: ScreenBox, second: ScreenBox) -> int:
    """Distance verticale, nulle si les deux se côtoient."""
    return max(
        0,
        second.top - (first.top + first.height),
        first.top - (second.top + second.height),
    )


def _touches(box: ScreenBox, zone: ScreenBox) -> bool:
    middle = box.top + box.height / 2
    return _share_columns(box, zone) and zone.top <= middle <= zone.top + zone.height


def _id(element: Any) -> tuple[int, ...]:
    return tuple(element.GetCachedPropertyValue(_RUNTIME_ID))


def _name(element: Any) -> str:
    # Une espace insécable sépare souvent le nombre de « pièces jointes ».
    return str(element.GetCachedPropertyValue(_NAME) or "").replace("\xa0", " ")


def _kind(element: Any) -> int:
    return int(element.GetCachedPropertyValue(_CONTROL_TYPE))


def _box(element: Any) -> ScreenBox:
    area = element.CachedBoundingRectangle
    return ScreenBox(area.left, area.top, area.right - area.left, area.bottom - area.top)
