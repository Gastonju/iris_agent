"""Dix-sept rapports annuels, lus à la main dans le document destiné aux investisseurs.

Ces valeurs ne viennent pas du moteur : elles ont été relevées dans les tableaux imprimés, le
26 décembre 2026. Elles servent de juge. `tests/data/reference_accounts.json` contient les comptes
des mêmes sociétés, tels que la tâche de nuit les lit dans les fichiers officiels (documents publics
de la SEC ; comptes français de la DILA, sous Licence Ouverte 2.0). Les cours américains sont ceux
de la SEC. Les sociétés françaises ont un prix d'essai de 100 € : les cours d'Euronext ne se
republient pas sans conditions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_accounts import read_company
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import Quote
from modules.portfolio.use_cases.prepare_statements import prepare_history

_SAMPLE = Path(__file__).parent / "data" / "reference_accounts.json"


@dataclass(frozen=True)
class Report:
    """Ce qu'un rapport imprime : le dernier exercice, puis celui d'avant, en millions.

    Attributes:
        company: Code sous lequel la société est rangée.
        name: Nom usuel.
        end: Dernier jour de l'exercice.
        figures: Montants imprimés, et bénéfice par action dilué (`eps`).
        shares: Actions en circulation, en millions, lues sur la couverture ou dans l'annexe.
    """

    company: str
    name: str
    end: str
    figures: dict[str, tuple[str, str]]
    shares: str | None = None

    def value(self, figure: str, years_ago: int = 0) -> Decimal:
        """Montant imprimé."""
        return Decimal(self.figures[figure][years_ago])


@cache
def reference_entries() -> dict[str, dict[str, Any]]:
    """Fiches publiées, code d'activité et cours de chaque société."""
    loaded: dict[str, dict[str, Any]] = json.loads(_SAMPLE.read_text(encoding="utf-8"))
    return loaded


def reference_record(company: str, day: date) -> CompanyRecord:
    """Une société de référence, telle que l'application la connaîtrait ce jour-là."""
    row = reference_entries()[company]
    published = read_company(company, row["entry"])
    history = prepare_history(published.filed, None, day)
    return CompanyRecord(company, published.name, history, row["industry"], _quote(row["quote"]))


def _quote(row: dict[str, Any]) -> Quote:
    return Quote(
        Decimal(row["price"]),
        row["currency"],
        date.fromisoformat(row["day"]),
        PriceKind(row["kind"]),
        row["source"],
        None if row["jumps"] is None else (),
        row["one_share"],
    )


