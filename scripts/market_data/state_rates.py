"""Ce que rapporte l'argent prêté aux États : zone euro et États-Unis.

La Banque centrale européenne publie la courbe des États les mieux notés de la zone euro, et son
propre taux. Le Trésor américain publie la sienne, avec et sans l'inflation attendue.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

from modules.portfolio.entities.economy import Level, Rates, Zone
from modules.portfolio.use_cases.follow_prices import known_day
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import MissingFileError, download

ECB_NOTICE = "Source: ECB statistics."
TREASURY_NOTICE = "Yield curve: U.S. Department of the Treasury."

_ECB_HOST = "data-api.ecb.europa.eu"
_ECB = f"https://{_ECB_HOST}/service/data"
# États notés AAA, taux au comptant, à trois mois, deux ans et dix ans.
_CURVE = "YC/B.U2.EUR.4F.G_N_A.SV_C_YM"
_SHORT, _TWO_YEARS, _TEN_YEARS = "SR_3M", "SR_2Y", "SR_10Y"
# Taux des dépôts des banques auprès de la BCE : c'est lui qui fixe les autres.
_POLICY = "FM/D.U2.EUR.4F.KR.DFR.LEV"

_TREASURY_HOST = "home.treasury.gov"
_TREASURY = (
    f"https://{_TREASURY_HOST}/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type={curve}&field_tdr_date_value={year}&page&_format=csv"
)
_NOMINAL, _REAL = "daily_treasury_yield_curve", "daily_treasury_real_yield_curve"

_MAX_BYTES = 5_000_000
_YEAR = timedelta(days=365)
_MARGIN = timedelta(days=10)
_OLDEST = timedelta(days=10)
_PERCENT = 100

_Series = Mapping[date, float]


def read_euro_rates(today: date, report: SourceReport) -> Rates:
    """Lit les taux de la zone euro et leur niveau un an plus tôt.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La BCE ne répond pas.
        ValueError: Une série est absente, trop ancienne, ou n'a pas le format attendu.
    """
    since = (today - _YEAR - _MARGIN).isoformat()
    curve, policy = (
        _read_ecb(f"{_ECB}/{series}?startPeriod={since}&format=csvdata&detail=dataonly")
        for series in (f"{_CURVE}.{_SHORT}+{_TWO_YEARS}+{_TEN_YEARS}", _POLICY)
    )
    try:
        levels = {name: _level(curve[name], today) for name in (_SHORT, _TWO_YEARS, _TEN_YEARS)}
        decided = _level(next(iter(policy.values())), today)
    except (KeyError, StopIteration) as error:
        raise ValueError("taux de la BCE incomplets") from error
    report.measure(last_day=levels[_TEN_YEARS].day.isoformat())
    return Rates(
        Zone.EURO_AREA, decided, levels[_SHORT], levels[_TWO_YEARS], levels[_TEN_YEARS], None
    )


def _read_ecb(url: str) -> dict[str, dict[date, float]]:
    """Valeurs de chaque série, rangées par la fin de son code."""
    text = download(url, _ECB_HOST, _MAX_BYTES).read().decode("utf-8")
    found: dict[str, dict[date, float]] = {}
    try:
        for row in csv.DictReader(io.StringIO(text)):
            day = date.fromisoformat(row["TIME_PERIOD"])
            series = found.setdefault(row["KEY"].rpartition(".")[2], {})
            series[day] = _share(row["OBS_VALUE"])
    except (KeyError, TypeError) as error:
        raise ValueError("colonnes de la BCE inattendues") from error
    return found


def read_dollar_rates(today: date, report: SourceReport) -> Rates:
    """Lit les taux des États-Unis et leur niveau un an plus tôt.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: Le Trésor américain ne répond pas.
        ValueError: Une série est absente, trop ancienne, ou n'a pas le format attendu.
    """
    nominal, real = (_read_treasury(curve, today) for curve in (_NOMINAL, _REAL))
    levels = [
        _level({day: rate for day, row in curve.items() if (rate := row.get(name))}, today)
        for curve, name in (
            (nominal, "3 mo"),
            (nominal, "2 yr"),
            (nominal, "10 yr"),
            (real, "10 yr"),
        )
    ]
    report.measure(last_day=levels[2].day.isoformat())
    return Rates(Zone.UNITED_STATES, None, *levels)


def _read_treasury(curve: str, today: date) -> dict[date, dict[str, float]]:
    """Taux de chaque jour depuis plus d'un an, par durée en minuscules."""
    found: dict[date, dict[str, float]] = {}
    # Début janvier, le taux d'il y a un an est encore dans le fichier de l'année d'avant.
    for year in range((today - _YEAR - _MARGIN).year, today.year + 1):
        url = _TREASURY.format(year=year, curve=curve)
        try:
            text = download(url, _TREASURY_HOST, _MAX_BYTES).read().decode("utf-8-sig")
        except MissingFileError:
            if year < today.year:
                raise
            # Il naît avec le premier taux de l'année. `_level` refuse un taux trop ancien.
            continue
        rows = csv.DictReader(io.StringIO(text))
        if "Date" not in (rows.fieldnames or ()):
            raise ValueError("colonnes du Trésor américain inattendues")
        for row in rows:
            day = datetime.strptime(row["Date"], "%m/%d/%Y").date()  # noqa: DTZ007
            # Une durée créée en cours d'année n'a pas de valeur avant.
            found[day] = {
                name.lower(): _share(text)
                for name, text in row.items()
                if name and name != "Date" and text
            }
    return found


def _level(series: _Series, today: date) -> Level:
    """Dernière valeur, et celle d'un an plus tôt.

    Raises:
        ValueError: La série est vide, ou trop ancienne.
    """
    day = max((day for day in series if day <= today), default=None)
    if day is None or today - day > _OLDEST:
        raise ValueError(f"taux trop anciens : {day}")
    before = known_day(series, day - _YEAR)
    return Level(day, series[day], None if before is None else series[before])


def _share(text: str) -> float:
    """Un pourcentage écrit en texte, en part : « 2.75 » devient 0,0275.

    Raises:
        ValueError: Ce n'est pas un nombre.
    """
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("taux illisible")
    # Les chiffres de la BCE se republient tels quels : la virgule est déplacée, rien n'est arrondi.
    return float(Decimal(text) / _PERCENT)
