"""Les trois façons d'étendre le Portfolio, réunies pour la fenêtre d'Iris.

Iris n'a besoin d'aucune : tout marche sans elles. Voir `security.md` pour leurs règles communes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from modules.portfolio.claude_link import ClaudeLink
from modules.portfolio.data_sources import DataSources
from modules.portfolio.methods import Methods


@dataclass(frozen=True)
class Plugins:
    """Rien n'est lu ni contacté avant que l'écran ne le demande.

    Attributes:
        claude: Laisser Claude Desktop lire Iris.
        methods: Lire une société avec une méthode écrite par quelqu'un d'autre.
        sources: Interroger une source de données avec son propre compte.
    """

    claude: ClaudeLink = field(default_factory=ClaudeLink)
    methods: Methods = field(default_factory=Methods)
    sources: DataSources = field(default_factory=DataSources)