# `income` et `common_equity` : la part des actions ordinaires, sans les actions préférentielles.
# `investment` : équipements, brevets et logiciels.
REPORTS = (
    Report(
        "320193",
        "Apple",
        "2026-09-26",
        {
            "revenue": ("478834", "416161"),
            "operating": ("158063", "133050"),
            "income": ("132175", "112010"),
            "common_equity": ("112093", "73733"),
            "operating_cash": ("145097", "111482"),
            "investment": ("9041", "12715"),
            "eps": ("8.98", "7.46"),
        },
        "14532.182",
    ),
    Report(
        "789019",
        "Microsoft",
        "2026-06-30",
        {
            "revenue": ("331839", "281724"),
            "operating": ("155237", "128528"),
            "income": ("133749", "101832"),
            "common_equity": ("442387", "343479"),
            "operating_cash": ("182935", "136162"),
            "investment": ("115948", "64551"),
            "eps": ("17.95", "13.64"),
        },
        "7425.545491",
    ),
    Report(
        "19617",
        "JPMorgan Chase",
        "2025-12-31",
        {
            "revenue": ("182447", "177556"),
            # Bénéfice entier : 57 048, puis 58 471.
            "income": ("55681", "56868"),
            "common_equity": ("342393", "324708"),
            "eps": ("20.02", "19.75"),
        },
        "2697.032375",
    ),
    Report(
        "104169",
        "Walmart",
        "2026-01-31",
        {
            "revenue": ("713163", "680985"),
            "operating": ("29825", "29348"),
            "income": ("21893", "19436"),
            "common_equity": ("99617", "91013"),
            "operating_cash": ("41565", "36443"),
            "investment": ("26642", "23783"),
            "eps": ("2.73", "2.41"),
        },
        "7972.402501",
    ),
    Report(
        "18230",
        "Caterpillar",
        "2025-12-31",
        {
            "revenue": ("67589", "64809"),
            "operating": ("11151", "13072"),
            "income": ("8884", "10792"),
            "common_equity": ("21318", "19494"),
            "operating_cash": ("11739", "12035"),
            # Sans le matériel acheté pour être loué à d'autres : 1 465, puis 1 227.
            "investment": ("2821", "1988"),
            "eps": ("18.81", "22.05"),
        },
        "465.287332",
    ),
    Report(
        "63908",
        "McDonald's",
        "2025-12-31",
        {
            "revenue": ("26885", "25920"),
            "operating": ("12393", "11712"),
            "income": ("8563", "8223"),
            "common_equity": ("-1791", "-3797"),
            "operating_cash": ("10551", "9447"),
            "investment": ("3365", "2775"),
            "eps": ("11.95", "11.39"),
        },
        "710.398642",
    ),
    Report(
        "80661",
        "Progressive",
        "2025-12-31",
        {
            "revenue": ("87671", "75372"),
            "income": ("11308", "8463"),
            "common_equity": ("30323", "25591"),
            "eps": ("19.23", "14.40"),
        },
        "586",
    ),
    Report(
        "726728",
        "Realty Income",
        "2025-12-31",
        {
            "revenue": ("5749.377", "5271.142"),
            "income": ("1058.590", "847.893"),
            "common_equity": ("39438.695", "38840.738"),
            "eps": ("1.17", "0.98"),
        },
        "932.440218",
    ),
    Report(
        "93410",
        "Chevron",
        "2025-12-31",
        {
            # Avec les autres produits. Les ventes seules : 184 432, puis 193 414.
            "revenue": ("189031", "202792"),
            "income": ("12299", "17661"),
            "common_equity": ("186450", "152318"),
            "operating_cash": ("33939", "31492"),
            "investment": ("17347", "16448"),
            "eps": ("6.63", "9.72"),
        },
        "1995.385539",
    ),
    Report(
        "1874178",
        "Rivian",
        "2025-12-31",
        {
            "revenue": ("5387", "4970"),
            "operating": ("-3585", "-4689"),
            "income": ("-3646", "-4747"),
            "common_equity": ("4594", "6562"),
            "operating_cash": ("-779", "-1716"),
            "investment": ("1710", "1141"),
            "eps": ("-3.07", "-4.69"),
        },
        "1240.989789",
    ),
    Report(
        "1579878",
        "Figma",
        "2025-12-31",
        {
            "revenue": ("1055.788", "749.011"),
            "operating": ("-1290.457", "-877.433"),
            "income": ("-1250.463", "-732.120"),
            # 2024 : capitaux de 1 324,053, dont 329,441 d'actions préférentielles.
            "common_equity": ("1510.641", "994.612"),
            "operating_cash": ("250.681", "-61.717"),
            # Équipements 4,444, logiciels 3,553 et brevets 5,244 ; en 2024 : 1,977, 4,524 et 0,920.
            "investment": ("13.241", "7.421"),
            "eps": ("-3.71", "-3.74"),
        },
        "521.716108",
    ),
    Report(
        "1639920",
        "Spotify",
        "2025-12-31",
        {
            "revenue": ("17186", "15673"),
            "operating": ("2198", "1365"),
            "income": ("2212", "1138"),
            "common_equity": ("8329", "5525"),
            "operating_cash": ("2933", "2301"),
            "investment": ("61", "17"),
            "eps": ("10.51", "5.50"),
        },
        "205.832527",
    ),
    Report(
        "1306965",
        "Shell",
        "2025-12-31",
        {
            "revenue": ("266886", "284312"),
            "income": ("17837", "16094"),
            "common_equity": ("174392", "178307"),
            "operating_cash": ("42863", "54687"),
            "investment": ("18947", "19601"),
            "eps": ("3.00", "2.53"),
        },
        "5689.891670",
    ),
    Report(
        "FR0000120321",
        "L'Oréal",
        "2025-12-31",
        {
            "revenue": ("44052.0", "43486.8"),
            "operating": ("8386.5", "8249.8"),
            "income": ("6127.2", "6408.7"),
            "common_equity": ("34953.2", "33133.3"),
            "operating_cash": ("8656.9", "8286.0"),
            "investment": ("1495.3", "1641.7"),
            "eps": ("11.44", "11.95"),
        },
        "533.783028",
    ),
    Report(
        "FR0000131104",
        "BNP Paribas",
        "2025-12-31",
        {
            "revenue": ("51223", "48831"),
            "income": ("12225", "11688"),
            "common_equity": ("125513", "128137"),
            "eps": ("10.29", "9.57"),
        },
        "1101.600607",
    ),
    Report(
        "FR0000120271",
        "TotalEnergies",
        "2025-12-31",
        {
            # Droits d'accise compris. Sans eux : 182 344, puis 195 610.
            "revenue": ("201196", "214550"),
            "income": ("13127", "15758"),
            "common_equity": ("114883", "117858"),
            "operating_cash": ("27343", "30854"),
            "investment": ("16953", "14909"),
            "eps": ("5.78", "6.69"),
        },
        "2206.585543",
    ),
    Report(
        "FR001400J770",
        "Air France-KLM",
        "2025-12-31",
        {
            "revenue": ("33007", "31459"),
            "operating": ("2002", "1466"),
            "income": ("1593", "317"),
            "common_equity": ("298", "-1764"),
            "operating_cash": ("5055", "3496"),
            "investment": ("4449", "3728"),
            "eps": ("5.50", "0.93"),
        },
        "262.769869",
    ),
)

