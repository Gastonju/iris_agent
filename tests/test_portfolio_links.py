"""Relier l'action étrangère d'un groupe aux comptes qu'il dépose à la SEC."""

from __future__ import annotations

import pytest

from modules.portfolio.use_cases.link_titles import Filer, link_titles


def _links(filers: list[tuple[str, str]], shares: dict[str, str]) -> dict[str, str]:
    """Nom de la société trouvée, par titre. Les codes ISIN de ces tests sont inventés."""
    known = {str(number): Filer(name, country) for number, (name, country) in enumerate(filers)}
    return {isin: known[company].name for isin, company in link_titles(known, shares).items()}


@pytest.mark.parametrize(
    ("filer", "country", "isin", "title"),
    [
        ("ASML HOLDING N.V.", "NL", "NL01", "ASML Holding NV"),
        ("NOVO NORDISK A/S", "DK", "DK01", "Novo-Nordisk AS"),
        ("TOYOTA MOTOR CORP/", "JP", "JP01", "Toyota Motor Corporation"),
        # Le titre d'un groupe installé ailleurs que là où il est enregistré.
        ("Rio Tinto plc", "AU", "GB01", "Rio Tinto PLC"),
        # La SEC range Shell aux États-Unis, où aucune société n'est une « plc ».
        ("Shell plc", "US", "GB02", "Shell PLC"),
        # Un groupe américain enregistré aux Bermudes.
        ("Acme Shipping Limited", "US", "BM01", "Acme Shipping Ltd."),
    ],
)
def test_same_name_and_same_country_or_form(
    filer: str, country: str, isin: str, title: str
) -> None:
    assert _links([(filer, country)], {isin: title}) == {isin: filer}


@pytest.mark.parametrize(
    ("filer", "country", "isin", "title"),
    [
        # Quatre paires qui existent vraiment, et ne sont pas les mêmes sociétés.
        ("Largo Inc.", "CA", "FR01", "Largo SA"),
        ("IREN Limited", "AU", "IT01", "Iren S.p.A."),
        ("EQT Corp", "US", "SE01", "EQT AB"),
        ("Merck & Co., Inc.", "US", "DE01", "Merck KGaA"),
        # Même forme, mais l'action d'une société américaine n'a pas un code allemand.
        ("Acme Inc.", "US", "DE02", "Acme Inc."),
        ("Acme Corp", "FR", "FR02", "Acme Energy SA"),
    ],
)
def test_a_doubt_leaves_the_title_alone(filer: str, country: str, isin: str, title: str) -> None:
    assert _links([(filer, country)], {isin: title}) == {}


def test_two_shares_of_one_company_are_not_chosen_between() -> None:
    """Les actions A et B n'ont ni le même prix ni les mêmes droits."""
    assert _links([("Grifols SA", "ES")], {"ES01": "Grifols S.A.", "ES02": "Grifols S.A."}) == {}


def test_the_share_at_home_wins_over_the_one_elsewhere() -> None:
    shares = {"NL01": "Ferrari N.V.", "GB01": "Ferrari NV"}
    assert _links([("Ferrari N.V.", "NL")], shares) == {"NL01": "Ferrari N.V."}


def test_an_american_company_already_known_is_not_looked_for_abroad() -> None:
    shares = {"IE01": "Acme Ltd"}
    filer = Filer("Acme Limited", "US")
    assert link_titles({"1": filer}, shares) == {"IE01": "1"}
    assert link_titles({"1": Filer(filer.name, "US", has_american_share=True)}, shares) == {}


class TestNamesakes:
    def test_the_legal_form_tells_a_group_from_its_bank(self) -> None:
        filers = [("UBS AG", "CH"), ("UBS Group AG", "CH")]
        assert _links(filers, {"CH01": "UBS Group AG"}) == {"CH01": "UBS Group AG"}

    def test_each_one_keeps_its_own_title(self) -> None:
        filers = [("Rio Tinto plc", "GB"), ("Rio Tinto Ltd", "AU")]
        shares = {"GB01": "Rio Tinto PLC", "AU01": "Rio Tinto Limited"}
        assert _links(filers, shares) == {"GB01": "Rio Tinto plc", "AU01": "Rio Tinto Ltd"}

    @pytest.mark.parametrize(
        ("filers", "shares"),
        [
            ([("Orion SA", "FR"), ("Orion S.A.", "FR")], {"FR01": "Orion SA"}),
            ([("Orion SA", "FR"), ("Orion Inc.", "US")], {"FI01": "Orion Oyj"}),
            ([("Orion SA", "FR"), ("Orion Inc.", "US")], {"FR01": "Orion SA", "FR02": "Orion SA"}),
        ],
        ids=["mêmes nom, forme et pays", "aucune des deux", "deux titres"],
    )
    def test_otherwise_none_is_linked(
        self, filers: list[tuple[str, str]], shares: dict[str, str]
    ) -> None:
        assert _links(filers, shares) == {}


def test_a_name_made_of_legal_words_only_is_not_a_name() -> None:
    assert _links([("Group Holdings Ltd", "GB")], {"GB01": "Group Holdings Ltd"}) == {}
