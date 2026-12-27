"""Garde sur ce PC les comptes lus dans les rapports que la personne a ouverts."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.plugin_file import PluginFile
from modules.portfolio.adapters.published_file import portfolio_dir, universal_today
from modules.portfolio.adapters.typed_json import plain, require, typed
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.own_report import OwnAccounts
from modules.portfolio.use_cases.check_accounts import find_problems

_FILE = "own_reports.json"


def own_reports_file(directory: Path | None = None) -> PluginFile[OwnAccounts]:
    """Le fichier de ces comptes.

    Args:
        directory: Où il est (`<données d'Iris>/portfolio` par défaut).
    """
    return PluginFile((directory or portfolio_dir()) / _FILE, _read, _write)


def _read(row: Any) -> OwnAccounts:
    own: OwnAccounts = typed(OwnAccounts, row)
    require(is_valid_isin(own.isin) and bool(own.reports), "société impossible")
    today = universal_today()
    require(not any(find_problems(each, today) for each in own.reports), "comptes impossibles")
    return own


def _write(own: OwnAccounts) -> dict[str, Any]:
    row: dict[str, Any] = plain(asdict(own))
    return row