# Ce que le moteur ne donne pas, et pourquoi. Aucune de ces valeurs n'est devinée.
_OWN_TAG = "la société range ce chiffre sous une étiquette qu'elle a inventée"
_NO_RATE = "comptes et cours dans deux monnaies, et aucun taux de change n'est branché"
_CERTIFICATE = "le titre coté à New York vaut deux actions, ce que la SEC n'écrit nulle part"
_NEGATIVE_EQUITY = "capitaux propres négatifs : le rapport n'aurait aucun sens"
_LOSS = "bénéfice négatif : le rapport n'aurait aucun sens"
_MOVED = "entrée en bourse dans l'année : la moyenne d'actions ne dit rien du dernier jour"
_CONTINUING = "bénéfice par action des seules activités conservées, jamais employé ici"

_VALUATION = ("market_cap", "price_to_earnings", "price_to_book")


def _all(company: str, metrics: tuple[str, ...], reason: str) -> dict[tuple[str, str], str]:
    return {(company, metric): reason for metric in metrics}


ABSENT = {
    **_all("Figma", ("market_cap", "price_to_book"), _MOVED),
    **_all("Figma", ("price_to_earnings", "eps_growth"), _LOSS),
    **_all("Rivian", ("price_to_earnings", "eps_growth"), _LOSS),
    **_all("McDonald's", ("return_on_equity", "price_to_book"), _NEGATIVE_EQUITY),
    **_all("Air France-KLM", ("return_on_equity",), _NEGATIVE_EQUITY),
    **_all("Spotify", _VALUATION, _NO_RATE),
    **_all("TotalEnergies", _VALUATION, _NO_RATE),
    **_all("Shell", _VALUATION, _CERTIFICATE),
    **_all("Shell", ("eps", "eps_growth"), _CONTINUING),
    **_all("Shell", ("free_cash_flow",), _OWN_TAG),
    **_all("L'Oréal", ("free_cash_flow",), _OWN_TAG),
    **_all("TotalEnergies", ("free_cash_flow",), _OWN_TAG),
    **_all("Air France-KLM", ("free_cash_flow",), _OWN_TAG),
    **_all("BNP Paribas", ("revenue", "revenue_growth", "net_margin"), _OWN_TAG),
}

# Écarts acceptés : la part maximale, puis la raison. Tous sont signalés « estimés » à l'écran.
_AVERAGE = "moyenne d'actions de l'exercice, faute de nombre au dernier jour"
_HYBRID = "actions déduites du bénéfice par action, qui ôte les coupons des titres hybrides"
EXPLAINED = {
    ("Walmart", "market_cap"): ("0.007", _AVERAGE),
    ("Walmart", "price_to_book"): ("0.007", _AVERAGE),
    ("McDonald's", "market_cap"): ("0.009", _AVERAGE),
    ("Chevron", "market_cap"): ("0.071", f"{_AVERAGE} ; rachat de Hess payé en actions en 2025"),
    ("Chevron", "price_to_book"): ("0.071", f"{_AVERAGE} ; rachat de Hess payé en actions en 2025"),
    ("BNP Paribas", "market_cap"): ("0.08", _HYBRID),
    ("BNP Paribas", "price_to_book"): ("0.08", _HYBRID),
}
