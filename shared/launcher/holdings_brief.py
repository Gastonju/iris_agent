"""La répartition du portefeuille en texte simple, pour une app reliée : des parts, jamais plus.

Aucune quantité, aucun montant, aucun prix payé, aucune date d'achat. Un pourcentage ne dit pas
combien la personne possède.
"""

from __future__ import annotations

from collections.abc import Iterable

from shared.i18n import long_date, tr
from shared.launcher.fund_cards import currency_name
from shared.launcher.fund_controls import OwnershipItem
from shared.launcher.holdings_cards import PLACE_LABELS, SEVERAL_CURRENCIES
from shared.launcher.holdings_controls import ReviewItem, RiskItem, ShockItem
from shared.launcher.holdings_page import DISCLAIMER
from shared.launcher.ideas_page import number, percent
from shared.launcher.risk_cards import SHOCK_TEXTS

_CURRENCY = "currency"


def write_shares(review: ReviewItem) -> str:
    """Écrit de quoi le portefeuille est fait, et ce qu'il risque.

    Args:
        review: Le portefeuille.
    """
    valuation, risk = review.valuation, review.risk
    shares = {line.isin: line.share for line in risk.lines} if risk else {}
    lines = [
        _line(line.name, line.isin, line.weight, shares.get(line.isin)) for line in valuation.lines
    ]
    parts = [
        _part(tr("Répartition du portefeuille"), lines),
        _part(
            tr("Monnaies"),
            (
                _share(currency_name(p.code) if p.code else tr(SEVERAL_CURRENCIES), p.share)
                for p in valuation.currencies
            ),
        ),
        _part(tr("Régions"), (_share(tr(PLACE_LABELS[p.code]), p.share) for p in valuation.places)),
        _part(tr("À travers tes fonds"), _owned(review.ownership)),
        _part(tr("Risque"), _risk(risk)),
        _part(tr("Et si, demain…"), (_shock(shock, valuation.value) for shock in review.shocks)),
        tr("Iris ne transmet ni quantité, ni montant, ni prix payé."),
        tr(DISCLAIMER),
    ]
    return "\n\n".join(part for part in parts if part)


def _part(title: str, lines: Iterable[str]) -> str:
    kept = [line for line in lines if line]
    return "\n".join((f"## {title}", *kept)) if kept else ""


def _share(name: str, share: float) -> str:
    return f"{name} : {percent(share, decimals=1)}"


def _line(name: str, isin: str, weight: float | None, risk: float | None) -> str:
    if weight is None:
        return f"{name} ({isin}) : {tr('pas de cours')}"
    text = tr("{share} de l'argent").format(share=percent(weight, decimals=1))
    if risk is not None:
        text += ", " + tr("{share} du risque").format(share=percent(risk, decimals=1))
    return f"{name} ({isin}) : {text}"


def _owned(ownership: OwnershipItem | None) -> list[str]:
    if ownership is None:
        return []
    covered = tr("Iris connaît le contenu de {share} de l'argent.")
    return [
        covered.format(share=percent(ownership.covered)),
        *(_share(company.name, company.share) for company in ownership.largest),
    ]


def _risk(risk: RiskItem | None) -> list[str]:
    if risk is None:
        return [tr("Trop peu de recul pour le mesurer.")]
    lines = [
        tr("Mesuré sur {n} semaines, pour {share} de l'argent.").format(
            n=risk.weeks, share=percent(risk.covered)
        ),
        tr("Ampleur habituelle des mouvements sur un an : {share}.").format(
            share=percent(risk.volatility, decimals=1)
        ),
        tr("Perte dépassée une semaine sur vingt : {share}.").format(
            share=percent(risk.bad_week, decimals=1)
        ),
        tr("Quand un fonds Monde bouge de 1 %, il bouge de {n} %.").format(n=number(risk.beta, 2)),
        tr("Nombre de paris vraiment différents : {n}.").format(n=number(risk.bets, 1)),
    ]
    if risk.fall is not None:
        lowest = tr("Sa pire baisse aurait été de {share}, entre le {start} et le {end}.")
        lines.append(
            lowest.format(
                share=percent(risk.fall.share, decimals=1),
                start=long_date(risk.fall.start),
                end=long_date(risk.fall.end),
            )
        )
    return lines


def _shock(shock: ShockItem, value: float) -> str:
    """Une perte imaginée, en part du portefeuille : son montant ne sort pas du PC."""
    about = currency_name(shock.about) if shock.kind == _CURRENCY else shock.about
    text = tr(SHOCK_TEXTS[shock.kind]).format(fall=percent(-shock.fall), about=about)
    return f"{text} → {percent(-shock.loss / value, decimals=1)}" if value else ""
