"""Garde, parmi les outils d'une source, ceux qu'Iris peut employer sans risque.

Un outil est gardé s'il déclare se contenter de lire, et s'il suffit de lui nommer une société :
Iris n'envoie jamais autre chose.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from modules.portfolio.entities.data_source import CompanyCode, SourceTool
from modules.portfolio.use_cases.clean_text import one_line

_MOST_TOOLS = 40
_LONGEST_TITLE, _LONGEST_DESCRIPTION = 80, 240
_NAME = re.compile(r"[\w./-]{1,128}", re.ASCII)
# Champs qui désignent une société, le plus précis d'abord.
_COMPANY_FIELDS = {
    "isin": CompanyCode.ISIN,
    "ticker": CompanyCode.TICKER,
    "symbol": CompanyCode.TICKER,
    "company_name": CompanyCode.NAME,
    "company": CompanyCode.NAME,
    "name": CompanyCode.NAME,
    "query": CompanyCode.NAME,
    "q": CompanyCode.NAME,
    "search": CompanyCode.NAME,
    "keyword": CompanyCode.NAME,
}


def choose_tools(rows: Iterable[Any]) -> tuple[SourceTool, ...]:
    """Outils utilisables, dans l'ordre de la source. Aucun n'est encore autorisé.

    Args:
        rows: Outils tels que la source les présente. Rien n'y est tenu pour vrai.
    """
    found: dict[str, SourceTool] = {}
    for row in rows:
        if len(found) == _MOST_TOOLS:
            break
        tool = _read(row) if isinstance(row, Mapping) else None
        if tool is not None:
            found.setdefault(tool.name, tool)
    return tuple(found.values())


def _read(row: Mapping[str, Any]) -> SourceTool | None:
    name, notes, form = row.get("name"), row.get("annotations"), row.get("inputSchema")
    if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(form, Mapping):
        return None
    if not isinstance(notes, Mapping) or notes.get("readOnlyHint") is not True:
        return None
    fields, needed = form.get("properties"), form.get("required", [])
    if not isinstance(fields, Mapping) or not isinstance(needed, list):
        return None
    argument = next((field for field in _COMPANY_FIELDS if _is_text(fields.get(field))), None)
    others = [field for field in needed if field != argument]
    if argument is None or not all(_has_default(fields.get(field)) for field in others):
        return None
    title = row.get("title") or notes.get("title") or name.replace("_", " ")
    return SourceTool(
        name,
        one_line(str(title), _LONGEST_TITLE),
        one_line(str(row.get("description") or ""), _LONGEST_DESCRIPTION),
        argument,
        _COMPANY_FIELDS[argument],
        {field: fields[field]["default"] for field in others},
    )


def _is_text(field: Any) -> bool:
    return isinstance(field, Mapping) and field.get("type") == "string" and "enum" not in field


def _has_default(field: Any) -> bool:
    return isinstance(field, Mapping) and isinstance(field.get("default"), str | int | float)
