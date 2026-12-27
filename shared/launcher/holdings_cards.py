"""Cartes du portefeuille : ses gros chiffres, sa courbe, et comment il se partage."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QWidget

from shared.i18n import long_date, tr
from shared.launcher.charts import LineChart, Part, Series, scale_step
from shared.launcher.dashboard import (
    Figure,
    RankedBar,
    make_chart_card,
    make_figure_card,
    make_legend,
    make_ranked_bars,
    make_row,
    make_shares,
)
from shared.launcher.fund_cards import currency_name
from shared.launcher.holdings_controls import (
    LineItem,
    PathItem,
    ReviewItem,
    SliceItem,
    ValuationItem,
)
from shared.launcher.ideas_page import money, percent, short_money
from shared.launcher.widgets import Card, make_paragraph
from shared.ui_theme.theme import Theme

_DASH = "–"
_LAST_WEEKS = 9
# Les cours sont arrondis à cinq chiffres : deux totaux du même argent diffèrent d'un cheveu.
_SAME = 0.001
# Au-delà, un anneau n'est plus qu'une suite de traits.
_LARGEST_PARTS = 5
_CHART_PX = 210
# En dessous, une part s'écrirait « 0 % ».
_SMALLEST_SHOWN = 0.005

# Textes sources en français, à traduire avec `tr()`.
SEVERAL_CURRENCIES = "Plusieurs monnaies, ou inconnue"
PLACE_LABELS = {
    "united_states": "États-Unis",
    "euro_area": "Zone euro",
    "europe": "Europe, hors zone euro ou mélangée",
    "asia": "Asie et Pacifique",
    "emerging": "Pays émergents",
    "world": "Monde entier",
    "elsewhere": "Reste du monde",
    "raw_materials": "Matières premières",
    "unknown": "Inconnu",
}


def build_figures(theme: Theme, review: ReviewItem) -> QWidget:
    """Les quatre chiffres du portefeuille.

    Args:
        theme: Thème actif.
        review: Le portefeuille chiffré.
    """
    valuation, path = review.valuation, review.path
    # Une courbe à qui il manque un achat raconterait un autre portefeuille que le gros chiffre.
    whole = path if path and _ends_on(path.own, valuation.value) else None
    return make_row(
        make_figure_card(theme, _value(valuation, whole), is_strong=True),
        make_figure_card(theme, _gain(valuation, whole), theme.chart[0]),
        make_figure_card(theme, _week(review), theme.chart[2]),
        make_figure_card(theme, _gap(valuation, path), theme.chart[1]),
    )


def _ends_on(trail: Sequence[float], figure: float) -> bool:
    """Vrai si une courbe finit sur le gros chiffre qu'elle accompagne."""
    return len(trail) > 1 and math.isclose(trail[-1], figure, rel_tol=_SAME, abs_tol=_SAME)


def _value(valuation: ValuationItem, path: PathItem | None) -> Figure:
    title = tr("Valeur")
    if not valuation.value:
        return Figure(title, _DASH, tr("Aucun de tes titres n'a de cours récent."))
    until = long_date(valuation.until)
    return Figure(
        title,
        short_money(valuation.value, valuation.currency),
        tr("cours du {day}").format(day=until),
        trail=path.own if path else (),
        trail_text=tr("Ta valeur, semaine après semaine"),
        info=tr(
            "Cours de clôture jusqu'au {day}, convertis par Iris au taux officiel du jour."
        ).format(day=until),
    )


def _gain(valuation: ValuationItem, path: PathItem | None) -> Figure:
    title, note = tr("Depuis tes achats"), tr("Sans les dividendes ni les frais.")
    if not valuation.cost:
        return Figure(title, _DASH, note)
    share = valuation.gain / valuation.cost
    # Une action reçue gratuitement n'a pas de gain en pourcentage avant le premier achat payé.
    points = zip(path.own, path.paid, strict=True) if path else ()
    trail = [own / paid - 1 for own, paid in points if paid]
    return Figure(
        title,
        percent(share, signed=True, decimals=1),
        note,
        change=short_money(valuation.gain, valuation.currency, signed=True),
        move=valuation.gain,
        trail=trail if _ends_on(trail, share) else (),
        trail_text=tr("Ton gain, semaine après semaine"),
    )


