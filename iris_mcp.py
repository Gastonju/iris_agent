"""La partie d'Iris à laquelle une app reliée parle, par exemple Claude Desktop.

C'est l'app qui lance ce programme et qui le ferme. Il n'ouvre ni fenêtre ni port, fonctionne même
si Iris est fermé, et ne fait que lire. Racine de composition, comme `main.py` : seul ce fichier
relie les outils du Portfolio aux phrases de la fenêtre d'Iris.
"""

from __future__ import annotations

import logging
import sys

from modules.portfolio.adapters.claude_bundle import LINK_VERSION
from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.holdings_file import HoldingsFile
from modules.portfolio.adapters.mcp_server import McpServer
from modules.portfolio.adapters.published_file import universal_today
from modules.portfolio.adapters.securities_feed import SecuritiesFeed
from modules.portfolio.claude_link import LinkPermissions
from modules.portfolio.entities.currency import saved_currency
from modules.portfolio.iris_tools import INSTRUCTIONS, IrisTools, Sources, Writers
from modules.portfolio.portfolio import CURRENCY_SETTING
from shared.app_settings import SettingsStore
from shared.appearance import restore_appearance
from shared.i18n import tr
from shared.launcher.company_brief import write_company_brief
from shared.launcher.holdings_brief import write_shares


def main() -> None:
    """Répond à l'app jusqu'à ce qu'elle ferme l'entrée du programme."""
    # Sur la sortie d'erreur : la sortie normale n'appartient qu'aux réponses.
    logging.basicConfig(level=logging.WARNING)
    restore_appearance(SettingsStore())
    tools = IrisTools(
        Sources(CompanyFeed(), SecuritiesFeed(), HoldingsFeeds(), HoldingsFile()),
        Writers(write_company_brief, write_shares),
        LinkPermissions().allows,
        # Relu à chaque demande : Iris peut être ouvert à côté.
        lambda: saved_currency(SettingsStore().get(CURRENCY_SETTING)),
        universal_today,
    )
    server = McpServer(LINK_VERSION, tr(INSTRUCTIONS), tools.all())
    server.serve(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
