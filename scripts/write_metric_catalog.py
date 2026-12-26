"""Écrit `docs/financial-metrics-catalog.md` à partir du catalogue du moteur d'analyse.

    python -m scripts.write_metric_catalog

La page n'est jamais modifiée à la main : un test refuse qu'elle dise autre chose que le code.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from modules.portfolio.entities.anomaly import AnomalyRule
from modules.portfolio.entities.business import EVERY_BUSINESS, BusinessType
from modules.portfolio.entities.metric import (
    ENGINE_VERSION,
    STATUS_OF_REASON,
    Acceleration,
    Average,
    Category,
    Growth,
    Level,
    MetricDefinition,
    QuarterlyGrowth,
    Ratio,
    RatioChange,
    Status,
    Unit,
)
from modules.portfolio.entities.statement import APPROXIMATE, Quantity, StatementKind
from modules.portfolio.entities.wording import (
    BUSINESS_NAMES,
    CALCULATIONS,
    CAVEATS,
    PEER_CAVEATS,
    QUANTITY_NAMES,
    REASONS,
)
from modules.portfolio.use_cases.anomaly_catalog import ANOMALIES
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.sector_catalog import SECTOR_PROFILES, sector_profile

PAGE = Path(__file__).resolve().parent.parent / "docs" / "financial-metrics-catalog.md"

_INTRODUCTION = f"""\
# Catalogue des indicateurs financiers

> Page écrite par `python -m scripts.write_metric_catalog` à partir du code. Ne pas la modifier à la
> main : un test vérifie que les deux disent la même chose.

Version des calculs : **{ENGINE_VERSION}**. Le numéro change dès qu'une formule ou une règle change.

Iris n'est pas un conseiller financier. Un indicateur décrit des comptes publiés ; il ne dit ni
d'acheter, ni de vendre.

## Règles communes

- Un chiffre absent n'est jamais remplacé par zéro : l'indicateur n'est pas donné, et dit pourquoi.
- Un diviseur doit être strictement positif. Pour une moyenne, l'ouverture et la clôture aussi.
- « moyen » : moyenne entre le bilan qui ouvre la période et celui qui la ferme.
- Deux périodes dont la durée diffère de plus de huit jours ne sont pas comparées.
- Deux montants d'unités différentes, dont deux devises, ne sont jamais combinés.
- Tous les chiffres sont ceux du groupe entier, dans la devise de ses comptes.
- « Douze derniers mois » : somme de quatre trimestres qui se suivent, avec le bilan du dernier.
"""

_ANOMALIES = """\
## Anomalies

Un écart entre deux indicateurs qui devraient aller ensemble, ou une situation qui dure. Une
anomalie est une question à poser, pas une réponse : elle ne dit jamais pourquoi. Sa gravité mesure
la taille de l'écart, pas le danger pour la société. Une règle impossible à vérifier est signalée
comme telle (`not_checked`) : elle n'est jamais confondue avec « rien à signaler » (`clear`).
"""

_SECTORS = """\
## Métiers

Ce qu'il faut regarder d'abord dans chaque métier, sans note ni classement. Un indicateur que les
analystes suivent, mais que les données publiques ne permettent pas de calculer, est annoncé absent
avec sa raison.
"""

_PEERS = """\
## Comparaison avec d'autres sociétés

- Même code d'activité de la SEC. Sans ce code, seules les banques et les assurances se comparent.
- Douze mois qui se terminent à six mois d'écart au plus.
- Les trente plus proches en taille : ventes, ou actif d'une société financière.
- Jamais de montants : seulement des rapports, des multiples et des croissances.
- Milieu du groupe à partir de trois valeurs. Quarts et rang à partir de huit.
- Le rang est la part des autres qui ont une valeur plus basse. Haut ne veut pas dire bon, et un
  multiple plus bas que celui des autres ne prouve pas qu'une action est bon marché.
