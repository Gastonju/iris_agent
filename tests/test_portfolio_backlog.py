"""Tests de la lecture des commandes à livrer dans une annonce : juste, ou rien."""

from __future__ import annotations

from datetime import date

import pytest

from modules.portfolio.entities.idea import Announcement, Idea, IdeaSearch, Market, Obstacle
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.find_ideas import find_ideas
from modules.portfolio.use_cases.read_backlog import BacklogChange, read_backlog
from tests._ideas import FILING, candidate, quarters
from tests._statements import TODAY

_END = date(2026, 9, 30)
_M = 1e6


def _read(*texts: str, end: date = _END) -> BacklogChange | None:
    return read_backlog([Announcement(date(2026, 11, 4), text, FILING) for text in texts], end)


class TestRealSentences:
    """Phrases relevées dans les annonces du dernier trimestre de 2026."""

    @pytest.mark.parametrize(
        ("text", "end", "value", "days"),
        [
            (
                "As of October 31, 2026, consolidated project backlog was approximately $2.2 "
                "billion, as compared to approximately $2.9 billion at January 31, 2026.",
                date(2026, 10, 31),
                2.2 / 2.9 - 1,
                273,
            ),
            (
                "Backlog as of September 30, 2026 was $17.81 billion as compared to $14.06 billion "
                "as of June 30, 2026 and $9.38 billion as of September 30, 2025. On a same-store "
                "basis, backlog increased from $9.38 billion as of September 30, 2025 to $17.39 "
                "billion as of September 30, 2026.",
                _END,
                17.81 / 9.38 - 1,
                365,
            ),
            (
                "Backlog as of September 27, 2026, was $25.1 million, compared with $39.1 million "
                "as of September 28, 2025, representing a decrease of 35.8%.",
                date(2026, 9, 27),
                25.1 / 39.1 - 1,
                364,
            ),
            (
                "Project backlog was approximately $3.29 billion at September 30, 2026, compared "
                "to $3.36 billion at June 30, 2026 and $3.03 billion at September 30, 2025.",
                _END,
                3.29 / 3.03 - 1,
                365,
            ),
            (
                "Backlog as of September 30, 2026 increased 5.6% to $3,167.2 million from $3,000.6 "
                "million as of September 30, 2025.",
                _END,
                3167.2 / 3000.6 - 1,
                365,
            ),
            (
                "Backlog1 increased to approximately $8.9 billion as of September 30, 2026, "
                "compared to $5.3 billion as of September 30, 2025, representing the highest level",
                _END,
                8.9 / 5.3 - 1,
                365,
            ),
        ],
        ids=["AGX", "FIX", "virgule", "ROAD", "MEDP", "FLNC"],
    )
    def test_read(self, text: str, end: date, value: float, days: int) -> None:
        found = _read("Third quarter 2026 results\n" + text, end=end)
        assert found is not None
        assert (found.value, found.days) == (pytest.approx(value), days)
        assert found.is_yearly is (days > 300)


