"""Tests du contrôle des fichiers JSON : lisible ne suffit pas, le contenu doit être plausible."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.entities.company_accounts import Figure, Filing
from scripts.market_data import datasets
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import Family, InvalidDataset, check_dataset
from scripts.market_data.publish import only_valid, write_accounts, write_quarters, write_releases
from scripts.market_data.record_checks import READING
from scripts.market_data.run_report import SourceReport, Status
from tests._market_samples import (
    CIK,
    FRENCH_FILE,
    ISIN,
    TODAY,
    american_quarters,
    american_years,
    filing,
    french_years,
    release_day,
    release_row,
)

_DAY = date(2026, 11, 5)
_ANNUAL = (datasets.FRENCH_ACCOUNTS, datasets.AMERICAN_ACCOUNTS)
_COMPANIES = (*_ANNUAL, datasets.AMERICAN_QUARTERS)
_Change = Callable[[dict[str, Any]], object]


def _write(family: Family, directory: Path) -> Path:
    """Écrit un fichier sain de cette famille, comme la tâche de nuit."""
    path = directory / family.file_name("2026-11")
    if family is datasets.FRENCH_ACCOUNTS:
        return write_accounts([french_years()], path)
    if family is datasets.AMERICAN_ACCOUNTS:
        return write_accounts([american_years()], path)
    if family is datasets.AMERICAN_QUARTERS:
        return write_quarters([american_quarters()], path)
    return write_releases(release_day(_DAY, 1, 2, missed=(3,)), directory)


def _refusal(family: Family, directory: Path, change: _Change) -> str:
    """Abîme la seule société, ou le seul jour, d'un fichier sain, puis donne la raison du refus."""
    path = _write(family, directory)
    content = json.loads(gzip.decompress(path.read_bytes()))
    (key,) = content
    change(content[key])
    path.write_bytes(gzip.compress(json.dumps(content).encode()))
    with pytest.raises(InvalidDataset, match="1 contenus refusés, dont") as caught:
        check_dataset(path, family, TODAY)
    assert key in str(caught.value)
    return str(caught.value)


def _set(name: str, value: Any) -> _Change:
    return lambda entry: entry.update({name: value})


def _set_period(index: int, name: str, value: Any) -> _Change:
    return lambda entry: entry["periods"][index].update({name: value})


def _set_figure(name: str, value: Any) -> _Change:
    return lambda entry: entry["periods"][0]["figures"].update({name: value})


class TestEveryFamily:
    """Ce que tous les fichiers JSON partagent."""

    @pytest.mark.parametrize(
        "family", (*_COMPANIES, datasets.AMERICAN_RELEASES), ids=lambda f: f.source.name
    )
    def test_file_written_by_the_job_is_accepted(self, tmp_path: Path, family: Family) -> None:
        assert check_dataset(_write(family, tmp_path), family, TODAY).records == 1

    def test_every_json_family_has_its_own_check(self) -> None:
        checks = [family.check for family in datasets.FAMILIES if not family.columns]
        assert None not in checks
        assert len(set(checks)) == len(checks) == 15

    def test_json_family_without_a_check_is_never_published(self, tmp_path: Path) -> None:
        family = Family("other.json.gz", datasets.AMERICAN_ACCOUNTS.source)
        path = tmp_path / "other.json.gz"
        path.write_bytes(gzip.compress(b'{"a": 1}'))
        with pytest.raises(InvalidDataset, match="aucun contrôle"):
            check_dataset(path, family, TODAY)

    def test_same_company_written_twice_is_refused(self, tmp_path: Path) -> None:
        path = _write(datasets.AMERICAN_ACCOUNTS, tmp_path)
        text = gzip.decompress(path.read_bytes()).decode().strip()
        path.write_bytes(gzip.compress(f"{text[:-1]},{text[1:]}".encode()))
        with pytest.raises(InvalidDataset, match="deux fois"):
            check_dataset(path, datasets.AMERICAN_ACCOUNTS, TODAY)

    def test_endless_nesting_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "accounts-us.json.gz"
        path.write_bytes(gzip.compress(b'{"a":' * 99_999))
        with pytest.raises(InvalidDataset, match="illisible"):
            check_dataset(path, datasets.AMERICAN_ACCOUNTS, TODAY)

    @pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
    def test_number_without_end_is_refused(self, tmp_path: Path, value: str) -> None:
        path = _write(datasets.AMERICAN_ACCOUNTS, tmp_path)
        text = gzip.decompress(path.read_bytes()).decode()
        assert "50000000.0" in text
        path.write_bytes(gzip.compress(text.replace("50000000.0", value).encode()))
        with pytest.raises(InvalidDataset, match="nombre impossible|montant illisible"):
            check_dataset(path, datasets.AMERICAN_ACCOUNTS, TODAY)


