"""Tests de la lecture des rapports annuels européens et du contrôle des comptes."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import pytest

from modules.portfolio.adapters import report_reader
from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.accounting_standard import IFRS, US_GAAP, AccountingStandard
from modules.portfolio.entities.company_accounts import (
    COUNTED_IN_SHARES,
    NEVER_NEGATIVE,
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.isin import is_valid_isin, isin_from_national_code
from modules.portfolio.use_cases.build_accounts import has_impossible_sign
from modules.portfolio.use_cases.check_accounts import find_problems, without_wrong_signs
from modules.portfolio.use_cases.extend_history import (
    MOST_YEARS,
    extend_history,
)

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
<xbrli:unit id="count"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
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


def _packed(content: io.BytesIO, name: str) -> io.BytesIO:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr(name, content.getvalue())
    return archive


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

    @pytest.mark.parametrize("name", ["group-2025-en.xbri", "GROUP.ZIP"])
    def test_report_packed_twice_is_found(self, name: str) -> None:
        inner = _packed(_page(_PROFIT), "co/reports/report.xhtml")
        accounts = read_report(_packed(inner, name))
        assert accounts.periods[0].figures[Figure.NET_INCOME] == 10_000_000

    def test_archives_are_not_opened_without_end(self) -> None:
        third = _packed(_packed(_page(_PROFIT), "report.xhtml"), "second.zip")
        with pytest.raises(ReportError, match="aucune page"):
            read_report(_packed(third, "first.zip"))

    def test_page_of_the_first_archive_comes_before_the_inner_one(self) -> None:
        archive = io.BytesIO()
        other = _packed(_page(_fact("ifrs-full:ProfitLoss", "3")), "report.xhtml")
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("other.zip", other.getvalue())
            files.writestr("report.xhtml", _page(_PROFIT).getvalue())
        assert read_report(archive).periods[0].figures[Figure.NET_INCOME] == 10_000_000

    def test_too_big_or_broken_inner_archive_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(ReportError):
            read_report(_packed(io.BytesIO(b"PK but nothing else"), "report.zip"))
        inner = _packed(_page(_PROFIT), "report.xhtml")
        monkeypatch.setattr(report_reader, "_MAX_REPORT_BYTES", 1_000)
        with pytest.raises(ReportError, match="trop gros"):
            read_report(_packed(inner, "report.zip"))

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

    def test_figures_hidden_one_inside_the_other_are_refused(self) -> None:
        # Un demi-méga de texte, ajouté à 450 chiffres ouverts, prenait trente secondes.
        nested = '<ix:nonFraction name="ifrs-full:Revenue" contextRef="c" unitRef="u">'
        body = nested * 450 + "1" * 1_000 + "</ix:nonFraction>" * 450
        with pytest.raises(ReportError, match="mal formée"):
            read_report(_page(_PROFIT, body))

    def test_an_endless_figure_is_left_out(self) -> None:
        figures = read_report(_page(_PROFIT)).periods[0].figures
        endless = _PROFIT.replace("ProfitLoss", "Revenue").replace(">10<", f">{'1' * 5_000}<")
        assert endless.count("1" * 5_000) == 1
        assert read_report(_page(_PROFIT, endless)).periods[0].figures == figures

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

    def test_number_of_shares_has_no_currency(self) -> None:
        figures = _figures(
            _fact("ifrs-full:AdjustedWeightedAverageShares", "2.5", scale="6", unit="count"),
            # Le même chiffre en euros n'est pas un nombre d'actions.
            _fact("ifrs-full:NumberOfSharesOutstanding", "3", "e25", scale="6"),
            _fact("ifrs-full:DilutedEarningsLossPerShare", "0.36", unit="each"),
        )
        assert figures[Figure.DILUTED_SHARES] == 2_500_000
        assert figures[Figure.EPS_DILUTED] == 0.36
        assert Figure.SHARES_OUTSTANDING not in figures

    def test_combined_debt_and_its_parts_are_different_figures(self) -> None:
        figures = _figures(
            _fact("ifrs-full:Borrowings", "90", "e25"),
            _fact("ifrs-full:LongtermBorrowings", "60", "e25"),
            _fact("ifrs-full:CurrentPortionOfLongtermBorrowings", "30", "e25"),
        )
        assert figures[Figure.DEBT] == 90
        assert figures[Figure.NONCURRENT_DEBT] == 60
        assert figures[Figure.CURRENT_PORTION_OF_DEBT] == 30

    def test_expense_written_as_an_income_is_refused(self) -> None:
        accounts = read_report(
            _page(
                _PROFIT,
                _fact("ifrs-full:CostOfSales", "5", sign="-"),
                _fact("ifrs-full:IncomeTaxExpenseContinuingOperations", "2", sign="-"),
            )
        )
        year = accounts.periods[0]
        assert year.rejected == {Figure.COST_OF_REVENUE: Rejection.UNEXPECTED_SIGN}
        # Un crédit d'impôt, lui, est négatif pour de bon.
        assert year.figures[Figure.INCOME_TAX] == -2


class TestTags:
    """Les étiquettes officielles de chaque chiffre."""

    @pytest.mark.parametrize("standard", [IFRS, US_GAAP], ids=lambda standard: standard.name)
    def test_a_tag_never_names_two_figures(self, standard: AccountingStandard) -> None:
        # Seule exception, voulue : une société sans dilution publie un seul bénéfice par action.
        groups = {**standard.flows, **standard.balances}
        names = [(tag, figure) for figure, tags in groups.items() for tag in tags]
        shared = {tag for tag, _ in names if sum(tag == other for other, _ in names) > 1}
        assert all("BasicAndDiluted" in tag for tag in shared)
        assert not standard.flows.keys() & standard.balances.keys()

    @pytest.mark.parametrize("figure", sorted(NEVER_NEGATIVE - {Figure.ASSETS}))
    def test_impossible_sign(self, figure: Figure) -> None:
        assert has_impossible_sign(figure, -1)
        assert not has_impossible_sign(figure, 1)
        # Zéro stock est une réponse ; zéro action n'en est pas une.
        assert has_impossible_sign(figure, 0) is (figure in COUNTED_IN_SHARES)

    def test_negative_assets_condemn_the_whole_report(self) -> None:
        assert not has_impossible_sign(Figure.ASSETS, -1)

    @pytest.mark.parametrize("figure", [Figure.INCOME_TAX, Figure.CLAIMS, Figure.NET_INCOME])
    def test_figure_that_can_really_be_negative(self, figure: Figure) -> None:
        assert not has_impossible_sign(figure, -1)


def _filed(
    year: int, *years: dict[Figure, float], currency: str = "USD", standard: str = "us-gaap"
) -> FiledAccounts:
    """Rapport sur l'exercice `year`, puis les précédents."""
    periods = tuple(
        FiscalPeriod(
            date(year - rank, 1, 1),
            date(year - rank, 12, 31),
            figures,
            {figure: Origin("Tag") for figure in figures},
        )
        for rank, figures in enumerate(years)
    )
    filing = Filing(date(year + 1, 2, 20), f"rapport {year}")
    return FiledAccounts(CompanyAccounts(currency, periods, standard), filing)