"""

_CATEGORIES = {
    Category.PROFITABILITY: "Rentabilité",
    Category.GROWTH: "Croissance",
    Category.LIQUIDITY: "Liquidité",
    Category.SOLVENCY: "Dettes",
    Category.CASH_FLOW: "Qualité de la trésorerie",
    Category.VALUATION: "Valorisation",
}
_UNITS = {
    Unit.PERCENT: "pourcentage (0,25 se lit 25 %)",
    Unit.POINTS: "points de pourcentage (0,02 se lit 2 points)",
    Unit.TIMES: "nombre de fois",
    Unit.MONEY: "montant, dans la devise des comptes",
}
_KINDS = {
    StatementKind.YEAR: "exercice",
    StatementKind.TRAILING_YEAR: "douze derniers mois",
    StatementKind.QUARTER: "trimestre",
}
_STATUSES = {
    Status.CALCULATED: "Calculé sur des chiffres publiés.",
    Status.ESTIMATED: "Calculé, mais une réserve le rend approché.",
    Status.UNAVAILABLE: "Il manque un chiffre, ou il est trop douteux.",
    Status.INVALID: "Les chiffres sont là, mais le résultat n'aurait pas de sens.",
    Status.INSUFFICIENT_HISTORY: "Il faudrait des comptes plus anciens.",
    Status.NOT_APPLICABLE: "L'indicateur n'a pas de sens pour ce métier.",
}


def catalog_page() -> str:
    """Le catalogue complet, en Markdown."""
    sections = [_INTRODUCTION]
    for category, title in _CATEGORIES.items():
        found = [definition for definition in CATALOG if definition.category is category]
        sections.append(f"## {title}\n")
        sections.extend(map(_metric, found))
    sections.append(_ANOMALIES)
    sections.extend(map(_anomaly, ANOMALIES))
    sections.append(_SECTORS)
    sections.extend(map(_sector, SECTOR_PROFILES))
    sections.append(_PEERS)
    sections.append(
        _table(("Réserve", "Phrase"), ((f"`{c}`", text) for c, text in PEER_CAVEATS.items()))
    )
    sections.append("## Montants calculés\n")
    sections.append(
        _table(
            ("Montant", "Code", "Calcul"),
            ((_capital(QUANTITY_NAMES[q]), f"`{q}`", text) for q, text in CALCULATIONS.items()),
        )
    )
    sections.append("## Statuts\n")
    sections.append(
        _table(("Statut", "Sens"), ((f"`{status}`", text) for status, text in _STATUSES.items()))
    )
    sections.append("## Raisons d'une absence\n")
    sections.append(
        _table(
            ("Raison", "Statut", "Phrase"),
            ((f"`{r}`", f"`{STATUS_OF_REASON[r]}`", text) for r, text in REASONS.items()),
        )
    )
    sections.append("## Réserves\n")
    sections.append(
        _table(
            ("Réserve", "Rend le résultat approché", "Phrase"),
            ((f"`{c}`", "oui" if c in APPROXIMATE else "non", t) for c, t in CAVEATS.items()),
        )
    )
    return "\n".join(sections)


def _metric(definition: MetricDefinition) -> str:
    kinds = ", ".join(text for kind, text in _KINDS.items() if kind in definition.kinds)
    return f"""\
### {definition.name}

`{definition.id}` · {_UNITS[definition.unit]} · {kinds}

{definition.meaning}

- **Formule** : {definition.formula}
- **Chiffres nécessaires** : {_inputs(definition)}
- **Métiers** : {_businesses(definition)}
- **Limites** : {definition.limits}
"""


def _anomaly(rule: AnomalyRule) -> str:
    kinds = ", ".join(text for kind, text in _KINDS.items() if kind in rule.kinds)
    return f"""\
### {rule.name}

`{rule.id}` · {kinds}

{rule.explanation}

- **Règle** : {rule.rule}
- **Limites** : {rule.limits}
"""


def _sector(business: BusinessType) -> str:
    profile = sector_profile(business)
    names = {definition.id: definition.name for definition in CATALOG}
    lines = [f"- **À regarder** : {' ; '.join(names[metric] for metric in profile.metrics)}"]
    lines += [f"- **{each.name}** (`{each.id}`), absent : {each.why}" for each in profile.missing]
    return f"### {_capital(BUSINESS_NAMES[business])}\n\n" + "\n".join(lines) + "\n"


def _inputs(definition: MetricDefinition) -> str:
    match definition.rule:
        case Ratio(top, bottom):
            wanted = [top, bottom]
        case Growth(quantity, years):
            return f"{_input(quantity)}, à {years} an{'s' * (years > 1)} d'écart"
        case QuarterlyGrowth(quantity):
            return f"{_input(quantity)}, deux trimestres qui se suivent"
        case Acceleration(quantity):
            return f"{_input(quantity)}, deux croissances sur un an qui se suivent"
        case RatioChange(ratio):
            both = " ; ".join(map(_input, (ratio.numerator, ratio.denominator)))
            return f"{both}, à 1 an d'écart"
        case Level(quantity):
            wanted = [quantity]
    return " ; ".join(map(_input, wanted))


def _input(wanted: Quantity | Average) -> str:
    if isinstance(wanted, Average):
        return f"{_input(wanted.quantity)} (ouverture et clôture)"
    name = QUANTITY_NAMES[wanted]
    return f"[{name}](#montants-calculés)" if wanted in CALCULATIONS else name


def _businesses(definition: MetricDefinition) -> str:
    if definition.businesses == EVERY_BUSINESS:
        return "tous"
    left_out = [name for kind, name in BUSINESS_NAMES.items() if kind not in definition.businesses]
    if len(left_out) < len(definition.businesses):
        return f"tous sauf {', '.join(left_out)}"
    return ", ".join(name for kind, name in BUSINESS_NAMES.items() if kind in definition.businesses)


def _table(titles: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> str:
    lines = [titles, tuple("---" for _ in titles), *rows]
    return "".join(f"| {' | '.join(line)} |\n" for line in lines)


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def main() -> None:
    """Écrit la page."""
    PAGE.write_text(catalog_page(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