@pytest.mark.parametrize("family", _COMPANIES, ids=lambda family: family.file_name())
class TestCompanies:
    """Ce que partagent les comptes français, américains, annuels et trimestriels."""

    @pytest.mark.parametrize(
        "field",
        "name tickers published source currency standard scope tags periods".split(),
    )
    def test_every_field_is_required(self, tmp_path: Path, family: Family, field: str) -> None:
        assert "champs inattendus" in _refusal(family, tmp_path, lambda entry: entry.pop(field))

    @pytest.mark.parametrize("field", ["start", "end", "figures"])
    def test_every_field_of_a_period_is_required(
        self, tmp_path: Path, family: Family, field: str
    ) -> None:
        reason = _refusal(family, tmp_path, lambda entry: entry["periods"][0].pop(field))
        assert "période incomplète" in reason

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            (_set("extra", 1), "champs inattendus"),
            (_set("name", ""), "nom absent"),
            (_set("name", 5), "nom absent"),
            (_set("tickers", "CMP"), "codes boursiers"),
            (_set("tickers", [""]), "codes boursiers"),
            (_set("source", "https://example.com/rapport"), "adresse du rapport"),
            (_set("source", None), "forme inattendue"),
            (_set("currency", "euros"), "devise"),
            (_set("currency", "usd"), "devise"),
            (_set("currency", None), "forme inattendue"),
            (_set("standard", "french-gaap"), "norme"),
            (_set("scope", "parent"), "périmètre"),
            (_set("published", f"{TODAY + timedelta(1)}"), "publication impossible"),
            (_set("published", "2025-01-01"), "publication impossible"),
            (_set("published", "20260220"), "date mal écrite"),
            (_set("published", 20_260_220), "forme inattendue"),
            (_set("periods", []), "aucune période"),
            (_set("periods", {}), "aucune période"),
            (_set("periods", None), "forme inattendue"),
            (_set("tags", {}), "provenance inconnue"),
            (_set("tags", []), "forme inattendue"),
            (_set("reading", 0), "version de lecture"),
            (_set("reading", READING + 1), "version de lecture"),
            (_set("reading", True), "version de lecture"),
            (_set("reading", None), "version de lecture"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_wrong_company(
        self, tmp_path: Path, family: Family, change: _Change, expected: str
    ) -> None:
        assert expected in _refusal(family, tmp_path, change)

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            (_set_figure("net_income_group", "7"), "montant illisible"),
            (_set_figure("net_income_group", True), "montant illisible"),
            (_set_figure("net_income_group", None), "montant illisible"),
            (_set_figure("happiness", 7), "Figure"),
            (_set_figure("cash", 7), "provenance inconnue"),
            (_set_period(0, "figures", {}), "aucun chiffre"),
            (_set_period(0, "extra", 1), "champs inattendus"),
            (_set_period(0, "start", "2026-02-30"), ""),
            (_set_period(0, "tags", {"net_income_group": "ProfitOfTheMonth"}), "provenance"),
            # Une étiquette officielle, mais celle d'un autre chiffre.
            (_set_period(0, "tags", {"net_income_group": "Assets"}), "provenance"),
            (_set_period(0, "rejected", {"net_income_group": "negative_sales"}), "montré et refus"),
            (_set_period(0, "rejected", {"cash": "because"}), "Rejection"),
            (_set_period(0, "restated", ["cash"]), "chiffre absent"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_wrong_period(
        self, tmp_path: Path, family: Family, change: _Change, expected: str
    ) -> None:
        assert expected in _refusal(family, tmp_path, change)

    def test_accounts_read_by_an_older_version_stay_valid(
        self, tmp_path: Path, family: Family
    ) -> None:
        path = _write(family, tmp_path)
        content = json.loads(gzip.decompress(path.read_bytes()))
        for entry in content.values():
            assert entry.pop("reading") == READING
        path.write_bytes(gzip.compress(json.dumps(content).encode()))
        assert check_dataset(path, family, TODAY).records == 1

    def test_same_period_twice_is_refused(self, tmp_path: Path, family: Family) -> None:
        def repeat(entry: dict[str, Any]) -> None:
            entry["periods"].insert(0, entry["periods"][0])

        assert "périodes en double" in _refusal(family, tmp_path, repeat)

    def test_periods_in_the_wrong_order_are_refused(self, tmp_path: Path, family: Family) -> None:
        reason = _refusal(family, tmp_path, lambda entry: entry["periods"].reverse())
        assert "périodes en double" in reason


class TestIdentity:
    """Chaque compte est rangé sous le numéro de sa société, et cite un rapport à elle."""

    @pytest.mark.parametrize(
        ("family", "keys"),
        [
            # Le premier code français a une faute de frappe : son chiffre de contrôle est faux.
            (datasets.FRENCH_ACCOUNTS, ("FR0000120272", "TotalEnergies", CIK)),
            (datasets.AMERICAN_ACCOUNTS, ("0001234", "0", "12345678901", ISIN, "../1")),
            (datasets.AMERICAN_QUARTERS, ("0001234", "-5", ISIN)),
        ],
        ids=lambda value: value.file_name() if isinstance(value, Family) else "",
    )
    def test_impossible_company_is_refused(
        self, tmp_path: Path, family: Family, keys: tuple[str, ...]
    ) -> None:
        path = _write(family, tmp_path)
        (entry,) = json.loads(gzip.decompress(path.read_bytes())).values()
        for key in keys:
            path.write_bytes(gzip.compress(json.dumps({key: entry}).encode()))
            with pytest.raises(InvalidDataset, match="code de société impossible"):
                check_dataset(path, family, TODAY)

    @pytest.mark.parametrize(
        "source",
        [
            filing("77"),
            filing().replace("https", "http"),
            filing().replace("000001-index", "000002-index"),
            filing().removesuffix("-index.htm"),
            FRENCH_FILE,
        ],
        ids=["autre société", "sans protection", "autre dépôt", "sans page", "autre pays"],
    )
    @pytest.mark.parametrize("family", [datasets.AMERICAN_ACCOUNTS, datasets.AMERICAN_QUARTERS])
    def test_american_figures_cite_a_filing_of_the_same_company(
        self, tmp_path: Path, family: Family, source: str
    ) -> None:
        assert "adresse du rapport" in _refusal(family, tmp_path, _set("source", source))

    def test_french_figures_cite_the_official_storage(self, tmp_path: Path) -> None:
        for source in (filing(), FRENCH_FILE.replace("https://", "https://a.fr/")):
            reason = _refusal(datasets.FRENCH_ACCOUNTS, tmp_path, _set("source", source))
            assert "adresse du rapport" in reason

    def test_french_accounts_follow_the_international_standard(self, tmp_path: Path) -> None:
        reason = _refusal(datasets.FRENCH_ACCOUNTS, tmp_path, _set("standard", "us-gaap"))
        assert "norme" in reason


@pytest.mark.parametrize("family", _ANNUAL, ids=lambda family: family.file_name())
class TestYears:
    """Un exercice dure un an, et n'est jamais calculé."""

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            (_set_period(0, "start", "2025-10-01"), "durée anormale"),
            (_set_period(1, "start", "2023-01-01"), "durée anormale"),
            (_set_figure("assets", -5), "négatif"),
            (_set_figure("assets", 0), "nul ou négatif"),
            (_set_figure("eps_basic", -1.5), "signes contraires"),
            (_set_figure("eps_basic", 1e9), "plus grand que le bénéfice"),
            (_set_period(1, "comparative", False), "comparaison mal noté"),
            (_set_period(0, "comparative", True), "comparaison mal noté"),
            (_set_period(0, "restated", ["net_income_group"]), "ne se calcule pas"),
            (_set_period(0, "derived", [{"figures": ["net_income_group"]}]), "ne se calcule pas"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_wrong_year(
        self, tmp_path: Path, family: Family, change: _Change, expected: str
    ) -> None:
        assert expected in _refusal(family, tmp_path, change)

    def test_unfinished_year_is_refused(self, tmp_path: Path, family: Family) -> None:
        path = _write(family, tmp_path)
        with pytest.raises(InvalidDataset, match="publication impossible"):
            check_dataset(path, family, date(2025, 12, 30))


_OLDER_FILING = {"source": filing(number=9, year=25), "published": "2025-02-20"}


def _older(**changes: Any) -> _Change:
    """Fait venir le deuxième exercice d'un rapport plus ancien."""

    def change(entry: dict[str, Any]) -> None:
        year = entry["periods"][1]
        del year["comparative"]
        year.update({**_OLDER_FILING, **changes})

    return change


class TestOlderReports:
    """Un exercice repris d'un rapport plus ancien dit lequel."""

    _FAMILY = datasets.AMERICAN_ACCOUNTS

    def test_history_written_by_the_job_is_accepted(self, tmp_path: Path) -> None:
        report = american_years()
        latest, before = report.accounts.periods
        oldest = replace(
            before,
            start=date(2023, 1, 1),
            end=date(2023, 12, 31),
            filing=Filing(date(2025, 2, 20), _OLDER_FILING["source"]),
        )
        accounts = replace(report.accounts, periods=(latest, before, oldest))
        path = write_accounts(
            [replace(report, accounts=accounts)], tmp_path / self._FAMILY.file_name()
        )
        assert check_dataset(path, self._FAMILY, TODAY).records == 1
        (entry,) = json.loads(gzip.decompress(path.read_bytes())).values()
        assert [
            sorted(year.keys() & {"comparative", *_OLDER_FILING}) for year in entry["periods"]
        ] == [
            [],
            ["comparative"],
            ["published", "source"],
        ]

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            (_older(published=None), "forme inattendue"),
            (_older(published="2024-12-30"), "publication impossible"),
            (_older(published="2026-02-21"), "publication impossible"),
            (_older(source=filing("77")), "adresse du rapport"),
            (_older(comparative=True), "comparaison mal noté"),
            (_set_period(1, "source", _OLDER_FILING["source"]), "origine incomplet"),
            (_set_period(0, "published", "2026-02-20"), "origine incomplet"),
            (lambda entry: entry["periods"][0].update(_OLDER_FILING), "origine inattendu"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_wrong_origin(self, tmp_path: Path, change: _Change, expected: str) -> None:
        assert expected in _refusal(self._FAMILY, tmp_path, change)

    def test_recent_year_cannot_follow_an_older_report(self, tmp_path: Path) -> None:
        def add_a_year(entry: dict[str, Any]) -> None:
            oldest = {
                **entry["periods"][1],
                "start": "2023-01-01",
                "end": "2023-12-31",
            }
            _older()(entry)
            entry["periods"].append(oldest)

        assert "sans rapport d'origine" in _refusal(self._FAMILY, tmp_path, add_a_year)

    def test_quarters_have_no_older_report(self, tmp_path: Path) -> None:
        change = _set_period(1, "source", filing(number=9))
        assert "champs inattendus" in _refusal(datasets.AMERICAN_QUARTERS, tmp_path, change)


class TestQuarters:
    """Un trimestre est publié tel quel, ou calculé : dans ce cas, le calcul est vérifiable."""

    _FAMILY = datasets.AMERICAN_QUARTERS

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            (_set_period(0, "start", "2026-08-15"), "durée anormale"),
            (_set_period(0, "end", "2026-10-31"), "durée anormale"),
            (_set_period(1, "start", "2026-01-01"), "autre période"),
            (_set_figure("diluted_shares", 0), "aucune action"),
            (_set_figure("diluted_shares", -5), "négatif"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_wrong_quarter(self, tmp_path: Path, change: _Change, expected: str) -> None:
        assert expected in _refusal(self._FAMILY, tmp_path, change)

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ({"minus": ["2026-01-01", "2026-02-28"]}, "autre période"),
            ({"whole": ["2025-01-01", "2026-06-30"]}, "autre période"),
            ({"whole": ["2026-01-01", "2026-09-30"]}, "autre période"),
            ({"minus": ["2026-01-01"]}, "mal décrit"),
            ({"minus": None}, "forme inattendue"),
            ({"figures": ["cash"], "verified": []}, "ne se calcule pas"),
            ({"figures": [], "verified": ["net_income_group"]}, "vérification sans calcul"),
            ({"extra": 1}, "mal décrit"),
        ],
        ids=lambda value: "+".join(value) if isinstance(value, dict) else "",
    )
    def test_wrong_calculation(self, tmp_path: Path, change: dict[str, Any], expected: str) -> None:
        reason = _refusal(
            self._FAMILY, tmp_path, lambda entry: entry["periods"][1]["derived"][0].update(change)
        )
        assert expected in reason

    def test_average_is_never_a_calculation(self, tmp_path: Path) -> None:
        def average(entry: dict[str, Any]) -> None:
            spring = entry["periods"][1]
            spring["figures"]["diluted_shares"] = 5e6
            spring["derived"][0]["figures"].append("diluted_shares")

        assert "ne se calcule pas" in _refusal(self._FAMILY, tmp_path, average)

    def test_figure_is_calculated_only_once(self, tmp_path: Path) -> None:
        def twice(entry: dict[str, Any]) -> None:
            entry["periods"][1]["derived"] *= 2

        assert "calculé deux fois" in _refusal(self._FAMILY, tmp_path, twice)


class TestReleases:
    """Les annonces d'un jour, et les dépôts qui restent à lire."""

    _FAMILY = datasets.AMERICAN_RELEASES

    @pytest.mark.parametrize("field", sorted(release_row(_DAY)))
    def test_every_field_is_required(self, tmp_path: Path, field: str) -> None:
        reason = _refusal(self._FAMILY, tmp_path, lambda day: day["releases"][0].pop(field))
        assert "champs inattendus" in reason

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ({"company": "77"}, "adresse du dépôt"),
            ({"company": 1234}, "forme inattendue"),
            ({"company": "0320193"}, "société inconnue"),
            ({"source": "https://example.com"}, "adresse du dépôt"),
            ({"name": " "}, "nom ou code"),
            ({"tickers": []}, "nom ou code"),
            ({"sector": "banque"}, "activité"),
            ({"headline": ""}, "titre absent"),
            ({"outlook": None}, "texte illisible"),
            ({"accepted": "2026-11-05"}, ""),
            ({"accepted": "2026115160512"}, "heure de dépôt"),
            ({"accepted": "20261106160512"}, "après le jour"),
        ],
        ids=lambda value: "+".join(value) if isinstance(value, dict) else "",
    )
    def test_wrong_release(self, tmp_path: Path, change: dict[str, Any], expected: str) -> None:
        reason = _refusal(self._FAMILY, tmp_path, lambda day: day["releases"][0].update(change))
        assert expected in reason

    def test_same_filing_twice_is_refused(self, tmp_path: Path) -> None:
        reason = _refusal(
            self._FAMILY, tmp_path, lambda day: day["releases"].append(release_row(_DAY, 2))
        )
        assert "dépôt en double" in reason
        # Un dépôt ne peut pas être à la fois lu et à relire.
        number = f"{int(CIK):010d}-26-000001"
        reason = _refusal(self._FAMILY, tmp_path, lambda day: day["missed"].append(number))
        assert "dépôt en double" in reason

    def test_same_filing_on_two_days_is_refused(self, tmp_path: Path) -> None:
        path = _write(self._FAMILY, tmp_path)
        days = json.loads(gzip.decompress(path.read_bytes()))
        days["2026-11-06"] = {"missed": [], "releases": [release_row(_DAY, 1)]}
        path.write_bytes(gzip.compress(json.dumps(days).encode()))
        with pytest.raises(InvalidDataset, match="2026-11-06 : dépôt en double"):
            check_dataset(path, self._FAMILY, TODAY)

    @pytest.mark.parametrize("missed", [["1"], ["../x"], [5], None])
    def test_wrong_list_of_unread_filings(self, tmp_path: Path, missed: Any) -> None:
        _refusal(self._FAMILY, tmp_path, _set("missed", missed))

    def test_unknown_field_is_refused(self, tmp_path: Path) -> None:
        reason = _refusal(self._FAMILY, tmp_path, _set("note", "x"))
        assert "champs inattendus" in reason

    @pytest.mark.parametrize("day", ["2026-12-27", "05/11/2026", "20261105"])
    def test_wrong_day(self, tmp_path: Path, day: str) -> None:
        path = tmp_path / "results-us-2026-11.json.gz"
        path.write_bytes(gzip.compress(json.dumps({day: {"missed": [], "releases": []}}).encode()))
        with pytest.raises(InvalidDataset, match="1 contenus refusés"):
            check_dataset(path, self._FAMILY, TODAY)


class TestOnlyValid:
    """Une société douteuse est laissée de côté, et les autres passent."""

    @pytest.mark.parametrize(
        ("family", "make", "ids"),
        [
            (datasets.FRENCH_ACCOUNTS, french_years, (ISIN, "FR0000131104")),
            (datasets.AMERICAN_ACCOUNTS, american_years, ("1234", "77")),
            (datasets.AMERICAN_QUARTERS, american_quarters, ("1234", "77")),
        ],
        ids=["France", "États-Unis, années", "États-Unis, trimestres"],
    )
    def test_only_the_wrong_company_is_left_out(
        self,
        tmp_path: Path,
        family: Family,
        make: Callable[[str], CompanyReport],
        ids: tuple[str, str],
    ) -> None:
        sound, wrong = map(make, ids)
        wrong.accounts.periods[0].figures[Figure.NET_INCOME_GROUP] = float("nan")  # type: ignore[index]
        report = SourceReport()
        kept = only_valid([sound, wrong], family, TODAY, report)
        assert kept == [sound]
        assert report.rejected == {ids[1]: "montant illisible"}
        # Un refus est le résultat normal d'un contrôle, pas une panne.
        assert report.status is Status.SUCCESS
        write = write_quarters if family is datasets.AMERICAN_QUARTERS else write_accounts
        assert check_dataset(write(kept, tmp_path / "x.json.gz"), family, TODAY).records == 1