def _week(review: ReviewItem) -> Figure:
    change, start = review.valuation.week_change, review.valuation.week_start
    if change is None or start is None:
        return Figure(tr("Cette semaine"), _DASH, tr("Trop peu de tes titres ont été échangés."))
    return Figure(
        tr("Cette semaine"),
        percent(change, signed=True, decimals=1),
        tr("depuis le {day}").format(day=long_date(start)),
        trail=_last_weeks(review),
        trail_text=tr("Ce que valaient tes titres d'aujourd'hui, ces dernières semaines"),
        info=tr("Mouvement des cours depuis la fin de la semaine d'avant."),
    )


def _last_weeks(review: ReviewItem) -> Sequence[float]:
    """Valeur des titres d'aujourd'hui ces dernières semaines : un achat n'y fait pas de marche."""
    held = [
        (line.quantity, review.trails.get(line.isin, ()))
        for line in review.valuation.lines
        if line.value is not None
    ]
    count = min((len(trail) for _quantity, trail in held), default=0)
    if count < 2:
        return ()
    count = min(count, _LAST_WEEKS)
    return [
        sum(quantity * trail[week - count] for quantity, trail in held) for week in range(count)
    ]


def _gap(valuation: ValuationItem, path: PathItem | None) -> Figure:
    world, currency = valuation.world, valuation.currency
    title = tr("Face au fonds Monde")
    if world is None:
        is_dated = all(bought.day for line in valuation.lines for bought in line.purchases)
        text = (
            tr("Iris n'a pas les cours qu'il faut pour comparer.")
            if is_dated
            else tr("Il faut la date de tes achats pour comparer.")
        )
        return Figure(title, _DASH, text)
    gap = world.value - world.world_value
    info = tr(
        "Pour comparer : {cost} placés les mêmes jours dans un fonds Monde vaudraient "
        "{world}. Placés dans tes titres, ils valent {value}, sans les dividendes que tu "
        "as reçus. Le fonds, lui, garde les siens."
    ).format(
        cost=short_money(world.cost, currency),
        world=short_money(world.world_value, currency),
        value=short_money(world.value, currency),
    )
    return Figure(
        title,
        short_money(gap, currency, signed=True),
        tr("Tes dividendes n'y sont pas comptés, ceux du fonds si."),
        change=percent(gap / world.world_value, signed=True, decimals=1)
        if world.world_value
        else "",
        move=gap,
        trail=[own - other for own, other in zip(path.own, path.world, strict=True)]
        if path
        else (),
        trail_text=tr("L'écart, semaine après semaine"),
        info=info,
    )


def build_path_card(theme: Theme, valuation: ValuationItem, path: PathItem) -> Card:
    """La valeur du portefeuille, à côté du même argent placé dans un fonds Monde.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        path: Les trois courbes.
    """
    currency, missing = valuation.currency, ""
    if not _ends_on(path.own, valuation.value):
        missing = tr(
            "Cette courbe finit à {shown}, sur {value} : un achat sans date, ou d'avant les "
            "premiers cours connus, n'y est pas."
        ).format(
            shown=short_money(path.own[-1], currency), value=short_money(valuation.value, currency)
        )
    card, layout = make_chart_card(
        theme,
        tr("Ton argent, semaine après semaine"),
        info=tr(
            "Chaque achat entre dans la courbe le jour où il a été fait. Elle commence quand tous "
            "les cours sont connus. Le fonds Monde reçoit le même argent, les mêmes jours."
        ),
        note=missing,
    )
    names = (
        (tr("Tes titres"), theme.chart[0]),
        (tr("Le même argent dans un fonds Monde"), theme.chart[1]),
        (tr("Ce que tu as payé"), theme.slate_400),
    )
    layout.addWidget(make_legend(theme, names, dashed=names[1][0]))

    def text_at(index: int) -> str:
        text = tr("{day} : tes titres {own}, fonds Monde {world}, payé {paid}")
        return text.format(
            day=long_date(path.days[index]),
            own=short_money(path.own[index], currency),
            world=short_money(path.world[index], currency),
            paid=short_money(path.paid[index], currency),
        )

    (own, own_color), (world, world_color), (paid, paid_color) = names
    series = (
        Series(paid, path.paid, paid_color),
        Series(world, path.world, world_color, is_dashed=True),
        Series(own, path.own, own_color, is_filled=True),
    )
    values = [value for line in series for value in line.values]
    # Un petit portefeuille a des repères plus serrés qu'un euro.
    decimals = 0 if scale_step(min(values), max(values)) >= 1 else 2
    chart = LineChart(
        theme,
        path.days,
        series,
        lambda mark: money(mark, currency, decimals),
        text_at,
        height=_CHART_PX,
    )
    layout.addWidget(chart)
    layout.addStretch(1)
    return card


