"""Cartes du risque d'un portefeuille : trois jauges, ce qu'une mauvaise période coûterait, et si le
rendement en valait la peine.

Une mesure est toujours montrée avec ses seuils, et ce qu'elle ne dit pas se lit derrière le « i ».
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.charts import RangeBar, ZoneBar
from shared.launcher.dashboard import (
    Figure,
    RankedBar,
    make_chart_card,
    make_figure_card,
    make_legend,
    make_ranked_bars,
    make_row,
)
from shared.launcher.fund_cards import currency_name
from shared.launcher.holdings_controls import RewardItem, RiskItem, ShockItem, ValuationItem
from shared.launcher.ideas_page import number, percent, short_money
from shared.launcher.widgets import Card, make_label, make_paragraph, make_pill
from shared.ui_theme.theme import Theme

_FUND = "fund"
_CURRENCY = "currency"
_GREEN, _AMBER, _RED = "green", "amber", "red"
# Où commencent l'orange et le rouge, puis la fin de l'échelle dessinée.
CROWDED, CROWDED_END = (0.25, 0.4), 0.6
BETS, BETS_END = (3.0, 2.0), 5.0
MOVES, MOVES_END = (1.1, 1.5), 2.0
_SHOWN_LINES = 8

# Textes sources en français, à traduire avec `tr()`.
LIGHT_TEXTS = {_GREEN: "Bien", _AMBER: "À surveiller", _RED: "Attention"}
SHOCK_TEXTS = {
    "world": "Bourses du monde : {fall}",
    _CURRENCY: "{about} : {fall}",
    "line": "{about} : {fall}",
}


@dataclass(frozen=True)
class _Gauge:
    """Une mesure de risque. `value` est `None` quand sa place sur l'échelle tromperait."""

    light: str
    name: str
    question: str
    figure: str
    text: str
    rule: str
    value: float | None
    limits: tuple[float, float]
    end: float


def make_light_pill(theme: Theme, light: str) -> QWidget:
    """Pastille d'un voyant. Son texte dit la même chose que sa couleur.

    Args:
        theme: Thème actif.
        light: Voyant, parmi `LIGHT_TEXTS`.
    """
    return make_pill(
        tr(LIGHT_TEXTS[light]),
        fg=theme.slate_700,
        bg=theme.slate_100,
        dot_color={_GREEN: theme.green, _AMBER: theme.amber, _RED: theme.red}[light],
        size=11,
    )