class TestNothingWhenUnsure:
    """Un carnet mal lu écarterait une société à tort."""

    @pytest.mark.parametrize(
        "text",
        [
            # Un seul métier, une partie des commandes, ou autre chose avec elles.
            "Power segment backlog was $2.2 billion at September 30, 2026, compared to $2.9 "
            "billion at September 30, 2025.",
            "Funded backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025.",
            "Backlog and deferred revenue was $2.2 billion, compared to $2.9 billion at September "
            "30, 2025.",
            "In Europe, backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025.",
            "Product backlog was $20.9 million, compared with $39.8 million at September 30, 2025.",
            "Firm backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025.",
            "Signed backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025.",
            "Worldwide sales rose. U.S. Backlog was $2.2 billion, compared to $2.9 billion at "
            "September 30, 2025.",
            # Un titre de métier, ou une phrase coupée par la fin d'une ligne.
            "Power Segment\nBacklog was $2.2 billion, compared to $2.9 billion at September 30, "
            "2025.",
            "Power segment, 2026\n\nBacklog was $2.2 billion, compared to $2.9 billion at "
            "September 30, 2025.",
            "At the end of 2026, the Power segment\nbacklog was $2.2 billion, compared to $2.9 "
            "billion at September 30, 2025.",
            # Trois ou six mois plus tôt : une saison creuse suffit.
            "Backlog was $3.0 million at September 30, 2026, as compared to $3.9 million at June "
            "30, 2026.",
            "Backlog was $3.0 million, as compared to $3.9 million at March 31, 2026.",
            # Un autre montant dans la phrase : c'est peut-être lui, celui d'il y a un an.
            "Backlog of $13.4 million as of September 30, 2026, down 4% from $14.0 million as of "
            "December 31, 2025, and up 180% from $4.8 million as of September 30, 2025",
            "Backlog was $2.2 billion, compared to $2.9 billion at December 31, 2025 and $1.5 "
            "billion a year ago.",
            "Backlog was $2.2 billion, compared to $2.9 billion at December 31, 2025, $2.0 billion "
            "at June 30, 2026 and $1.5 billion at September 30, 2025.",
            "Backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025, which "
            "included $1.2 billion from the divested Marine business.",
            # Trop vieux, ou sans date.
            "Backlog was $2.2 billion, compared to $2.9 billion at September 30, 2024.",
            "Backlog was $2.2 billion, compared to $2.9 billion last year.",
            # Un autre trimestre que celui des comptes.
            "Backlog was $2.2 billion at June 30, 2026, compared to $2.9 billion at December 31, "
            "2025.",
            # Des ventes, des unités, une date impossible.
            "Revenue was $2.2 billion, compared to $2.9 billion at September 30, 2025.",
            "Backlog was 2,046 homes, compared to 2,189 homes at September 30, 2025.",
            "Backlog was $2.2 billion, compared to $2.9 billion at September 31, 2025.",
            "Backlog was $2.2 billion, compared to $0 million at September 30, 2025.",
            "",
        ],
    )
    def test_not_read(self, text: str) -> None:
        assert _read(text) is None

    @pytest.mark.parametrize(
        ("other", "is_read"),
        [
            ("Total backlog, including options, was a record $9.0 billion, up 40%.", False),
            ("We ended the quarter with a record total backlog.", False),
            ("Our year-end backlog increased 10%.", False),
            ("Growth in Year-end Backlog", False),
            ("Overall backlog has grown.", False),
            # La ligne suivante parle d'autre chose.
            ("Lower backlog\nRecord revenue, up 40%", True),
            # Phrases des deux sociétés dont le carnet a vraiment baissé.
            ("Argan ended the quarter with $2.2 billion in backlog, including $118 million", True),
            (
                "We anticipate that this reduced backlog, together with increased competition in "
                "our periscope product line, will negatively impact revenue.",
                True,
            ),
        ],
    )
    def test_a_backlog_said_to_rise_elsewhere(self, other: str, is_read: bool) -> None:
        """Celui qui baisse est alors peut-être celui d'un seul métier."""
        down = "Backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025."
        assert (_read(f"{down} {other}") is not None) is is_read
        assert (_read(down, other) is not None) is is_read

    def test_two_sentences_that_disagree(self) -> None:
        up = "Backlog was $3.0 billion, compared to $2.9 billion at September 30, 2025."
        down = "Order backlog was $2.2 billion, compared to $2.9 billion at September 30, 2025."
        assert _read(up, down) is None
        found = _read(down, "Backlog was $2.21 billion, versus $2.9 billion at September 30, 2025.")
        assert found is not None and found.value == pytest.approx(2.2 / 2.9 - 1)


class TestInTheSort:
    """Le texte ne sert que si les comptes ne disent rien des commandes."""

    _DOWN = "Backlog was $2.2 billion, compared to $2.9 billion at {day}."

    def _search(self, text: str, history: StatementHistory | None = None) -> IdeaSearch:
        said = (Announcement(date(2026, 11, 4), text, FILING),)
        return find_ideas(
            [candidate(announcements=said, history=history or quarters())],
            TODAY,
        )

    def _obstacles(self, search: IdeaSearch) -> set[Obstacle]:
        return set(search.steps[Market.AMERICAN].obstacles)

    def _only(self, search: IdeaSearch) -> Idea:
        (found,) = search.ideas
        return found

    @pytest.mark.parametrize("day", ["September 30, 2025", "December 31, 2025"])
    def test_a_backlog_that_shrinks_rules_the_company_out(self, day: str) -> None:
        search = self._search(self._DOWN.format(day=day))
        assert not search.ideas
        assert self._obstacles(search) == {Obstacle.FALLING_BACKLOG}

    def test_a_backlog_that_grows_is_shown_if_it_covers_a_year(self) -> None:
        grown = "Backlog was $3.0 billion, compared to $2.0 billion at {day}."
        yearly = self._only(self._search(grown.format(day="September 30, 2025")))
        assert yearly.backlog_growth == pytest.approx(0.5)
        # Sur neuf mois, « sur un an » serait faux : le chiffre reste inconnu.
        shorter = self._only(self._search(grown.format(day="December 31, 2025")))
        assert shorter.backlog_growth is None

    def test_the_accounts_come_first(self) -> None:
        tagged = quarters({"order_backlog": 30 * _M}, {"order_backlog": 20 * _M})
        found = self._only(self._search(self._DOWN.format(day="September 30, 2025"), tagged))
        assert found.backlog_growth == pytest.approx(0.5)
