"""Rapport annuel d'essai, étiqueté comme les vrais (format ESEF)."""

from __future__ import annotations

from collections.abc import Sequence

LEI_SCHEME = "http://standards.iso.org/iso/17442"
_PAGE = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance"
 xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full">
<body><ix:header><ix:resources>{contexts}
<xbrli:unit id="money"><xbrli:measure>iso4217:{currency}</xbrli:measure></xbrli:unit>
<xbrli:unit id="each"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:{currency}
 </xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>xbrli:shares
 </xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
</ix:resources></ix:header>{facts}</body></html>"""
_BALANCES = {"Assets": 200, "EquityAndLiabilities": 200, "Equity": 80, "Liabilities": 120}
_FLOWS = {"Revenue": 100, "ProfitLoss": 10, "ProfitLossAttributableToOwnersOfParent": 10}
_PER_SHARE = ("BasicEarningsLossPerShare", "DilutedEarningsLossPerShare")


def report(
    year: int = 2025,
    issuers: Sequence[str] = (),
    currency: str = "EUR",
    size: int = 1,
    scheme: str = LEI_SCHEME,
    **changes: int,
) -> bytes:
    """Comptes simples et cohérents de deux exercices, pour dix millions d'actions.

    Un exercice est le même dans deux rapports qui se suivent.

    Args:
        year: Le dernier exercice.
        issuers: Codes écrits à côté des périodes, le plus souvent un seul.
        currency: Devise des comptes.
        size: Multiplie tous les montants : une autre société.
        scheme: Registre de ces codes.
        changes: Montants du dernier exercice à écrire autrement, en millions, par étiquette.
    """
    contexts, facts = [], []
    for rank, end in enumerate((year, year - 1)):
        entity = "".join(
            f'<xbrli:entity><xbrli:identifier scheme="{scheme}">{code}</xbrli:identifier>'
            "</xbrli:entity>"
            for code in issuers[rank : rank + 1] or issuers[:1]
        )
        contexts += [
            f'<xbrli:context id="y{end}">{entity}<xbrli:period><xbrli:startDate>{end}-01-01'
            f"</xbrli:startDate><xbrli:endDate>{end}-12-31</xbrli:endDate></xbrli:period>"
            "</xbrli:context>",
            f'<xbrli:context id="e{end}">{entity}<xbrli:period><xbrli:instant>{end}-12-31'
            "</xbrli:instant></xbrli:period></xbrli:context>",
        ]
        growth = (end - 2000) * size
        for tag, amount in {**_FLOWS, **_BALANCES}.items():
            value = changes.get(tag, amount * growth) if end == year else amount * growth
            context = f"{'e' if tag in _BALANCES else 'y'}{end}"
            facts.append(_fact(tag, value, context, 'unitRef="money" scale="6" decimals="-6"'))
        facts += [_fact(tag, growth, f"y{end}", 'unitRef="each"') for tag in _PER_SHARE]
    return _PAGE.format(
        contexts="".join(contexts), currency=currency, facts="".join(facts)
    ).encode()


def _fact(tag: str, value: int, context: str, unit: str) -> str:
    sign = ' sign="-"' if value < 0 else ""
    return (
        f'<p><ix:nonFraction name="ifrs-full:{tag}" contextRef="{context}" {unit}{sign}>'
        f"{abs(value)}</ix:nonFraction></p>"
    )