def build_gauges(theme: Theme, valuation: ValuationItem, risk: RiskItem) -> QWidget:
    """Les trois jauges, une carte chacune.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        risk: Son risque.
    """
    cards = []
    for gauge in _gauges(valuation, risk):
        card, layout = make_chart_card(theme, gauge.question, info=gauge.rule)
        row = QHBoxLayout()
        row.addWidget(make_label(gauge.figure, color=theme.slate_900, size=25, bold=True), 1)
        row.addWidget(make_light_pill(theme, gauge.light), 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        if gauge.value is not None:
            layout.addWidget(ZoneBar(theme, gauge.value, gauge.limits, gauge.end, gauge.rule))
        layout.addWidget(make_paragraph(gauge.text, theme.slate_600, size=12))
        layout.addStretch(1)
        cards.append(card)
    return make_row(*cards)


def build_short_gauges(
    theme: Theme, valuation: ValuationItem, risk: RiskItem, action: QWidget
) -> Card:
    """Les trois jauges dans une seule carte.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        risk: Son risque.
        action: Bouton qui ouvre le détail.
    """
    card, layout = make_chart_card(theme, tr("Ton risque"), action=action)
    for gauge in _gauges(valuation, risk):
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(make_paragraph(gauge.name, theme.slate_700, size=12, bold=True), 1)
        row.addWidget(make_label(gauge.figure, color=theme.slate_900, size=16, bold=True))
        row.addWidget(make_light_pill(theme, gauge.light))
        layout.addLayout(row)
        if gauge.value is not None:
            layout.addWidget(ZoneBar(theme, gauge.value, gauge.limits, gauge.end, gauge.rule))
        layout.addWidget(make_paragraph(gauge.text, theme.slate_500, size=11))
    layout.addStretch(1)
    return card


def _gauges(valuation: ValuationItem, risk: RiskItem) -> list[_Gauge]:
    company, text = _heaviest_company(valuation, risk)
    light = str(risk.diversification)
    # Des fonds qui suivent le monde entier bougent comme un seul pari, sans être un danger.
    is_wide = light == _GREEN and risk.bets < BETS[0]
    # Avec surtout des fonds, le voyant ne passe jamais au rouge : l'échelle non plus.
    limits = (BETS[0], 0.0) if light == _AMBER and risk.bets < BETS[1] else BETS
    return [
        _Gauge(
            str(risk.concentration),
            tr("Poids des sociétés"),
            tr("Une société pèse-t-elle trop ?"),
            percent(company),
            text,
            tr(
                "Vert jusqu'à 25 % du risque, orange jusqu'à 40 %. Un fonds ne compte pas : il "
                "contient déjà beaucoup de sociétés."
            ),
            company,
            CROWDED,
            CROWDED_END,
        ),
        _Gauge(
            light,
            tr("Diversification"),
            tr("Tes lignes sont-elles vraiment différentes ?"),
            tr("{bets} sur {n}").format(bets=number(risk.bets, 1), n=len(risk.lines)),
            tr("Une seule ligne mesurée, donc un seul pari.")
            if len(risk.lines) == 1
            else tr("{n} lignes mesurées, qui bougent comme {bets} paris indépendants.").format(
                n=len(risk.lines), bets=number(risk.bets, 1)
            ),
            tr(
                "Vert à partir de 3, orange à partir de 2. Avec surtout des fonds, jamais rouge : "
                "chacun contient déjà beaucoup de sociétés. Des fonds qui suivent de près la "
                "bourse mondiale sont verts : ils sont aussi variés qu'elle."
            ),
            None if is_wide else risk.bets,
            limits,
            BETS_END,
        ),
        _Gauge(
            str(risk.movement),
            tr("Mouvements"),
            tr("Bouge-t-il plus que la bourse ?"),
            tr("{n} fois").format(n=number(risk.beta, 2)),
            tr("Quand un fonds Monde bouge de 10 %, il bouge d'environ {move}.").format(
                move=percent(risk.beta / 10, decimals=1)
            ),
            tr("Vert jusqu'à 1,1 fois ses mouvements, orange jusqu'à 1,5 fois."),
            risk.beta,
            MOVES,
            MOVES_END,
        ),
    ]


def _heaviest_company(valuation: ValuationItem, risk: RiskItem) -> tuple[float, str]:
    """Part du risque de la société qui en porte le plus, et une phrase qui la nomme."""
    kinds = {line.isin: line for line in valuation.lines}
    company = next((line for line in risk.lines if kinds[line.isin].kind != _FUND), None)
    if company is None:
        return 0.0, tr("Tu n'as que des fonds : aucune société ne pèse trop à elle seule.")
    share = max(0.0, company.share)
    text = tr("{name} porte {risk} du risque, pour {weight} de l'argent.").format(
        name=company.name,
        risk=percent(share),
        weight=percent(kinds[company.isin].weight or 0.0),
    )
    return share, text


def build_losses(theme: Theme, valuation: ValuationItem, risk: RiskItem) -> QWidget:
    """Ce qu'une mauvaise période aurait coûté : trois gros chiffres.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        risk: Son risque.
    """
    currency, measured = valuation.currency, valuation.value * risk.covered
    past = tr(
        "Avec ton portefeuille d'aujourd'hui, sur les {n} dernières semaines. C'est une "
        "seule période : une autre, plus agitée, donnerait des pertes plus fortes."
    ).format(n=risk.weeks)
    rough = tr(
        "Ces pertes reposent sur les {n} pires semaines seulement : ce sont des ordres de "
        "grandeur, pas des limites."
    ).format(n=risk.bad_weeks)
    figures = [
        Figure(
            tr("Une mauvaise semaine"),
            short_money(-measured * risk.bad_week, currency),
            tr("Une semaine sur vingt, il aurait perdu plus que cela, soit {share}.").format(
                share=percent(risk.bad_week, decimals=1)
            ),
            info=f"{past} {rough}",
        ),
        Figure(
            tr("Les pires semaines"),
            short_money(-measured * risk.awful_week, currency),
            tr("Perte moyenne de ces semaines-là. Un ordre de grandeur, pas une limite."),
            info=rough,
        ),
    ]
    fall = risk.fall
    if fall is not None:
        after = (
            tr("Rattrapée la semaine du {day}.").format(day=long_date(fall.recovered_on))
            if fall.recovered_on
            else tr("Pas encore rattrapée.")
        )
        when = tr("Entre le {start} et le {end}.").format(
            start=long_date(fall.start), end=long_date(fall.end)
        )
        figures.append(
            Figure(
                tr("Sa pire baisse"),
                percent(-fall.share, decimals=1),
                f"{when} {after}",
                info=past,
            )
        )
    return make_row(*(make_figure_card(theme, figure) for figure in figures))


def build_shocks_card(theme: Theme, currency: str, shocks: Sequence[ShockItem]) -> Card:
    """Ce que coûteraient de mauvaises nouvelles imaginées.

    Args:
        theme: Thème actif.
        currency: Devise des montants.
        shocks: Les nouvelles, une au moins.
    """
    card, layout = make_chart_card(
        theme,
        tr("Et si, demain…"),
        info=tr(
            "Des baisses déjà vues. « Au moins » : des fonds mélangent plusieurs monnaies, et leur "
            "part de celle-ci n'est pas connue."
        ),
    )
    bars = []
    for shock in shocks:
        is_currency = shock.kind == _CURRENCY
        about = currency_name(shock.about) if is_currency else shock.about
        loss = short_money(-shock.loss, currency)
        shown = tr("au moins {loss}") if is_currency else tr("environ {loss}")
        text = tr(SHOCK_TEXTS[shock.kind]).format(fall=percent(-shock.fall), about=about)
        bars.append(RankedBar(text, shock.loss, shown.format(loss=loss), color=theme.chart[3]))
    layout.addWidget(make_ranked_bars(theme, bars))
    layout.addStretch(1)
    return card


def build_origin_card(theme: Theme, valuation: ValuationItem, risk: RiskItem) -> Card:
    """D'où vient le risque, titre par titre, face à l'argent qui y est placé.

    Args:
        theme: Thème actif.
        valuation: Ce que vaut le portefeuille.
        risk: Son risque.
    """
    card, layout = make_chart_card(
        theme,
        tr("D'où vient ton risque"),
        info=tr(
            "Part de chaque titre dans les mouvements de l'ensemble, parmi ceux dont le risque a "
            "pu être mesuré. Un titre peut peser peu dans ton argent et beaucoup dans ton risque."
        ),
    )
    weights = {line.isin: line.weight or 0.0 for line in valuation.lines}
    measured = sum(weights[line.isin] for line in risk.lines) or 1.0
    # Les deux parts se comparent : elles portent sur le même argent, celui qui a été mesuré.
    shares = [(line.name, line.share, weights[line.isin] / measured) for line in risk.lines]
    if rest := shares[_SHOWN_LINES:]:
        others = (tr("Les autres"), sum(line[1] for line in rest), sum(line[2] for line in rest))
        shares = [*shares[:_SHOWN_LINES], others]
    bars = [
        RankedBar(
            name,
            max(0.0, share),
            tr("{risk} pour {weight}").format(risk=percent(share), weight=percent(weight)),
            mark=weight,
        )
        for name, share, weight in shares
    ]
    names = ((tr("Part du risque"), theme.chart[0]), (tr("Part de l'argent"), theme.slate_700))
    layout.addWidget(make_legend(theme, names))
    layout.addWidget(make_ranked_bars(theme, bars))
    layout.addStretch(1)
    return card


def build_reward_card(theme: Theme, risk: RiskItem) -> Card:
    """Le rendement comparé au risque, avec sa marge d'erreur.

    Args:
        theme: Thème actif.
        risk: Le risque du portefeuille.
    """
    limit = tr(
        "Ce calcul suppose des semaines qui ne dépendent pas l'une de l'autre. Avec une crise "
        "au milieu, la vraie fourchette est plus large."
    )
    about = tr(
        "Le ratio de Sharpe compare ce qui a été gagné, au-delà d'un placement sans "
        "risque, à l'ampleur des mouvements. Plus il est haut, mieux c'est."
    )
    card, layout = make_chart_card(
        theme, tr("Le rendement valait-il le risque ?"), info=f"{about} {limit}"
    )
    reward = risk.reward
    if reward is None:
        text = tr(
            "Iris connaît ce que rapporte un placement sans risque en euros et en dollars "
            "seulement. Choisis l'une de ces deux devises en haut de l'écran pour ce calcul."
        )
        layout.addWidget(make_paragraph(text, theme.slate_600))
        layout.addStretch(1)
        return card
    layout.addWidget(make_label(number(reward.value, 2), color=theme.slate_900, size=25, bold=True))
    margin = tr(
        "Avec {n} semaines, sa vraie valeur se trouve entre {low} et {high}, 95 fois sur 100."
    ).format(n=risk.weeks, low=number(reward.low, 2), high=number(reward.high, 2))
    layout.addWidget(_reward_bar(theme, reward, margin))
    world = tr("Fonds Monde : {world}").format(world=number(reward.world, 2))
    own = tr("Le tien : {own}").format(own=number(reward.value, 2))
    layout.addWidget(make_legend(theme, ((own, theme.chart[0]), (world, theme.slate_500))))
    proof = (
        tr("L'écart avec le fonds Monde peut n'être que du hasard.")
        if not reward.is_clear
        else tr("L'écart avec le fonds Monde est net sur cette période.")
    )
    layout.addWidget(make_paragraph(f"{margin} {proof}", theme.slate_600, size=12))
    layout.addStretch(1)
    return card


def _reward_bar(theme: Theme, reward: RewardItem, margin: str) -> RangeBar:
    known = (reward.low, reward.high, reward.world, 0.0)
    room = (max(known) - min(known)) * 0.08
    ends = (min(known) - room, max(known) + room)
    likely = (reward.low, reward.high)
    bar = RangeBar(theme, ends, likely, reward.value, reward.world, margin)
    bar.setToolTip(margin)
    return bar