_SALES, _GOODWILL = Figure.REVENUE, Figure.GOODWILL


class TestExtendHistory:
    """Les rapports précédents complètent le dernier, chiffre par chiffre."""

    def test_older_years_say_which_report_they_come_from(self) -> None:
        latest = _filed(2025, {_SALES: 130}, {_SALES: 120}).accounts
        older = [
            _filed(2024, {_SALES: 120}, {_SALES: 110}, {_SALES: 100}),
            _filed(2023, {_SALES: 110}, {_SALES: 100}, {_SALES: 90}),
        ]
        linked = extend_history(latest, older)
        assert [year.end.year for year in linked.periods] == [2025, 2024, 2023, 2022, 2021]
        assert [year.figures[_SALES] for year in linked.periods] == [130, 120, 110, 100, 90]
        assert [year.filing and year.filing.source for year in linked.periods] == [
            None,
            None,
            "rapport 2024",
            "rapport 2024",
            "rapport 2023",
        ]
        assert linked.periods[:2] == latest.periods
        assert linked.periods[4].origins == {_SALES: Origin("Tag")}

    def test_figure_measured_differently_since_then_is_refused(self) -> None:
        # Les ventes de 2024 ont été corrigées ; le prix des rachats, non.
        latest = _filed(2025, {_SALES: 90}, {_SALES: 80, _GOODWILL: 7}).accounts
        older = [_filed(2024, {_SALES: 120, _GOODWILL: 7}, {_SALES: 110, _GOODWILL: 6})]
        before = extend_history(latest, older).periods[2]
        assert before.figures == {_GOODWILL: 6}
        assert before.rejected == {_SALES: Rejection.SCOPE_CHANGED}

    def test_broken_thread_is_never_tied_again_further_back(self) -> None:
        latest = _filed(2025, {_SALES: 90, _GOODWILL: 7}, {_SALES: 80, _GOODWILL: 7}).accounts
        older = [
            _filed(2024, {_SALES: 120, _GOODWILL: 7}, {_SALES: 110, _GOODWILL: 6}, {_GOODWILL: 5}),
            _filed(2022, {_SALES: 100, _GOODWILL: 5}, {_SALES: 90, _GOODWILL: 4}),
        ]
        linked = extend_history(latest, older)
        assert [year.end.year for year in linked.periods] == [2025, 2024, 2023, 2022, 2021]
        assert all(_SALES not in year.figures for year in linked.periods[2:])
        assert linked.periods[4].figures == {_GOODWILL: 4}

    def test_figure_without_a_common_year_is_not_linked(self) -> None:
        latest = _filed(2025, {_SALES: 90}, {_SALES: 80}).accounts
        older = [_filed(2024, {_SALES: 80, _GOODWILL: 7}, {_SALES: 70, _GOODWILL: 6})]
        before = extend_history(latest, older).periods[2]
        assert before.figures == {_SALES: 70}
        assert before.rejected == {}

    def test_a_year_without_any_comparable_figure_ends_the_history(self) -> None:
        latest = _filed(2025, {_SALES: 90}, {_SALES: 80}).accounts
        older = [_filed(2024, {_SALES: 120}, {_SALES: 110}, {_SALES: 100})]
        assert extend_history(latest, older) == latest

    @pytest.mark.parametrize("change", [{"currency": "EUR"}, {"standard": "ifrs-full"}])
    def test_other_currency_or_standard_is_never_linked(self, change: dict[str, str]) -> None:
        latest = _filed(2025, {_SALES: 90}, {_SALES: 80}).accounts
        older = [_filed(2024, {_SALES: 80}, {_SALES: 70}, **change)]
        assert extend_history(latest, older) == latest

    def test_a_missing_report_leaves_no_hole(self) -> None:
        latest = _filed(2025, {_SALES: 90}).accounts
        assert extend_history(latest, [_filed(2023, {_SALES: 70})]) == latest

    def test_rounding_is_not_a_change(self) -> None:
        latest = _filed(2025, {_SALES: 90}, {_SALES: 1_000}).accounts
        older = [_filed(2024, {_SALES: 1_004}, {_SALES: 70})]
        assert extend_history(latest, older).periods[2].figures == {_SALES: 70}

    def test_only_a_few_years_are_kept(self) -> None:
        latest = _filed(2025, {_SALES: 90}).accounts
        older = [_filed(2025, *({_SALES: 90} for _ in range(12)))]
        assert len(extend_history(latest, older).periods) == MOST_YEARS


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


