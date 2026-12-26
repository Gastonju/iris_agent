"""Titres d'essai, et une édition comme en prépare la tâche de nuit."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from modules.portfolio.entities.security import Income, Security, SecurityKind
from scripts.market_data.manifest import stage, write_manifest
from scripts.market_data.publish import write_securities
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sources import SOURCES

LISTED_ON = date(2026, 12, 26)


def share(isin: str, name: str, places: int = 10, *aliases: str) -> Security:
    """Une action."""
    return Security(isin, name, SecurityKind.SHARE, None, places, aliases)


def receipt(isin: str, name: str, places: int = 5) -> Security:
    """Un certificat d'action étrangère."""
    return Security(isin, name, SecurityKind.RECEIPT, None, places)


def fund(
    isin: str, name: str, places: int = 10, income: Income = Income.KEPT, *aliases: str
) -> Security:
    """Un ETF."""
    return Security(isin, name, SecurityKind.FUND, income, places, aliases)


TOTAL = share("FR0000120271", "TotalEnergies SE", 46)
TOTAL_GABON = share("GA0000121459", "Total Gabon S.A.", 36)
TOTAL_CANADA = receipt("CA89157V1058", "TotalEnergies SE", 2)
LOREAL = share("FR0000120321", "L'Oréal S.A.", 45)
MAERSK = share("DK0010244508", "A.P. Moller - Maersk A/S", 44)
JPMORGAN = share("US46625H1005", "JPMorgan Chase & Co.", 41)
BMW = share("DE0005190003", "Bayerische Motoren Werke AG", 50, "bmw")
BP = share("GB0007980591", "BP PLC", 25)
BPER = share("IT0000066123", "BPER Banca S.p.A.", 45)
APPLE = share("US0378331005", "Apple Inc.", 42)
NVIDIA = share("US67066G1040", "NVIDIA Corp.", 43)
ORSTED = share("DK0060094928", "Ørsted A/S", 46)
STAPLES = fund("IE00BWBXM385", "SPDR S&P U.S. Consumer Staples Select Sector UCITS ETF", 37)
SP500 = fund("IE00B5BMR087", "iShares Core S&P 500 UCITS ETF", 44)
SP500_PAID = fund("LU0496786574", "Lyxor S&P 500 UCITS ETF - Dist (EUR)", 43, Income.PAID)
SP500_GLUED = fund("IE00BMDPBZ72", "Franklin S&P500 Paris Aligned Climate UCITS ETF", 33)
SP500_DOUBLE = fund("LU0411078552", "Xtrackers S&P 500 2x Leveraged Daily Swap UCITS ETF", 40)
WORLD = fund("LU1681043599", "Amundi MSCI World UCITS ETF - EUR (Acc)", 42, Income.KEPT, "emu")
WORLD_UNSURE = fund("IE000ASR68S5", "MSCI World Autocall UCITS ETF", 5, Income.UNKNOWN)
EMU = fund("LU1646360971", "Lyxor Core MSCI EMU DR UCITS ETF", 40, Income.PAID)

ALL = (
    *(TOTAL, TOTAL_GABON, TOTAL_CANADA, LOREAL, MAERSK, JPMORGAN, BMW, BP, BPER, APPLE, NVIDIA),
    *(ORSTED, STAPLES, SP500, SP500_PAID, SP500_GLUED, SP500_DOUBLE, WORLD, WORLD_UNSURE, EMU),
)


def securities_edition(
    directory: Path,
    securities: Iterable[Security] = ALL,
    day: date = LISTED_ON,
    generation: str = "20261226T041755Z",
) -> dict[str, bytes]:
    """Fichiers en ligne : le manifeste et la liste qu'il cite."""
    prepared, staged = directory / "prepared", directory / generation
    prepared.mkdir(parents=True, exist_ok=True)
    write_securities(day, securities, prepared)
    reports = {source.name: SourceReport() for source in SOURCES}
    datasets = stage(prepared, staged, generation, reports, None)
    write_manifest(staged, generation, datasets, reports, None, {})
    return {path.name: path.read_bytes() for path in staged.iterdir()}