def title_colors(theme: Theme, lines: Sequence[LineItem]) -> dict[str, str]:
    """Couleur de chaque titre : la même dans l'anneau et dans la liste. Les petits restent gris.

    Args:
        theme: Thème actif.
        lines: Les titres, le plus gros en premier.
    """
    return {
        line.isin: theme.chart[index] if index < _LARGEST_PARTS else theme.slate_400
        for index, line in enumerate(lines)
    }


def build_titles_card(
    theme: Theme, valuation: ValuationItem, action: QWidget | None = None
) -> Card:
    """Ce que pèse chaque titre.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        action: Bouton à droite du titre.
    """
    card, layout = make_chart_card(theme, tr("Par titre"), action=action)
    weights = [(line.name, line.weight) for line in valuation.lines if line.weight]
    parts = _parts(theme, weights, tr("Les autres"))
    unit = tr("titres") if len(weights) > 1 else tr("titre")
    layout.addWidget(make_shares(theme, parts, str(len(weights)), unit))
    layout.addStretch(1)
    return card


def build_currencies_card(theme: Theme, valuation: ValuationItem) -> Card:
    """De quelles monnaies dépend le portefeuille.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
    """
    card, layout = make_chart_card(
        theme,
        tr("Par monnaie"),
        info=tr(
            "C'est ce que contiennent tes titres qui compte, pas la devise dans laquelle tu "
            "les as achetés : un ETF américain acheté en euros dépend du dollar."
        ),
    )
    known = [part for part in valuation.currencies if part.code]
    parts = _parts(theme, _named(known, currency_name), tr("Autres monnaies"))
    if unknown := sum(part.share for part in valuation.currencies if not part.code):
        text = percent(unknown)
        parts.append(Part(tr(SEVERAL_CURRENCIES), unknown, text, theme.slate_300))
    biggest = known[0] if known else None
    figure = percent(biggest.share) if biggest else _DASH
    layout.addWidget(make_shares(theme, parts, figure, biggest.code if biggest else ""))
    layout.addStretch(1)
    return card


def build_places_card(theme: Theme, valuation: ValuationItem) -> Card:
    """Où est l'argent, d'après le pays des sociétés.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
    """
    card, layout = make_chart_card(
        theme,
        tr("Par endroit"),
        info=tr(
            "D'après le pays de chaque société. Pour un fonds, d'après son contenu si Iris "
            "connaît son indice, sinon d'après son nom."
        ),
    )
    bars = [
        RankedBar(tr(PLACE_LABELS[part.code]), part.share, percent(part.share))
        for part in valuation.places
        if part.share >= _SMALLEST_SHOWN
    ]
    if rest := sum(part.share for part in valuation.places if part.share < _SMALLEST_SHOWN):
        known = percent(rest) if rest >= _SMALLEST_SHOWN else tr("moins de 1 %")
        bars.append(RankedBar(tr("Les autres"), rest, known))
    layout.addWidget(make_ranked_bars(theme, bars, largest=1.0))
    layout.addStretch(1)
    return card


def _named(parts: Sequence[SliceItem], name: Callable[[str], str]) -> list[tuple[str, float]]:
    return [(name(part.code), part.share) for part in parts]


def _parts(theme: Theme, weights: Sequence[tuple[str, float | None]], others: str) -> list[Part]:
    """Les plus grosses parts, chacune sa couleur, et tout le reste ensemble en gris."""
    known = [(name, share) for name, share in weights if share]
    main = [
        Part(name, share, percent(share), theme.chart[index])
        for index, (name, share) in enumerate(known[:_LARGEST_PARTS])
    ]
    rest = sum(share for _name, share in known[_LARGEST_PARTS:])
    return [*main, Part(others, rest, percent(rest), theme.slate_400)] if rest else main


def build_notes(theme: Theme, notes: Sequence[str]) -> QWidget:
    """Ce qui manque dans les totaux, juste en dessous d'eux.

    Args:
        theme: Thème actif.
        notes: Les phrases.
    """
    return make_paragraph("\n".join(notes), theme.amber_dark, size=12)