class TestWithoutWrongSigns:
    """Un signe oublié coûte un chiffre, pas toute la société."""

    def test_loss_per_share_without_its_minus_sign_is_dropped(self) -> None:
        # Le cas réel de quatre sociétés françaises, dont une l'an dernier seulement.
        accounts = _year(net_income=-9, net_income_group=-8, eps_basic=0.6, eps_diluted=0.5)
        assert find_problems(accounts, _TODAY)
        kept = without_wrong_signs(accounts)
        assert find_problems(kept, _TODAY) == []
        year = kept.periods[0]
        assert year.figures == {Figure.NET_INCOME: -9, Figure.NET_INCOME_GROUP: -8}
        assert year.rejected == {
            Figure.EPS_BASIC: Rejection.UNEXPECTED_SIGN,
            Figure.EPS_DILUTED: Rejection.UNEXPECTED_SIGN,
        }

    @pytest.mark.parametrize(
        "figures",
        [
            # Rien d'autre ne dit si la perte est vraie : c'est peut-être elle qui est fausse.
            {"net_income_group": -8, "eps_basic": 0.6},
            # Deux bénéfices qui se contredisent ne confirment rien.
            {"net_income": 9, "net_income_group": -8, "eps_basic": 0.6},
        ],
    )
    def test_doubtful_report_is_still_refused(self, figures: dict[str, float]) -> None:
        accounts = _year(**figures)
        assert without_wrong_signs(accounts) == accounts
        assert find_problems(accounts, _TODAY)

    def test_sound_accounts_are_left_alone(self) -> None:
        accounts = _year(net_income=9, net_income_group=8, eps_basic=0.6, eps_diluted=0)
        assert without_wrong_signs(accounts) == accounts


@pytest.mark.parametrize("isin", ["FR0000120271", "US0378331005", "NO0010096985", "JP3633400001"])
def test_real_isin_is_accepted(isin: str) -> None:
    assert is_valid_isin(isin)


@pytest.mark.parametrize("isin", ["US0378331005", "US5949181045", "CA82509L1076"])
def test_isin_is_completed_from_the_national_code(isin: str) -> None:
    assert isin_from_national_code(isin[:2], isin[2:11]) == isin


@pytest.mark.parametrize("isin", ["FR0000120272", "FR000012027", "fr0000120271", "", "9" * 12])
def test_mistyped_isin_is_refused(isin: str) -> None:
    assert not is_valid_isin(isin)
