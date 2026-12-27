"""Ce qu'un événement devrait changer : des hypothèses écrites d'avance, les mêmes pour tous.

Elles viennent de mécanismes connus (moins de pétrole qui passe, un pétrole plus cher), jamais des
prix eux-mêmes. Iris les compare ensuite à ce que les prix ont fait, y compris quand ils disent le
contraire. Chaque événement a des perdants autant que des gagnants quand le mécanisme en désigne.
"""

from __future__ import annotations

from collections.abc import Mapping

from modules.portfolio.entities.news import Event
from modules.portfolio.entities.trend import Topic

_UP, _DOWN = True, False
# La hausse des taux fait l'inverse de leur baisse : une seule liste, lue dans les deux sens.
_RATE_CUTS: Mapping[Topic, bool] = {
    Topic.EURO_BONDS: _UP,
    Topic.AMERICAN_BONDS: _UP,
    Topic.GOLD: _UP,
    Topic.REAL_ESTATE: _UP,
    Topic.BIOTECH: _UP,
    Topic.CLEAN_ENERGY: _UP,
    Topic.BANKS: _DOWN,
}

EXPECTED: Mapping[Event, Mapping[Topic, bool]] = {
    Event.OIL_ROUTE: {
        Topic.OIL: _UP,
        Topic.EUROPEAN_GAS: _UP,
        Topic.ENERGY: _UP,
        Topic.CANADIAN_DOLLAR: _UP,
        Topic.NORWEGIAN_KRONE: _UP,
        Topic.INDIA: _DOWN,
        Topic.JAPAN: _DOWN,
        Topic.KOREA: _DOWN,
    },
    Event.AI_SPENDING: {
        Topic.SEMICONDUCTORS: _UP,
        Topic.TAIWAN: _UP,
        Topic.KOREA: _UP,
        Topic.POWER_GRIDS: _UP,
        Topic.URANIUM: _UP,
        Topic.COPPER: _UP,
    },
    Event.RATE_CUTS: _RATE_CUTS,
    Event.RATE_HIKES: {topic: not rises for topic, rises in _RATE_CUTS.items()},
    Event.TRADE_WAR: {
        Topic.GOLD: _UP,
        Topic.CHINA: _DOWN,
        Topic.GERMANY: _DOWN,
        Topic.LUXURY: _DOWN,
        Topic.EMERGING: _DOWN,
    },
    Event.CHIP_CURBS: {
        Topic.RARE_EARTHS: _UP,
        Topic.SEMICONDUCTORS: _DOWN,
        Topic.TAIWAN: _DOWN,
        Topic.CHINA: _DOWN,
    },
    Event.REARMAMENT: {
        Topic.DEFENCE: _UP,
        Topic.SPACE: _UP,
        Topic.EURO_BONDS: _DOWN,
    },
}
