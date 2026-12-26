"""Tests de la lecture des rapports annuels européens et du contrôle des comptes."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import pytest

from modules.portfolio.adapters import report_reader
from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.isin import is_valid_isin, isin_from_national_code
from modules.portfolio.use_cases.check_accounts import find_problems

_TODAY = date(2026, 12, 25)
_HEADER = """<?xml version="1.0" encoding="UTF-8"?>{doctype}
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
 xmlns:{prefix}="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full" xmlns:own="http://own/2025">
<body><ix:header><ix:resources>
<xbrli:context id="y25"><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate>
 <xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="e25"><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
</xbrli:context>
<xbrli:context id="y24"><xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate>
 <xbrli:endDate>2024-12-31T00:00:00</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="part"><xbrli:entity><xbrli:segment>
 <xbrldi:explicitMember dimension="ifrs:SegmentsAxis">own:Europe</xbrldi:explicitMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate>
 <xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:unit id="eur"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
<xbrli:unit id="nok"><xbrli:measure>iso4217:NOK</xbrli:measure></xbrli:unit>
<xbrli:unit id="each"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:EUR
 </xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>xbrli:shares
 </xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
</ix:resources></ix:header>{facts}</body></html>"""


def _fact(tag: str, text: str, context: str = "y25", unit: str = "eur", **attributes: str) -> str:
    extra = "".join(f' {name.replace("_", ":")}="{value}"' for name, value in attributes.items())
    return (
        f'<p><ix:nonFraction name="{tag}" contextRef="{context}" unitRef="{unit}"{extra}>'
        f"{text}</ix:nonFraction></p>"
    )


def _page(*facts: str, prefix: str = "ifrs-full", doctype: str = "") -> io.BytesIO:
    page = _HEADER.format(prefix=prefix, doctype=doctype, facts="".join(facts))
    return io.BytesIO(page.encode())


_PROFIT = _fact("ifrs-full:ProfitLoss", "10", scale="6", decimals="-6")


def _figures(*facts: str) -> dict[Figure, float]:
    return dict(read_report(_page(_PROFIT, *facts)).periods[0].figures)


class TestReadEsef:
    """Un chiffre est lu juste, ou pas du tout."""

    def test_two_years_with_units_scales_and_signs(self) -> None:
        accounts = read_report(
            _page(
                _fact(
                    "ifrs-full:Revenue", "1&#xa0;234,5", scale="6", format="ixt:num-comma-decimal"
                ),
                _fact(
                    "ifrs-full:ProfitLoss", "12.5", scale="6", sign="-", format="ixt:numdotdecimal"
                ),
                _fact("ifrs-full:ProfitLoss", "7", "y24", scale="6"),
                _fact("ifrs-full:Assets", "9 000", "e25", scale="3", format="ixt:numspacecomma"),
                _fact("ifrs-full:BasicEarningsLossPerShare", "0.36", unit="each"),
            )
        )
        latest, previous = accounts.periods
        assert accounts.currency == "EUR"
        assert (latest.start, latest.end) == (date(2025, 1, 1), date(2025, 12, 31))
        assert latest.figures == pytest.approx(
            {
                Figure.REVENUE: 1_234_500_000,
                Figure.NET_INCOME: -12_500_000,
                Figure.ASSETS: 9_000_000,
                Figure.EPS_BASIC: 0.36,
            }
        )
        assert previous.end == date(2024, 12, 31)
        assert previous.figures == {Figure.NET_INCOME: 7_000_000}

    def test_figure_of_one_segment_is_not_the_figure_of_the_group(self) -> None:
        assert Figure.REVENUE not in _figures(_fact("ifrs-full:Revenue", "5", "part"))

    def test_own_tag_with_an_official_name_is_ignored(self) -> None:
        assert Figure.REVENUE not in _figures(_fact("own:Revenue", "5"))

    def test_official_tags_are_known_by_address_not_by_prefix(self) -> None:
        accounts = read_report(_page(_fact("std:ProfitLoss", "3"), prefix="std"))
        assert accounts.periods[0].figures == {Figure.NET_INCOME: 3}

    def test_american_page_is_read_with_american_tags(self) -> None:
        page = _page(_fact("ifrs-full:NetIncomeLoss", "4"), _fact("ifrs-full:ProfitLoss", "5"))
        american = page.read().replace(
            b"https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full", b"http://fasb.org/us-gaap/2025"
        )
        figures = read_report(io.BytesIO(american)).periods[0].figures
        assert figures == {Figure.NET_INCOME_GROUP: 4, Figure.NET_INCOME: 5}

    def test_most_precise_value_wins(self) -> None:
        figures = _figures(
            _fact("ifrs-full:Revenue", "1.2", scale="9", decimals="-8"),
            _fact("ifrs-full:Revenue", "1234", scale="6", decimals="-6"),
        )
        assert figures[Figure.REVENUE] == 1_234_000_000

    def test_contradiction_beyond_rounding_gives_no_figure(self) -> None:
        figures = _figures(
            _fact("ifrs-full:Revenue", "100", scale="6", decimals="-6"),
            _fact("ifrs-full:Revenue", "200", scale="6", decimals="-6"),
        )
        assert Figure.REVENUE not in figures

    @pytest.mark.parametrize(
        ("text", "attributes"),
        [
            ("douze", {"format": "ixt:num-word-en"}),
            ("", {}),
            ("5", {"xsi_nil": "true"}),
            ("1,2,3", {"format": "ixt:num-comma-decimal"}),
        ],
    )
    def test_unclear_number_is_left_out(self, text: str, attributes: dict[str, str]) -> None:
        assert Figure.REVENUE not in _figures(_fact("ifrs-full:Revenue", text, **attributes))

    def test_dash_means_zero_when_the_report_says_so(self) -> None:
        figures = _figures(_fact("ifrs-full:Revenue", "—", format="ixt:fixed-zero"))
        assert figures[Figure.REVENUE] == 0

    def test_other_currency_is_not_mixed_in(self) -> None:
        assert Figure.REVENUE not in _figures(_fact("ifrs-full:Revenue", "5", unit="nok"))

    def test_nested_figures_are_both_read(self) -> None:
        nested = _fact("ifrs-full:Revenue", _fact("ifrs-full:Assets", "42", "e25"))
        figures = _figures(nested)
        assert (figures[Figure.REVENUE], figures[Figure.ASSETS]) == (42, 42)

    def test_report_is_the_biggest_page_of_the_archive(self) -> None:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("co/reports/annex.xhtml", "<html/>")
            files.writestr("co/reports/report.xhtml", _page(_PROFIT).read())
            files.writestr("co/META-INF/taxonomy.xml", "<x/>")
        assert read_report(archive).periods[0].figures[Figure.NET_INCOME] == 10_000_000

    @pytest.mark.parametrize("content", [b"", b"%PDF-1.7", b"<html><p>coupe", b"<html/>"])
    def test_document_without_accounts_is_refused(self, content: bytes) -> None:
        with pytest.raises(ReportError):
            read_report(io.BytesIO(content))

    def test_home_made_entity_is_refused(self) -> None:
        page = _page(_PROFIT, doctype='<!DOCTYPE html [<!ENTITY a "aaaa">]>')
        with pytest.raises(ReportError):
            read_report(page)

    @pytest.mark.parametrize(
        "doctype",
        [
            '<!DOCTYPE html [<!ENTITY a "aa"><!ENTITY b "&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;">]>',
            '<!DOCTYPE html [<!ENTITY file SYSTEM "file:///etc/passwd">]>',
            '<!DOCTYPE html [<!ENTITY % far SYSTEM "http://127.0.0.1/x.dtd"> %far;]>',
            "<!DOCTYPE html [<!ELEMENT html ANY>]>",
        ],
        ids=["entités en cascade", "fichier de la machine", "règles d'un autre site", "règles"],
    )
    def test_page_with_its_own_rules_is_refused(self, doctype: str) -> None:
        with pytest.raises(ReportError, match="mal formée"):
            read_report(_page(_PROFIT, doctype=doctype))

    def test_ordinary_doctype_is_accepted_and_never_fetched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_network(*_: object, **__: object) -> None:
            raise AssertionError("aucun accès au réseau")

        monkeypatch.setattr("socket.socket.connect", no_network)
        doctype = '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0//EN" "http://www.w3.org/x.dtd">'
        assert read_report(_page(_PROFIT, doctype=doctype)).periods

    def test_too_deep_or_too_big_document_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ReportError, match="mal formée"):
            read_report(_page(_PROFIT, "<p>" * 5_000 + "</p>" * 5_000))
        monkeypatch.setattr(report_reader, "_MAX_REPORT_BYTES", 1_000)
        with pytest.raises(ReportError, match="trop gros"):
            read_report(_page(_PROFIT))

    def test_broken_archive_is_refused_without_a_crash(self) -> None:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as files:
            files.writestr("report.xhtml", _page(_PROFIT).read())
        whole = archive.getvalue()
        directory = whole.rindex(b"PK\x01\x02")
        damaged = {
            "données": whole[:60] + bytes(40) + whole[100:],
            "chiffré": whole[: directory + 8] + b"\x01" + whole[directory + 9 :],
            "compression inconnue": whole[: directory + 10] + b"\x63" + whole[directory + 11 :],
        }
        assert read_report(io.BytesIO(whole)).periods
        for content in damaged.values():
            with pytest.raises(ReportError):
                read_report(io.BytesIO(content))

    @pytest.mark.parametrize(
        "address",
        [
            "https://own.example/ifrs-full",
            "https://own.example/xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full",
            "https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full/own",
            "https://xbrl.ifrs.org.example/taxonomy/2024-03-27/ifrs-full",
        ],
    )
    def test_only_the_official_address_makes_an_official_tag(self, address: str) -> None:
        page = _page(_PROFIT).read().decode()
        official = "https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full"
        assert official in page
        with pytest.raises(ReportError, match="aucun exercice"):
            read_report(io.BytesIO(page.replace(official, address).encode()))

    def test_origin_of_each_figure_is_kept(self) -> None:
        accounts = read_report(
            _page(
                _PROFIT,
                _fact("ifrs-full:RevenueFromContractsWithCustomers", "5"),
                _fact("ifrs-full:Assets", "42", "e25"),
                _fact("ifrs-full:Assets", "43", "e25"),
            )
        )
        year = accounts.periods[0]
        assert accounts.standard == "ifrs-full"
        assert year.origins[Figure.REVENUE] == Origin("RevenueFromContractsWithCustomers")
        assert not year.origins[Figure.REVENUE].derived
        assert year.rejected == {Figure.ASSETS: Rejection.SELF_CONTRADICTED}
        assert year.origins.keys() == year.figures.keys()

    def test_two_roundings_of_the_same_figure_are_not_a_contradiction(self) -> None:
        exact = _fact("ifrs-full:Revenue", "4279271600", decimals="0")
        rounded = _fact("ifrs-full:Revenue", "4.3", scale="9", decimals="-8")
        assert _figures(rounded, exact)[Figure.REVENUE] == 4_279_271_600


def _year(end: date = date(2025, 12, 31), **figures: float) -> CompanyAccounts:
    named = {Figure(name): value for name, value in figures.items()}
    return CompanyAccounts("EUR", (FiscalPeriod(date(2025, 1, 1), end, named),))


class TestFindProblems:
    """Une mauvaise lecture se voit avant d'être montrée."""

    def test_sound_accounts(self) -> None:
        accounts = _year(assets=100, equity_and_liabilities=100, net_income_group=-10, eps_basic=-2)
        assert find_problems(accounts, _TODAY) == []

    def test_loss_of_the_group_can_be_a_profit_for_common_shares(self) -> None:
        accounts = _year(net_income_group=-10, net_income_common=22, eps_basic=4)
        assert find_problems(accounts, _TODAY) == []

    @pytest.mark.parametrize(
        ("accounts", "expected"),
        [
            (CompanyAccounts("EUR", ()), "aucun exercice"),
            (_year(assets=100, equity_and_liabilities=90), "déséquilibré"),
            (_year(assets=-5), "négatif"),
            (_year(net_income_group=5, eps_basic=-1), "signes contraires"),
            (_year(net_income_group=-5, net_income_common=5, eps_basic=1), "deux signes"),
            (_year(net_income_group=5, eps_basic=5_000), "plus grand que le bénéfice"),
            (_year(net_income_group=-5, eps_diluted=-6), "plus grand que le bénéfice"),
            (_year(end=date(2025, 3, 31)), "durée anormale"),
            (_year(end=date(2026, 12, 31)), "pas encore terminé"),
        ],
    )
    def test_problem_is_named(self, accounts: CompanyAccounts, expected: str) -> None:
        assert expected in " ".join(find_problems(accounts, _TODAY))


@pytest.mark.parametrize("isin", ["FR0000120271", "US0378331005", "NO0010096985", "JP3633400001"])
def test_real_isin_is_accepted(isin: str) -> None:
    assert is_valid_isin(isin)


@pytest.mark.parametrize("isin", ["US0378331005", "US5949181045", "CA82509L1076"])
def test_isin_is_completed_from_the_national_code(isin: str) -> None:
    assert isin_from_national_code(isin[:2], isin[2:11]) == isin


@pytest.mark.parametrize("isin", ["FR0000120272", "FR000012027", "fr0000120271", "", "9" * 12])
def test_mistyped_isin_is_refused(isin: str) -> None:
    assert not is_valid_isin(isin)
